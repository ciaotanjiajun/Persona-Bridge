#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""闪传发送.py —— send_group_flash 整套编排（A1 从 Rust actions/flash_send.rs 移植）。

字节走 HTTPS sliceupload（POST https://multimedia.qfile.qq.com/sliceupload），
不碰 highway 帧、不碰 FTN 二进制头。

流程：
  0x93cf_1 申请集合 → 0x93d0_1 提交文件 → 0x93db_1 完成集合
  → 主文件：0x12a9_100 拿 rkey → 0x12a9_103 登记 fileId → 逐片 sliceupload
  → 两张缩略图（png appid=14903 / jpg appid=14902，jpg 用主文件 fileUuid）
  → 0x93d1_1 集合状态=6 → 0x93d7_1 发给群/人

两个坑（照 Rust 注释）：
  1. sha1StateV 要「从文件开头到该片末尾」的 SHA1 中间态（不 finalize，小端 20 字节），
     最后一片放整文件标准 SHA1。传每片自己的 SHA1 会被拒（file range data sha1 not match）。
  2. fileId 是客户端拼的 protobuf（base64url）；appid 主文件 14901 / png 缩略 14903 / jpg 缩略 14902，
     但 sliceupload 请求体里的 appid 跟 appid 同步（14901/14903/14902），不能混。
"""

import base64
import hashlib
import os
import struct
import time
import urllib.request
import zlib

import make as 造

切片大小 = 1024 * 1024
_上传地址 = "https://multimedia.qfile.qq.com/sliceupload"
_UA = "Mozilla/5.0 (compatible; MSIE 10.0; Windows NT 6.2)"


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


# ================================================================ 类型码
def 类型码(文件名):
    """→ (0x93cf 粗类码, 0x93d0/0x12a9 格式码)。照 Rust 逐行对齐。"""
    扩 = os.path.splitext(文件名 or "")[1].lower().lstrip(".")
    压缩 = ("zip", "rar", "tar", "bz2", "xz", "tgz", "gz", "7z")
    图片 = ("png", "jpg", "jpeg", "gif", "bmp", "webp", "heic", "avif", "tif", "tiff")
    音频 = ("mp3", "flac", "wav", "aac", "m4a", "ogg", "opus", "wma", "amr", "aiff")
    视频 = ("mp4", "mkv", "avi", "mov", "flv", "wmv", "webm", "m4v", "ts", "mpg", "mpeg")
    粗 = 6 if 扩 == "zip" else (2 if 扩 in 压缩 else 7)
    if 扩 in 图片:
        细 = 26
    elif 扩 in 音频:
        细 = 1
    elif 扩 in 视频:
        细 = 2
    elif 扩 in ("doc", "docx"):
        细 = 3
    elif 扩 in 压缩:
        细 = 4
    else:
        细 = 11
    return 粗, 细


# ================================================================ 自定义 SHA1（中间态快照）
class 自己SHA1:
    """按 1 MiB 边界快照的 SHA1。关键：快照小端在不 finalize 前提下给当前中间态。

    标准库 hashlib 不给中间态，只能自己实现（照 Rust 逐行搬）。
    """

    def __init__(self):
        self.态 = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0]
        self.缓 = bytearray()
        self.总长 = 0

    @staticmethod
    def _rot(v, n):
        return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF

    def _块(self, b):
        w = [0] * 80
        for i in range(16):
            w[i] = int.from_bytes(b[i * 4:i * 4 + 4], "big")
        for i in range(16, 80):
            w[i] = self._rot(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1)
        a, bb, c, d, e = self.态[0], self.态[1], self.态[2], self.态[3], self.态[4]
        for i in range(80):
            if i < 20:
                f, k = (bb & c) | ((~bb) & d), 0x5A827999
            elif i < 40:
                f, k = bb ^ c ^ d, 0x6ED9EBA1
            elif i < 60:
                f, k = (bb & c) | (bb & d) | (c & d), 0x8F1BBCDC
            else:
                f, k = bb ^ c ^ d, 0xCA62C1D6
            临 = (self._rot(a, 5) + (f & 0xFFFFFFFF) + e + k + w[i]) & 0xFFFFFFFF
            e, d, c, bb, a = d, c, self._rot(bb, 30), a, 临
        self.态 = [(x + y) & 0xFFFFFFFF
                   for x, y in zip(self.态, [a, bb, c, d, e])]

    def 喂(self, 数据):
        self.总长 += len(数据)
        self.缓.extend(数据)
        while len(self.缓) >= 64:
            self._块(bytes(self.缓[:64]))
            del self.缓[:64]

    def _补位(self):
        """→ 补位后的完整块（不改自身状态）。"""
        补 = bytearray(self.缓)
        补.append(0x80)
        while (len(补) % 64) != 56:
            补.append(0)
        补.extend(struct.pack(">Q", (self.总长 * 8) & 0xFFFFFFFFFFFFFFFF))
        return bytes(补)

    def 快照小端(self):
        """不 finalize，给当前中间态的小端 20 字节（会临时补位算完再还原）。"""
        if not self.缓:
            return self._态字节(小端=True)
        备份 = list(self.态)
        补 = self._补位()
        for i in range(0, len(补), 64):
            self._块(补[i:i + 64])
        出 = self._态字节(小端=True)
        self.态 = 备份
        return 出

    def 摘要(self):
        """finalize，给标准大端 SHA1 20 字节（不改自身状态）。"""
        备份态, 备份缓, 备份长 = list(self.态), bytearray(self.缓), self.总长
        补 = self._补位()
        for i in range(0, len(补), 64):
            self._块(补[i:i + 64])
        出 = self._态字节(小端=False)
        self.态, self.缓, self.总长 = 备份态, 备份缓, 备份长
        return 出

    def _态字节(self, 小端):
        fmt = "<I" if 小端 else ">I"
        return b"".join(struct.pack(fmt, x) for x in self.态)


def 算状态(数据):
    """→ (每片小端中间态 + 最后一片整文件标准 SHA1, 片数, 整文件 sha1)。"""
    片数 = max(1, (len(数据) + 切片大小 - 1) // 切片大小)
    sha = 自己SHA1()
    态们 = []
    for i in range(片数):
        起 = i * 切片大小
        块 = 数据[起:min(起 + 切片大小, len(数据))]
        sha.喂(块)
        if i < 片数 - 1:
            态们.append(sha.快照小端())
        else:
            态们.append(sha.摘要())
    整 = 态们[-1] if 态们 else b""
    return 态们, 片数, 整


# ================================================================ fileId（客户端拼 protobuf，base64url）
def b64url(数据):
    return base64.urlsafe_b64encode(数据).decode("ascii").rstrip("=")


def 随机字节(n):
    流 = os.urandom(max(1, int(n)))
    return 流[:int(n)]


def 组文件id(sha1字节, 大小, appid):
    """客户端拼的 fileId（base64url）。appid 主文件 14901 / 缩略 14903/14902。"""
    现毫微 = int(time.time() * 1000000)
    内 = 造.拼(
        造.字节段(2, 数据=sha1字节),
        造.含零变长(3, int(大小 or 0)),
        造.变长(4, int(appid or 0)),
        造.变长(5, 现毫微),
        造.字节段(6, 文本="prod"),
        造.变长(10, 1209600),
        造.字节段(11, 数据=随机字节(16)),
        造.字节段(15, 数据=随机字节(3)),
        造.字节段(16, 文本="gz"),
    )
    return b64url(内)


# ================================================================ 8 个闪传服务的 body 构造
def _闪传头(子号, 类型档, 序号):
    """0x12a9 系公共头：{1:{1:序号,2:子号}, 2:{101:2,102:4,103:类型档,200:5}, 3:{1:1}}。"""
    一 = 造.拼(造.变长(1, 序号), 造.变长(2, 子号))
    配置 = 造.拼(
        造.变长(101, 2),
        造.变长(102, 4),
        造.变长(103, 类型档),
        造.变长(200, 5),
    )
    return 造.拼(
        造.字节段(1, 数据=一),
        造.字节段(2, 数据=配置),
        造.字节段(3, 数据=造.变长(1, 1)),
    )


def 组文件信息(p, 带md5, 缩略=None):
    """0x12a9 payload 里的文件信息段（照 Rust 字段顺序逐条对齐）。"""
    是jpg = 缩略 == "jpg"
    v = 造.含零变长(1, int(p.get("size") or 0))
    if 带md5:
        v += 造.字节段(2, 文本=p.get("md5hex") or "")
    v += 造.拼(
        造.字节段(3, 文本=p.get("sha1hex") or ""),
        造.字节段(4, 文本=p.get("name") or ""),
    )
    f5 = 造.拼(
        造.含零变长(1, 1 if 是jpg else 0),
        造.含零变长(2, 0),
        造.含零变长(3, 0),
        造.含零变长(4, 0),
    )
    v += 造.拼(
        造.字节段(5, 数据=f5),
        造.含零变长(6, int(p.get("宽") or 0)),
        造.含零变长(7, int(p.get("高") or 0)),
        造.含零变长(8, 0),
        造.含零变长(9, 0 if 是jpg else 1),
    )
    return v


def 组集合包装(p):
    """fileset 包装段：0x12a9 的 f9/f10 与 0x93d7 共用形状。"""
    缩略 = p.get("缩略")
    影 = 缩略 is not None
    是jpg = 缩略 == "jpg"
    格式 = (2 if 是jpg else 26) if 影 else int(p.get("格式码") or 11)
    return 造.拼(
        造.字节段(1, 文本=p.get("fileset") or ""),
        造.字节段(2, 文本=p.get("fileset") or ""),
        造.字节段(3, 文本=p.get("file_uuid") or ""),
        造.含零变长(4, int(p.get("序号") or 1)),
        造.含零变长(5, 0),
        造.含零变长(6, 1 if 影 else 0),
        造.变长(7, 格式),
        造.含空字节(8, 数据=b""),
        造.变长(9, 1),
        造.含零变长(10, 0),
        造.含零变长(11, 0),
    )


def 构造申请集合(名字, 原名, 大小, 粗类码, 自己uin, 昵称, 自己uid):
    """申请集合 0x93cf_1（保留=0）。回 f1=filesetUuid · f3=分享链接。"""
    上传者 = 造.拼(
        造.字节段(1, 文本=自己uin),
        造.字节段(2, 文本=昵称),
        造.字节段(3, 文本=自己uid),
        造.含空字节(4, 数据=b""),
    )
    文件 = 造.拼(
        造.字节段(2, 文本=名字),
        造.字节段(3, 文本=原名),
        造.变长(4, 1),
        造.含零变长(5, int(大小 or 0)),
        造.字节段(10, 数据=上传者),
        造.变长(16, 1),
        造.含零变长(20, 0),
        造.含零变长(21, 0),
    )
    体 = 造.拼(
        造.变长(1, 1),
        造.字节段(2, 数据=文件),
        造.变长(3, 粗类码),
        造.变长(12, 1),
    )
    return 造.构造Oidb(0x93CF, 1, 体, 0)


def 构造提交文件(fileset, 文件们):
    """提交文件 0x93d0_1（保留=0）。#3/#6/#7/#10/#12 的 0 必须显式上 wire。"""
    条们 = b""
    for 条 in 文件们:
        内 = 造.拼(
            造.字节段(1, 文本=fileset),
            造.字节段(2, 文本=条.get("file_uuid") or ""),
            造.含零变长(3, 0),
            造.含空字节(4, 数据=b""),
            造.变长(5, 1),
            造.变长(6, int(条.get("序号") or 1)),
            造.变长(7, int(条.get("格式码") or 11)),
            造.字节段(8, 文本=条.get("name") or ""),
            造.字节段(9, 文本=条.get("orig") or 条.get("name") or ""),
            造.含零变长(10, 0),
            造.变长(11, int(条.get("size") or 0)),
            造.含零变长(12, 0),
            造.含空字节(24, 数据=b""),
        )
        条们 += 造.字节段(4, 数据=内)
    体 = 造.拼(
        造.变长(1, 1),
        造.字节段(2, 文本=fileset),
        造.字节段(3, 文本=fileset),
        条们,
        造.变长(5, 1),
        造.变长(6, 1),
    )
    return 造.构造Oidb(0x93D0, 1, 体, 0)


def 构造完成集合(fileset):
    """完成集合 0x93db_1（保留=0）。"""
    体 = 造.拼(
        造.字节段(1, 文本=fileset),
        造.含空字节(2, 数据=b""),
    )
    return 造.构造Oidb(0x93DB, 1, 体, 0)


def 构造集合状态(fileset, 状态):
    """集合状态 0x93d1_1（保留=0）。"""
    体 = 造.拼(
        造.字节段(1, 文本=fileset),
        造.变长(2, int(状态 or 0)),
    )
    return 造.构造Oidb(0x93D1, 1, 体, 0)


def 构造发送闪传(fileset, 群号, uid):
    """发送闪传 0x93d7_1（保留=0）。

    群聊 f1={f1=2,f3={f1=群号}} / 私聊 f1={f1=1,f2={f1=uid}}。
    """
    if 群号:
        目标内 = 造.拼(
            造.变长(1, 2),
            造.字节段(3, 数据=造.变长(1, int(群号))),
        )
    else:
        目标内 = 造.拼(
            造.变长(1, 1),
            造.字节段(2, 数据=造.字节段(1, 文本=uid)),
        )
    体 = 造.拼(
        造.字节段(1, 数据=目标内),
        造.字节段(2, 文本=fileset),
    )
    return 造.构造Oidb(0x93D7, 1, 体, 0)


def 构造准备上传(p):
    """准备上传 0x12a9_100（保留=1，payload 在 f2）。回 f2.f1 = rkey（空=秒传）。"""
    缩略 = p.get("缩略")
    档 = 24 if 缩略 == "jpg" else (23 if 缩略 else 22)
    内 = 造.拼(
        造.字节段(1, 数据=组文件信息(p, False, 缩略)),
        造.含零变长(2, 0),
    )
    六内 = 造.拼(
        造.字节段(1, 数据=造.拼(造.含零变长(1, 0), 造.含空字节(2, 数据=b""))),
        造.字节段(2, 数据=造.含空字节(3, 数据=b"")),
        造.字节段(3, 数据=造.拼(
            造.含空字节(11, 数据=b""),
            造.含空字节(12, 数据=b""),
        )),
        造.含零变长(10, 0),
    )
    负载 = 造.拼(
        造.字节段(1, 数据=内),
        造.变长(2, 1),
        造.含零变长(3, 0),
        造.含零变长(4, 0),
        造.含零变长(5, 0),
        造.字节段(6, 数据=六内),
        造.含零变长(7, 0),
        造.含零变长(8, 0),
        造.字节段(9, 数据=组集合包装(p)),
    )
    头 = _闪传头(100, 档, 200)
    体 = 造.拼(
        造.字节段(1, 数据=头),
        造.字节段(2, 数据=负载),
    )
    return 造.构造Oidb(0x12A9, 100, 体, 1)


def 构造登记文件(p, file_id):
    """登记文件 0x12a9_103（保留=1，payload 在 f12）。

    wrapper.f2 = fileId 字符串，filesetWrap 挪到 f10。
    """
    缩略 = p.get("缩略")
    档 = 24 if 缩略 == "jpg" else (23 if 缩略 else 22)
    现秒 = int(time.time())
    一内 = 造.拼(
        造.字节段(1, 数据=组文件信息(p, True, 缩略)),
        造.字节段(2, 文本=file_id),
        造.变长(3, 1),
        造.变长(4, 现秒),
        造.变长(5, 1209600),
        造.含零变长(6, 0),
    )
    三内 = 造.拼(
        造.含零变长(1, 0),
        造.含零变长(2, 0),
        造.含零变长(3, 0),
        造.含空字节(4, 数据=b""),
    )
    负载 = 造.拼(
        造.字节段(1, 数据=一内),
        造.字节段(2, 数据=造.变长(1, 2)),
        造.字节段(3, 数据=三内),
        造.字节段(10, 数据=组集合包装(p)),
    )
    头 = _闪传头(103, 档, 201)
    体 = 造.拼(
        造.字节段(1, 数据=头),
        造.字节段(12, 数据=负载),
    )
    return 造.构造Oidb(0x12A9, 103, 体, 1)


# ================================================================ sliceupload（HTTPS POST 一片）
def 造缩略图(宽=526, 高=360):
    """造一张随机纯色 PNG（QQ 缩略图就是这尺寸；1x1 会被服务端 400 拒）。"""
    rgb = 随机字节(3)
    原 = bytearray()
    for _ in range(高):
        原.append(0)
        for _ in range(宽):
            原.extend(rgb)
    idat = zlib.compress(bytes(原), 9)

    def 块(型, 数据):
        return (struct.pack(">I", len(数据)) + 型 + 数据
                + struct.pack(">I", zlib.crc32(型 + 数据) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 宽, 高, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + 块(b"IHDR", ihdr)
            + 块(b"IDAT", idat) + 块(b"IEND", b""))


def _读varint(数据, i):
    v = 0
    移 = 0
    n = len(数据)
    while i < n:
        b = 数据[i]
        i += 1
        v |= (b & 0x7F) << 移
        if not (b & 0x80):
            return v, i
        移 += 7
        if 移 > 63:
            break
    raise ValueError("varint 截断")


def _取原始字段(数据, 目标号):
    """从裸 protobuf 里抠指定字段的原始值 bytes（不解嵌套、不猜类型）。

    造.解包 会把 "success" 这类短串误当嵌套消息（首字节 0x73 是组类型），
    所以状态串必须自己扫原始字节。
    """
    i, n = 0, len(数据)
    while i < n:
        try:
            key, i = _读varint(数据, i)
        except ValueError:
            return None          # 截断/坏包：扫描失败就回 None，别把异常抛给编排
        号, 型 = key >> 3, key & 7
        if 型 == 0:
            try:
                _, i = _读varint(数据, i)
            except ValueError:
                return None
        elif 型 == 1:
            i += 8
        elif 型 == 5:
            i += 4
        elif 型 == 2:
            try:
                长, i = _读varint(数据, i)
            except ValueError:
                return None
            if i + 长 > n:
                return None
            v = 数据[i:i + 长]
            i += 长
            if 号 == 目标号:
                return v
        else:
            return None
    return None


def 传一片(rkey, 态们, 起点, 块, appid):
    """POST 一片到 sliceupload。返回 (成功, 状态串)。服务端业务体 f5 必须是 "success"。"""
    块sha1 = hashlib.sha1(块).digest()
    态串 = b"".join(造.字节段(1, 数据=t) for t in 态们)
    负载 = 造.拼(
        造.含空字节(1, 数据=b""),
        造.字节段(2, 文本=rkey),
        造.含零变长(3, int(起点 or 0)),
        造.含零变长(4, int(起点 or 0) + len(块) - 1),
        造.字节段(5, 数据=块sha1),
        造.字节段(6, 数据=态串),
        造.字节段(7, 数据=块),
    )
    体 = 造.拼(
        造.含零变长(1, 0),
        造.变长(2, int(appid or 0)),
        造.含零变长(3, 2),
        造.字节段(107, 数据=负载),
    )
    请求 = urllib.request.Request(_上传地址, data=体, method="POST", headers={
        "Accept": "*/*",
        "User-Agent": _UA,
        "X-Retried-Times": "1",
    })
    try:
        with urllib.request.urlopen(请求, timeout=40) as 回:
            裸 = 回.read()
    except Exception as e:                                        # noqa: BLE001
        return False, "sliceupload 请求失败: %s" % e
    状态 = (_取原始字段(裸, 5) or b"").decode("utf-8", "replace")
    return 状态 == "success", 状态


def _发(原, 包, 超时=20.0):
    """发一个 OIDB 包（裸=False，走 OidbBase 剥壳）。"""
    return 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 超时})


def 传一个文件(原, fileset, 数据, 名, 序号, 格式码, appid, 缩略, 宽, 高, file_uuid):
    """准备上传 → 登记 fileId → 逐片 sliceupload。回 file_uuid。

    file_uuid 必须跟 0x93d0 commit 里那条一模一样，否则不计入 fileset。
    """
    md5hex = hashlib.md5(数据).hexdigest()
    态们, 片数, 整sha1 = 算状态(数据)
    p = {
        "fileset": fileset, "file_uuid": file_uuid, "name": 名,
        "size": len(数据), "sha1hex": 整sha1.hex(), "md5hex": md5hex,
        "序号": 序号, "格式码": 格式码, "宽": 宽, "高": 高,
    }
    if 缩略:
        p["缩略"] = 缩略

    # 准备上传 0x12a9_100（回 f2.f1 = rkey，空=秒传）
    try:
        r = _发(原, 构造准备上传(p), 25.0)
    except Exception as e:                                        # noqa: BLE001
        raise RuntimeError("准备上传失败: %s" % e)
    if r.get("业务码", 0) != 0:
        raise RuntimeError("准备上传被拒: %s" % r.get("文案"))
    rkey = ""
    根 = 造.解包(r.get("正文_hex") or "")
    if 根:
        子 = 根.取子(2)
        if 子:
            rkey = 子.取string(1) or ""

    # 登记文件 0x12a9_103
    file_id = 组文件id(整sha1, len(数据), appid)
    try:
        r = _发(原, 构造登记文件(p, file_id), 25.0)
    except Exception as e:                                        # noqa: BLE001
        raise RuntimeError("登记文件失败: %s" % e)
    if r.get("业务码", 0) != 0:
        raise RuntimeError("登记文件被拒: %s" % r.get("文案"))

    if not rkey:
        return file_uuid  # 秒传：文件已在服务端，跳过切片

    for i in range(片数):
        起 = i * 切片大小
        块 = 数据[起:min(起 + 切片大小, len(数据))]
        好, 状态 = 传一片(rkey, 态们, 起, 块, appid)
        if not 好:
            raise RuntimeError("切片 %d/%d 上传失败（%s）：状态=%s"
                               % (i + 1, 片数, 名, 状态))
    return file_uuid


def _uuid():
    流 = bytearray(随机字节(16))
    流[6] = (流[6] & 0x0F) | 0x40
    流[8] = (流[8] & 0x3F) | 0x80
    h = bytes(流).hex()
    return "%s-%s-%s-%s-%s" % (h[0:8], h[8:12], h[12:16], h[16:20], h[20:32])


# ================================================================ 编排主入口
def 发闪传文件(原, params):
    """发闪传文件整套编排。params: group_id 或 uid · file · name。"""
    params = params or {}
    try:
        群号 = int(params.get("group_id") or 0)
    except (TypeError, ValueError):
        群号 = 0
    uid = params.get("uid") or params.get("user_id") or ""
    路 = params.get("file") or params.get("path") or ""
    if (not 群号 and not uid) or not 路:
        return _错(1400, "缺 group_id(或 uid) / file")
    if 路.startswith("file://"):
        路 = 路[7:]
    路 = os.path.realpath(路)
    try:
        with open(路, "rb") as f:
            数据 = f.read()
    except OSError as e:
        return _错(1404, "读文件失败：%s" % e)
    if not 数据:
        return _错(1400, "文件是空的")
    名 = params.get("name") or os.path.basename(路)
    粗, 细 = 类型码(名)
    自己uin = str(原.调("取自己账号") or "")
    try:
        自己uid = 原.调("取uid", {"uin": int(自己uin or 0)}) or ""
    except Exception:                                             # noqa: BLE001
        自己uid = ""
    昵称 = ""

    # 申请集合 0x93cf_1
    try:
        r = _发(原, 构造申请集合(名, 名, len(数据), 粗, 自己uin, 昵称, 自己uid))
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "申请集合失败：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "申请集合被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex") or "")
    fileset = (根.取string(1) or "") if 根 else ""
    链接 = (根.取string(3) or "") if 根 else ""
    if not fileset:
        return _错(1500, "申请集合没给 fileset")

    # 提交文件 0x93d0_1
    文件uuid = _uuid()
    try:
        _发(原, 构造提交文件(fileset, [{
            "file_uuid": 文件uuid, "name": 名, "orig": 名,
            "size": len(数据), "序号": 1, "格式码": 细,
        }]))
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "提交文件失败：%s" % e)

    # 完成集合 0x93db_1
    try:
        _发(原, 构造完成集合(fileset))
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "完成集合失败：%s" % e)

    # 主文件
    try:
        传一个文件(原, fileset, 数据, 名, 1, 细, 14901, None, 0, 0, 文件uuid)
    except RuntimeError as e:
        return _错(1500, str(e))

    # 两张缩略图（缺了主文件在服务端没有下载入口）
    缩 = 造缩略图(526, 360)
    缩md5 = hashlib.md5(缩).hexdigest()
    try:
        传一个文件(原, fileset, 缩, "%s_one.png" % 文件uuid[:8],
                2, 26, 14903, "png", 526, 360, _uuid())
    except RuntimeError as e:
        return _错(1500, str(e))
    # jpg 缩略图用主文件 fileUuid（服务端据此把缩略图挂到主文件上）
    try:
        传一个文件(原, fileset, 缩, "%s.jpg" % 缩md5,
                3, 2, 14902, "jpg", 526, 360, 文件uuid)
    except RuntimeError as e:
        return _错(1500, str(e))

    # 集合状态 0x93d1_1
    try:
        r = _发(原, 构造集合状态(fileset, 6))
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "集合状态失败：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "集合状态失败：%s" % r.get("文案"))

    # 发送闪传 0x93d7_1
    try:
        r = _发(原, 构造发送闪传(fileset, 群号, uid))
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "发送闪传失败：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "发送闪传被拒：%s" % r.get("文案"))

    return _好({"fileset": fileset, "名称": 名, "字节": len(数据), "分享链接": 链接})
