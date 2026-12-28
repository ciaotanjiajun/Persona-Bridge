#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""钩子.py —— 连 QQ 载荷层、发包、收包循环、应答缓存（Python 协议核心，常变层）。

对照 Rust 源码层/src/hook.rs。这层是载荷层管道的 Python 端：
  发包  →  control.sock（op=2 sendRequest）
  收包  →  recv.sock（上行 op=6 / 应答 response.*）—— 后台线程读 recv 流、_处理帧 分发

关键约定（跟 Rust 一致，改错会「收包:0、发包全超时」）：
  · 发包写 control.sock，收包（上行 + 应答）读 recv.sock，两条分工。
  · 应答按 cmd 名 `response.{原命令}` 回填缓存，发包方 _等应答 轮询缓存（不抢读流）。
"""

import os
import sys
import threading
import time

from frame_session import 帧会话, 帧, OP_发请求, 找载荷pid, 目标契约

_是Windows = (目标契约.系统() == "win32")


class 钩子:

    def __init__(self, 运行时目录):
        self.帧会话 = 帧会话(运行时目录)
        self.运行时目录 = 运行时目录
        self.应答缓存 = {}            # cmd -> (body, error)
        self.等待中 = set()            # 已发出、正在等应答的 cmd 集合
        self.锁 = threading.Lock()
        self.上行回调 = None           # (cmd, request_id, uin, body, error) -> None
        self.最后收包 = 0
        self.收包数 = 0
        self.发包数 = 0
        self.收到字节 = 0             # 收包 body+cmd 字节数（控制台「收流」）
        self.发出字节 = 0             # 发包 body+cmd 字节数（控制台「发流」）
        self.载荷pid = 0
        self._收包线程 = None
        self._停 = False

    # ------------------------------------------------ 收包
    def _收包跑(self):
        """收包线程：从 recv.sock 读帧并分发。"""
        while not self._停:
            try:
                f = self.帧会话.接收recv()
                self._处理帧(f)
            except Exception:
                if self._停:
                    break
                time.sleep(0.05)

    # ------------------------------------------------ 连接
    def 连接(self):
        self.帧会话.连接()
        try:
            self.帧会话.连接recv()
        except Exception:
            self.帧会话.断开()          # control 连上、recv 没连上 → 别留半截连接
            raise

    # ------------------------------------------------ 发包
    def 发包(self, service_cmd, body, 想要回包=True, 超时=8.0):
        if not self.帧会话.已连接():
            raise RuntimeError("未连接到载荷层")
        # op=2 = 发请求（逆向确认：op==2 才入 job 队列 → 真发）
        f = 帧(op=OP_发请求, request_id=0)
        f.cmd = service_cmd.encode("utf-8")
        f.body = body or b""
        with self.锁:
            self.等待中.add(service_cmd)      # 记下在等这个 cmd 的应答（回包同名裸 cmd）
        self.帧会话.发送(f)
        self._记发包(len(f.cmd) + len(f.body))
        if not 想要回包:
            return {"error": 0}
        应答, 错 = self._等应答(service_cmd, 超时)
        return {"body": 应答, "error": 错}

    def _等应答(self, cmd, 超时=8.0):
        """纯轮询应答缓存（收包线程读 recv 流并回填缓存，这里不抢读流）。"""
        截止 = time.time() + 超时
        try:
            while True:
                with self.锁:
                    if cmd in self.应答缓存:
                        return self.应答缓存.pop(cmd)
                if time.time() >= 截止:
                    raise RuntimeError("%s 等待应答超时" % cmd)
                time.sleep(0.02)
        finally:
            with self.锁:
                self.等待中.discard(cmd)     # 无论成败，别再把后续同名包当应答

    # ------------------------------------------------ 收包循环
    def 启动收包循环(self):
        """后台线程从 recv.sock 收帧并分发（上行 → 回调；应答 → 缓存）。"""
        self._收包线程 = threading.Thread(target=self._收包跑, daemon=True)
        self._收包线程.start()
        # 载荷 pipe.rs 每处理一个 op=2 发包，会在同一条 control 连接回写 op=3 确认帧。
        # 这里只写不读的话确认帧会堆在 QQ 侧 Send-Q，满 213KB 后载荷服务线程阻塞 →
        # 能收不能发（12-15 20:07、12-16 06:25 两次事故）。必须起线程读掉。
        threading.Thread(target=self._清确认跑, daemon=True, name="钩子确认").start()

    def _清确认跑(self):
        """读掉 control.sock 上的 op=3 发包确认帧（status=0 真发出 / -1 没发出去）。"""
        while not self._停:
            if not self.帧会话.已连接():
                time.sleep(0.1)
                continue
            try:
                self.帧会话.接收(用recv=False)
            except Exception:                             # noqa: BLE001
                if self._停:
                    break
                time.sleep(0.05)
                continue

    def _处理帧(self, f):
        cmd = f.命令名()
        self._记收包(len(f.cmd) + len(f.body))
        if cmd.startswith("response."):
            原命令 = cmd[len("response."):]
            with self.锁:
                self.应答缓存[原命令] = (f.body, f.头.status)
                self.等待中.discard(原命令)
        elif cmd in self.等待中:
            # 裸 cmd 且正是在等的应答（载荷层回的应答 cmd 跟请求同名，不带 response. 前缀）
            with self.锁:
                self.应答缓存[cmd] = (f.body, f.头.status)
                self.等待中.discard(cmd)
        else:
            uin = (f.msg or b"").decode("utf-8", "replace")
            if self.上行回调:
                self.上行回调(cmd, f.头.request_id, uin, f.body, f.头.status)

    def _记收包(self, 字节=0):
        with self.锁:
            self.最后收包 = int(time.time())
            self.收包数 += 1
            self.收到字节 += 字节

    def _记发包(self, 字节=0):
        with self.锁:
            self.发包数 += 1
            self.发出字节 += 字节

    # ------------------------------------------------ 状态
    def 计数(self):
        """给控制台 get_status：收发包数量 + 流量 + 最后一次收包时刻。

        以前 get_status 把「最后收包」写死 0、又去调一个不存在的「计数」原语，
        结果 QQ 号在控制台上永远「收包 0 / 上收 —」，跟 B站/抖音 对不上。
        """
        with self.锁:
            return {"收包": self.收包数, "发包": self.发包数,
                    "收到字节": self.收到字节, "发出字节": self.发出字节,
                    "最后收包": self.最后收包}

    def 设上行回调(self, fn):
        self.上行回调 = fn

    # 注意：`最后收包` / `收包数` 是实例属性，不要再定义同名方法
    # （以前这里有两个同名方法，被属性遮住永远调不到，误用时会 TypeError）。

    def 登录态(self):
        """返回登录态。载荷层活着且近期收过包 = 已登录。"""
        if self.最后收包 > 0 and time.time() - self.最后收包 < 120:
            return {"loggedIn": True}
        return {"loggedIn": False}

    def pid(self):
        if _是Windows:
            # Windows：pid = QQ 主进程 pid，从命名管道 qqhook-control-<pid> 认
            try:
                self.载荷pid = 找载荷pid(self.运行时目录)
            except Exception:                                     # noqa: BLE001
                self.载荷pid = 0
            return self.载荷pid
        if self.载荷pid > 0:
            return self.载荷pid
        try:
            for 名 in os.listdir(self.运行时目录):
                if 名.startswith("mojo.") and 名.endswith(".control.sock"):
                    try:
                        self.载荷pid = int(名.split(".")[1])
                        return self.载荷pid
                    except (IndexError, ValueError):
                        pass
        except FileNotFoundError:
            pass
        return 0

    def _socket在(self):
        if _是Windows:
            return self.pid() > 0
        try:
            for 名 in os.listdir(self.运行时目录):
                if 名.startswith("mojo.") and ".sock" in 名:
                    return True
        except FileNotFoundError:
            pass
        return False

    def 健康(self):
        # 2 分钟内收过包就算健康（心跳 30s 一轮）；否则看载荷 socket 在不在
        if self.最后收包 > 0 and time.time() - self.最后收包 < 120:
            return True
        return self.pid() > 0 and self._socket在()

    def 停(self):
        self._停 = True
