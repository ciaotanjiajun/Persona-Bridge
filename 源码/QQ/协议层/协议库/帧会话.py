#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""帧会话.py —— QHP1 帧编解码 + 连 QQ 载荷层（Python 协议核心，常变层）。

对照 Rust 源码层/src/frame_session.rs 逐字节对齐（载荷层/.so 的 pipe.rs 说同一套帧）。
只有载荷层是 Rust 编译物；这层（帧会话 + 后续协议核心）全 Python。

QHP1 帧 = 40 字节头（全小端） + cmd + msg + body：
  偏移  字段
  0     magic    u32  = 0x31504851 ("QHP1" 小端)
  4     version  u16  = 1
  6     op       u16  （2=发请求 / 6=收包 …）
  8     request_id u32
  12    status   i32
  16    flags    u32
  20    cmd_len  u32
  24    msg_len  u32
  28    body_len u32
  32    value0   u64
然后紧跟 cmd(UTF-8) + msg(UTF-8，上行时放 uin) + body(裸字节)。

跟载荷层走两条 unix socket：
  {运行时}/mojo.{pid}.control.sock —— 发包（op=2 sendRequest）
  {运行时}/mojo.{pid}.recv.sock   —— 收包（上行 op=6 / 应答 response.*）
"""

import os
import socket
import struct
import threading

MAGIC = 0x31504851
帧头长 = 40

# 帧操作码（跟载荷层 pipe.rs 对齐）
OP_发请求 = 2       # sendRequest：客户端 → 载荷 → QQ
OP_收包 = 6         # recvPacket：QQ 推送 → 客户端

_头格式 = "<IHHIiIIIIQ"          # 40 字节，全小端
_头字段 = ("magic", "version", "op", "request_id", "status",
           "flags", "cmd_len", "msg_len", "body_len", "value0")


class 帧头:
    __slots__ = _头字段

    def __init__(self, magic=MAGIC, version=1, op=0, request_id=0, status=0,
                 flags=0, cmd_len=0, msg_len=0, body_len=0, value0=0):
        self.magic = magic
        self.version = version
        self.op = op
        self.request_id = request_id
        self.status = status
        self.flags = flags
        self.cmd_len = cmd_len
        self.msg_len = msg_len
        self.body_len = body_len
        self.value0 = value0


class 帧:
    __slots__ = ("头", "cmd", "msg", "body")

    def __init__(self, op=0, request_id=0):
        self.头 = 帧头(op=op, request_id=request_id)
        self.cmd = b""
        self.msg = b""
        self.body = b""

    def 编码(self):
        """编码为二进制（跟 Rust 帧.编码 逐字节一致）。cmd/msg/body 统一转 bytes，防 str/bytes 混用。"""
        def _字节(x):
            if x is None:
                return b""
            return x.encode("utf-8") if isinstance(x, str) else bytes(x)
        cmd = _字节(self.cmd)
        msg = _字节(self.msg)
        body = _字节(self.body)
        self.头.cmd_len = len(cmd)
        self.头.msg_len = len(msg)
        self.头.body_len = len(body)
        头 = struct.pack(
            _头格式,
            self.头.magic, self.头.version, self.头.op, self.头.request_id,
            self.头.status, self.头.flags, self.头.cmd_len, self.头.msg_len,
            self.头.body_len, self.头.value0,
        )
        return 头 + cmd + msg + body

    @staticmethod
    def 解码(数据):
        """从二进制解码（跟 Rust 帧.解码 逐字段一致）。"""
        if len(数据) < 帧头长:
            raise ValueError("数据不足")
        vals = struct.unpack(_头格式, 数据[:帧头长])
        if vals[0] != MAGIC:
            raise ValueError("无效的 magic")
        头 = 帧头(*vals)
        c, m, b = 头.cmd_len, 头.msg_len, 头.body_len
        if len(数据) < 帧头长 + c + m + b:
            raise ValueError("数据不足")
        f = 帧.__new__(帧)
        f.头 = 头
        f.cmd = 数据[帧头长:帧头长 + c]
        f.msg = 数据[帧头长 + c:帧头长 + c + m]
        f.body = 数据[帧头长 + c + m:帧头长 + c + m + b]
        return f

    def 命令名(self):
        return (self.cmd or b"").decode("utf-8", "replace")


def 解析帧头(数据):
    if len(数据) < 帧头长:
        raise ValueError("数据不足")
    vals = struct.unpack(_头格式, 数据[:帧头长])
    if vals[0] != MAGIC:
        raise ValueError("无效的 magic")
    return 帧头(*vals)


def _读满(套, n):
    """从 socket 读满 n 字节（阻塞）。读到 EOF 抛 BrokenPipeError。"""
    出 = bytearray()
    while len(出) < n:
        块 = 套.recv(n - len(出))
        if not 块:
            raise BrokenPipeError("载荷层连接关闭")
        出 += 块
    return bytes(出)


class 帧会话:
    """连 QQ 载荷层：control.sock 发包、recv.sock 收包（两条都要接）。"""

    def __init__(self, 运行时目录):
        self.运行时目录 = 运行时目录
        self.stream = None      # control.sock 发包
        self.recv流 = None      # recv.sock 收包/应答
        self._发锁 = threading.Lock()   # 多线程同时 sendall 会把帧写花 → 载荷 control 队列卡死

    def _找socket(self, 后缀):
        try:
            for 名 in os.listdir(self.运行时目录):
                if 名.startswith("mojo.") and 名.endswith(后缀):
                    return os.path.join(self.运行时目录, 名)
        except FileNotFoundError:
            pass
        raise RuntimeError("载荷运行时目录里找不到 *%s：%s" % (后缀, self.运行时目录))

    def 已连接(self):
        return self.stream is not None

    def 连接(self, 超时=5.0):
        """连接 control.sock（发包用）。带超时，不无限期卡死（QQ 端连接队列堵时会阻塞）。"""
        路 = self._找socket("control.sock")
        套 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        套.settimeout(超时)
        套.connect(路)
        套.settimeout(None)
        self.stream = 套

    def 连接recv(self, 超时=5.0):
        """连接 recv.sock（收包/应答用）。**必须单独接** —— 上行/应答全走它。"""
        路 = self._找socket("recv.sock")
        套 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        套.settimeout(超时)
        套.connect(路)
        套.settimeout(None)
        self.recv流 = 套

    def 发送(self, 帧):
        if self.stream is None:
            raise RuntimeError("未连接")
        with self._发锁:
            self.stream.sendall(帧.编码())

    def 接收(self, 用recv=True):
        """读一帧。用recv=True 读 recv 流（上行/应答）；False 读 control 流。"""
        套 = self.recv流 if 用recv else self.stream
        if 套 is None:
            raise RuntimeError("未连接")
        头数据 = _读满(套, 帧头长)
        头 = 解析帧头(头数据)
        c, m, b = 头.cmd_len, 头.msg_len, 头.body_len
        正文 = _读满(套, c + m + b) if (c + m + b) else b""
        f = 帧.__new__(帧)
        f.头 = 头
        f.cmd = 正文[:c]
        f.msg = 正文[c:c + m]
        f.body = 正文[c + m:]
        return f

    def 接收recv(self):
        return self.接收(用recv=True)
