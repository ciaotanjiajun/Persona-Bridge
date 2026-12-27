#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""造.py —— Python 侧的 protobuf 编解码（用户定：编解码也放 Python）。

字段号在 Python 里一目了然、随手改。Rust 原语只剩「发包/收包/状态/持久化」，
编解码（变长/字节段/构造Oidb/编码段/解包）全在本文件，不再过一遍 Rust。
"""


# ---------------------------------------------------------------- 编解码（Python 侧）
# 用户定（2026-12-12）：编解码也放 Python，字段号一目了然、随手改。
# Rust 原语只剩「发包/收包/状态/持久化」——不再过一遍 Rust 的 变长/构造Oidb/解包。
# 本层直接产出/消费字节（bytes），拼好喂 发包；解包走 解树.py 的 线消息树。

import struct
import time

# 常用命令名（照 message_builder.rs 的常量，别改错大小写）
命令名 = "MessageSvc.PbSendMsg"
命令名_群撤回 = "trpc.msg.msg_svc.MsgService.SsoGroupRecallMsg"
命令名_私聊撤回 = "trpc.msg.msg_svc.MsgService.SsoC2CRecallMsg"
命令名_群历史 = "trpc.msg.register_proxy.RegisterProxy.SsoGetGroupMsg"
命令名_已读上报 = "trpc.msg.msg_svc.MsgService.SsoReadedReport"
命令名_私聊按序号 = "trpc.msg.register_proxy.RegisterProxy.SsoGetC2cMsg"
命令名_私聊历史 = "trpc.msg.register_proxy.RegisterProxy.SsoGetRoamMsg"
命令名_取合并转发 = "trpc.group.long_msg_interface.MsgService.SsoRecvLongMsg"
命令名_发长消息 = "trpc.group.long_msg_interface.MsgService.SsoSendLongMsg"

_OIDB前缀 = "OidbSvcTrpcTcp."
_C2C_CMD = 11


def _hex(b):
    """字节 → hex 串（原.调 的 body_hex / 正文_hex 都走 hex）。"""
    return b.hex() if isinstance(b, (bytes, bytearray)) else (b or "")


def _字节入(v):
    """hex 串 / bytes → bytes。"""
    if v is None:
        return b""
    if isinstance(v, (bytes, bytearray)):
        return bytes(v)
    s = str(v).strip()
    return bytes.fromhex(s) if s else b""


def 变长编码(值):
    值 = int(值 or 0)
    出 = bytearray()
    while True:
        b = 值 & 0x7F
        值 >>= 7
        if 值 == 0:
            出.append(b)
            break
        出.append(b | 0x80)
    return bytes(出)


def 变长(号, 值):
    """varint 字段（值 0 时不写 —— 贴近 protobuf 惯例）。"""
    值 = int(值 or 0)
    if 值 == 0:
        return b""
    return 含零变长(号, 值)


def 含零变长(号, 值):
    """允许为 0 的 varint 字段（关全员禁言 state=0 这种「0 即指令」用）。"""
    return 变长编码((int(号) << 3) | 0) + 变长编码(int(值 or 0))


def 字节段(号, 数据=None, 文本=None):
    """length-delimited 字段（空数据不写）。数据=bytes/hex，或 文本=str。"""
    if 文本 is not None:
        b = 文本.encode("utf-8")
    else:
        b = _字节入(数据)
    if not b:
        return b""
    return 含空字节(号, b)


def 含空字节(号, 数据=None, 文本=None):
    """允许为空的 length-delimited 字段（清空群名片这种「空值即清除」用）。"""
    if 文本 is not None:
        b = 文本.encode("utf-8")
    else:
        b = _字节入(数据)
    return 变长编码((int(号) << 3) | 2) + 变长编码(len(b)) + b


def 拼(*段们):
    """若干字节/hex 段按顺序拼成一个 body（bytes）。"""
    出 = bytearray()
    for s in 段们:
        if not s:
            continue
        出 += s if isinstance(s, (bytes, bytearray)) else _字节入(s)
    return bytes(出)


def 文本元素(文本):
    """Elem{ text: TextElem{ 1: 文本 } }"""
    return 字节段(1, 字节段(1, 文本=str(文本)))


def 卡片元素(载荷):
    """Elem{ 51: LightApp{ 1: 0x01 + deflate(JSON) } } —— 卡片/小程序/合并转发预览卡"""
    import zlib
    压 = zlib.compressobj(9, zlib.DEFLATED, -15)  # raw deflate，跟 flate2 DeflateEncoder 一致
    数据 = b"\x01" + 压.compress(str(载荷).encode("utf-8")) + 压.flush()
    return 字节段(51, 字节段(1, 数据))


def 构造Oidb(命令, 子命令, body, 保留=0):
    """OidbBase{ 1: command, 2: subCommand, 4: body, 12: 保留 } → {"cmd","body"}。

    `保留` 置 1 的场合（0xfe1_2 / 0xfe5_2 这类 uinForm）不能漏，漏了恒回业务码。
    """
    内 = 拼(
        变长(1, 命令),
        变长(2, 子命令),
        字节段(4, body),
        变长(12, 保留),
    )
    cmd = "%s0x%x_%s" % (_OIDB前缀, int(命令), int(子命令))
    return {"cmd": cmd, "body": 内}


def 发解析(原, 命令, 子命令, body, 超时=8.0, 保留=0):
    """造包 + 发包解析 一条龙：直接拿 OneBot 结果。"""
    包 = 构造Oidb(命令, 子命令, body, 保留)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": _hex(包["body"]), "超时": 超时})


# ---------------- 发送请求（MessageSvc.PbSendMsg） ----------------

def _路由和内容头(群号, 用户号, 对方uid):
    if 群号 is not None and 群号 != 0:
        路由 = 字节段(2, 变长(1, int(群号)))
        内容头 = 变长(1, 1)
    else:
        路由内 = 变长(1, int(用户号 or 0))
        if 对方uid:
            路由内 += 字节段(2, 文本=对方uid)
        路由 = 字节段(1, 路由内)
        内容头 = 变长(1, 1) + 变长(3, _C2C_CMD)
    return 路由, 内容头


def 构造请求多段(元素们, 群号=None, 用户号=None, 对方uid="", 随机=0, 客户端序号=0, 时间戳=0):
    """多段元素发送请求 → {"cmd","body"}。`元素们` 是若干**已编好的 Elem 字节**。

    **RichText.elems 是 repeated，每个元素各占一个 #2**。
    """
    路由, 内容头 = _路由和内容头(群号, 用户号, 对方uid or "")
    富文本 = b"".join(字节段(2, 元) for 元 in (元素们 or []) if 元)
    消息体 = 字节段(1, 富文本)
    出 = 拼(
        字节段(1, 路由),
        字节段(2, 内容头),
        字节段(3, 消息体),
        变长(4, 客户端序号),
        变长(5, 随机),
        字节段(12, 变长(1, 时间戳)),
    )
    return {"cmd": 命令名, "body": 出}


def 取发送参数(体):
    """从 PbSendMsg 请求体读回 客户端序号(#4)/随机(#5)/时间(#12#1) —— 私聊撤回的唯一凭据。"""
    from untree import 树, _走, _无符
    m = 树(_解(_字节入(体)))
    内 = _走(m, [12])
    return {
        "客户端序号": _无符(m, 4),
        "随机": _无符(m, 5),
        "时间": (_无符(内, 1) if 内 else 0),
    }


def 解发送回包(体):
    """解 SendMessageResponse：#1 result · #2 errMsg · #3 timestamp1 · #11 groupSequence · #14 privateSequence"""
    from untree import 树, _无符, _串
    m = 树(_解(_字节入(体)))
    return {
        "result": _无符(m, 1),
        "errMsg": _串(m, 2) or "",
        "时间": _无符(m, 3),
        "群序号": _无符(m, 11),
        "私聊序号": _无符(m, 14),
    }


# ---------------- 解包（Python 侧 protobuf 解码） ----------------

def _解(数据):
    """裸 protobuf 字节 → {"字段们":[{字段号,类型,值}]}（跟 Rust 解包原语同构）。

    只在这里做一次 bytes→树；动作层其余地方都吃 树。
    """
    项们 = []
    i = 0
    n = len(数据)
    while i < n:
        try:
            key, i = _读varint(数据, i)
        except ValueError:
            break
        号 = key >> 3
        型 = key & 7
        if 型 == 0:
            v, i = _读varint(数据, i)
            项们.append({"字段号": 号, "类型": "varint", "值": v})
        elif 型 == 1:
            if i + 8 > n:
                break
            v = struct.unpack_from("<Q", 数据, i)[0]
            i += 8
            项们.append({"字段号": 号, "类型": "fixed64", "值": v})
        elif 型 == 5:
            if i + 4 > n:
                break
            v = struct.unpack_from("<I", 数据, i)[0]
            i += 4
            项们.append({"字段号": 号, "类型": "fixed32", "值": v})
        elif 型 == 2:
            长, i = _读varint(数据, i)
            if i + 长 > n:
                break
            b = 数据[i:i + 长]
            i += 长
            # 优先当嵌套 protobuf 解一层（常见），失败就当裸 hex —— 跟 Rust 线消息到json 一致
            try:
                内 = _解(b)
                项们.append({"字段号": 号, "类型": "msg", "值": 内})
            except Exception:
                try:
                    项们.append({"字段号": 号, "类型": "bytes", "值": b.hex()})
                except Exception:
                    项们.append({"字段号": 号, "类型": "bytes", "值": ""})
        else:
            break  # 组类型(3/4) 少见，遇到就停（跟 Rust 解码一致宁缺毋滥）
    return {"字段们": 项们}


def _读varint(数据, i):
    v = 0
    移 = 0
    n = len(数据)
    while i < n:
        b = 数据[i]
        i += 1
        v |= (b & 0x7F) << 移
        if b & 0x80 == 0:
            return v, i
        移 += 7
        if 移 > 63:
            break
    raise ValueError("varint 截断")


def 解包(正文):
    """protobuf 字节/hex → 解树.树（Python 侧解码，不走 Rust 解包原语）。"""
    from untree import 树
    return 树(_解(_字节入(正文)))


# ---------------- 撤回 / 历史 / 已读 ----------------

def 构造群撤回(群号, 序号):
    """群消息撤回。序号 = MsgPush 元信息 #5（message_seq），不是 message_id。"""
    信息 = 拼(变长(1, 序号), 变长(2, 0), 变长(3, 0))
    return 拼(变长(1, 1), 变长(2, 群号), 字节段(3, 信息), 字节段(4, 变长(1, 0)))


def 构造私聊撤回(目标uid, 序号, random, 时间, 客户端序号):
    """私聊撤回。字段位置逐字节对过 QQ 自己的包（cap-000969.bin）：
    #1 type · #3 targetUid · #4 info · #5 settings{1:0,2:0} · #6 = 0
    info: #1 客户端序号 #2 随机 #3 消息号 #4 时间 #5=0 #6 序号
    """
    信息 = 拼(
        含零变长(1, 客户端序号),
        变长(2, random),
        变长(3, (0x1000000 << 32) | (int(random) & 0xFFFFFFFF)),
        变长(4, 时间),
        含零变长(5, 0),
        变长(6, 序号),
    )
    设置 = 拼(含零变长(1, 0), 含零变长(2, 0))
    return 拼(变长(1, 1), 字节段(3, 文本=目标uid), 字节段(4, 信息),
              字节段(5, 设置), 含零变长(6, 0))


def 构造拉群历史(群号, 起序号, 止序号):
    信息 = 拼(变长(1, 群号), 变长(2, 起序号), 变长(3, 止序号))
    return 拼(字节段(1, 信息), 变长(2, 1))


def 构造拉私聊历史(对方uid, 时间, 随机, 条数, 方向=True):
    return 拼(
        字节段(1, 文本=对方uid),
        变长(2, 时间),
        变长(3, 随机),
        变长(4, max(1, min(200, int(条数 or 20)))),
        变长(5, 1 if 方向 else 0),
    )


def 构造私聊按序号(对方uid, 起序号, 止序号):
    return 拼(
        字节段(2, 文本=对方uid),
        变长(3, max(0, int(起序号))),
        变长(4, max(1, int(止序号))),
    )


def 构造已读上报(群们=None, 私聊们=None):
    """已读上报。群们 [(群号, lastReadSeq)]；私聊们 [(uid, lastReadTime, lastReadSeq)]。

    请求 #1 群列表{1 群号, 2 序号}、#2 私聊列表{2 uid, 3 时间, 4 序号}
    """
    出 = b""
    for 条 in (群们 or []):
        群号, 序号 = 条[0], 条[1]
        内 = 拼(变长(1, 群号), 变长(2, max(0, int(序号))))
        出 += 字节段(1, 内)
    for 条 in (私聊们 or []):
        uid, 时间, 序号 = 条[0], 条[1], 条[2]
        内 = 拼(字节段(2, 文本=uid), 变长(3, max(0, int(时间))), 变长(4, max(0, int(序号))))
        出 += 字节段(2, 内)
    return 出


def 构造取合并转发(res_id, 自己uid):
    """SsoRecvLongMsg：#1{1{1 自己uid}} · #2 resId · #3 acquire · #15 settings"""
    内 = 拼(字节段(1, 字节段(1, 文本=自己uid)), 字节段(2, 文本=res_id), 变长(3, 1))
    设置 = 拼(变长(1, 2), 变长(2, 0), 变长(3, 0), 变长(4, 0))
    return 拼(字节段(1, 内), 字节段(15, 设置))


# ---------------- 常用 OIDB 构造 ----------------

def _重复(号, 值们):
    """repeated varint —— **不打包**：每个元素自己带一个 tag。

    踩过的坑：按 protobuf 惯例写成 packed（一个长度 + 一串 varint），
    服务端直接回 160101004（看着像「接口没权限」，其实是它按非 packed 解析，
    把长度字节当成了元素）。参照物是逐元素写 tag 的。
    """
    return b"".join(变长(号, v) for v in (值们 or []))


def 构造好友列表(条数=300, cookie=b""):
    """好友列表 FetchFriendListPage 0xfd4_1。

    #2 friendCount 一页多少条 · #4 field4 · #6 field6 · #7 field7=2147483647
    #5 cookie 翻页用（第一页空）
    #10001 body[] { #1 type, #2 { #1 numbers[] } }  type=1 资料键 / type=4 分组键
    #10002 repeated [13578,13579,13573,13572,13568] · #10003 = 4051
    字段 10001/10002/10003 的 tag 是**三字节 varint**（0x8a 0xf1 0x04），别当成 5 号。
    """
    资料键 = [103, 102, 20002, 27394, 102, 105, 107, 20003, 20004, 20020,
             20009, 20011, 20016, 20021, 20031, 20037, 41756, 41757, 42241]
    体 = 拼(
        变长(2, 条数), 变长(4, 0), 变长(6, 1), 变长(7, 2147483647),
        字节段(5, cookie),
    )
    键体 = 拼(变长(1, 1), 字节段(2, _重复(1, 资料键)))
    体 += 字节段(10001, 键体)
    组体 = 拼(变长(1, 4), 字节段(2, _重复(1, [100, 101, 102])))
    体 += 字节段(10001, 组体)
    体 += _重复(10002, [13578, 13579, 13573, 13572, 13568])
    体 += 变长(10003, 4051)
    return 构造Oidb(4052, 1, 体, 0)


def 构造群列表():
    """群列表 0xfe5_2 —— 开关表全置 1（这一族有 33+8+2 个开关）。"""
    开 = [1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
          22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 5001]
    内 = 拼(字节段(1, _重复(1, 开)), 字节段(2, 变长(3, 1)), 字节段(3, 拼(变长(5, 1), 变长(6, 1))))
    return 构造Oidb(4069, 2, 字节段(1, 内), 1)


def 构造群成员列表(群号, cookie=b""):
    """群成员列表 0xfe7_3。

    _成员字段开关：10..201 **逐个全开（步长 1）**。
    之前误写成 step 10（只开 10,20,…,200），把 11 群名片 / 12 等级 /
    17 专属头衔 / 107 权限 全漏了 → role 全是 "member"（连群主都认不出）。
    """
    开关 = b"".join(变长(号, 1) for 号 in range(10, 202))
    体 = 拼(变长(1, 群号), 字节段(4, 开关))
    if cookie:
        体 += 字节段(15, cookie)
    return 构造Oidb(4071, 3, 体, 0)


# 群详情 FetchGroupDetail 0x88d_0 —— 真机抓包 cap-000178 逆出
# body = { 1:537099973(固定值), 2:config }；config = { 1:群号, 2:flags(369字节全字段开关),
#          3:0, 4:0, 5:0, 6:"" }。群号在 config.f1（不是 body.f1）；flags 是一整块
# 369 字节的字段开关（不是逐个变长），少了 QQ 会回 "Analyze oidb body parameter meet error"。
_群详情固定 = 537099973
_群详情flags = bytes([
    0x08, 0x01, 0x10, 0x01, 0x18, 0x01, 0x20, 0x01, 0x28, 0x01, 0x30, 0x01, 0x38, 0x01, 0x40, 0x01,
    0x48, 0x01, 0x50, 0x01, 0x58, 0x01, 0x60, 0x01, 0x68, 0x01, 0x70, 0x01, 0x7a, 0x00, 0x82, 0x01,
    0x00, 0x8a, 0x01, 0x00, 0x92, 0x01, 0x00, 0x98, 0x01, 0x01, 0xa0, 0x01, 0x01, 0xa8, 0x01, 0x01,
    0xb0, 0x01, 0x01, 0xb8, 0x01, 0x01, 0xc2, 0x01, 0x00, 0xca, 0x01, 0x00, 0xd0, 0x01, 0x01, 0xd8,
    0x01, 0x01, 0xe0, 0x01, 0x01, 0xe8, 0x01, 0x01, 0xf0, 0x01, 0x01, 0xf8, 0x01, 0x01, 0x82, 0x02,
    0x00, 0x8a, 0x02, 0x00, 0x90, 0x02, 0x01, 0x9a, 0x02, 0x00, 0xa0, 0x02, 0x01, 0xa8, 0x02, 0x01,
    0xb0, 0x02, 0x01, 0xba, 0x02, 0x00, 0xc2, 0x02, 0x00, 0xca, 0x02, 0x10, 0x0a, 0x00, 0x10, 0x01,
    0x1a, 0x00, 0x20, 0x01, 0x28, 0x01, 0x30, 0x01, 0x38, 0x01, 0x42, 0x00, 0xd2, 0x02, 0x0e, 0x0a,
    0x00, 0x10, 0x01, 0x18, 0x01, 0x20, 0x01, 0x28, 0x01, 0x32, 0x00, 0x38, 0x01, 0xd8, 0x02, 0x01,
    0xe2, 0x02, 0x1e, 0x08, 0x01, 0x12, 0x0a, 0x08, 0x01, 0x10, 0x01, 0x18, 0x01, 0x20, 0x01, 0x28,
    0x01, 0x18, 0x01, 0x20, 0x01, 0x2a, 0x0a, 0x08, 0x01, 0x10, 0x01, 0x18, 0x01, 0x20, 0x01, 0x28,
    0x01, 0xe8, 0x02, 0x01, 0xf0, 0x02, 0x01, 0xf8, 0x02, 0x01, 0x80, 0x03, 0x01, 0x88, 0x03, 0x01,
    0x90, 0x03, 0x01, 0x98, 0x03, 0x01, 0xa0, 0x03, 0x01, 0xa8, 0x03, 0x01, 0xb0, 0x03, 0x01, 0xb8,
    0x03, 0x01, 0xc0, 0x03, 0x01, 0xd0, 0x03, 0x01, 0xd8, 0x03, 0x01, 0xe0, 0x03, 0x01, 0xea, 0x03,
    0x00, 0xf0, 0x03, 0x01, 0xf8, 0x03, 0x01, 0x80, 0x04, 0x01, 0x88, 0x04, 0x01, 0x90, 0x04, 0x01,
    0x98, 0x04, 0x01, 0xa0, 0x04, 0x01, 0xa8, 0x04, 0x01, 0xb0, 0x04, 0x01, 0xb8, 0x04, 0x01, 0xc0,
    0x04, 0x01, 0xd0, 0x04, 0x01, 0xd8, 0x04, 0x01, 0xe0, 0x04, 0x01, 0xe8, 0x04, 0x01, 0xf0, 0x04,
    0x01, 0xf8, 0x04, 0x01, 0x80, 0x05, 0x01, 0x88, 0x05, 0x01, 0x90, 0x05, 0x01, 0x98, 0x05, 0x01,
    0xa0, 0x05, 0x01, 0xa8, 0x05, 0x01, 0xb0, 0x05, 0x01, 0xb8, 0x05, 0x01, 0xc0, 0x05, 0x01, 0xca,
    0x05, 0x00, 0xd8, 0x05, 0x01, 0xe0, 0x05, 0x01, 0xea, 0x05, 0x00, 0xf0, 0x05, 0x01, 0xf8, 0x05,
    0x01, 0x80, 0x06, 0x01, 0x90, 0x06, 0x01, 0x98, 0x06, 0x01, 0xa0, 0x06, 0x01, 0xa8, 0x06, 0x01,
    0xb0, 0x06, 0x01, 0xba, 0x06, 0x00, 0xc0, 0x06, 0x01, 0xd0, 0x06, 0x01, 0xe0, 0x06, 0x01, 0xf2,
    0x06, 0x00, 0x98, 0x07, 0x01, 0xa0, 0x07, 0x01, 0xaa, 0x07, 0x00, 0xb2, 0x07, 0x00, 0xb8, 0x07,
    0x01,
])


def 构造群详情(群号, 自号=0):
    config = 拼(
        含零变长(1, 群号),          # config.f1 = 群号（0 也写）
        字节段(2, _群详情flags),    # config.f2 = flags(369B 全字段开关)
        含零变长(3, 0), 含零变长(4, 0), 含零变长(5, 0),
        含空字节(6, b""),           # config.f6 = ""（显式空串）
    )
    body = 拼(含零变长(1, _群详情固定), 字节段(2, config))
    return 构造Oidb(2189, 0, body, 0)


def 构造取获赞(uid, start=0, limit=20, 查自己=False):
    """名片获赞 GetLike 0x7ed：sub 13=查自己 / 12=查别人"""
    体 = 拼(字节段(1, 文本=uid), 变长(2, 1), 变长(3, 1), 变长(4, 0),
            变长(21, 1), 变长(22, start), 变长(23, limit))
    return 构造Oidb(2029, 13 if 查自己 else 12, 体, 0)


def 构造点赞(目标uid, 次数=1):
    """名片点赞 SendLike 0x7e5_104。

    body{ targetUid, sourceId=71, count } —— **字段号是 11/12/13，不是 1/2/3**！
    写成 1/2/3 服务端回 1001「被点赞 QQ 号非法」（它去 #1 找 uid，那里空）。
    """
    体 = 拼(字节段(11, 文本=目标uid), 变长(12, 71), 变长(13, 次数))
    return 构造Oidb(2021, 104, 体, 0)


def 构造改自己属性(自己uin, tag, 值):
    """改自己资料通用版 SetSelfProfile 0x112a_2 { 1: uin, 2: { 1: tag, 2: 值 } }"""
    内 = 拼(变长(1, tag), 字节段(2, 文本=值))
    体 = 拼(变长(1, 自己uin), 字节段(2, 内))
    return 构造Oidb(4394, 2, 体, 0)


def 构造改昵称(自己uin, 内容):
    """改自己个性签名 SetSelfLongNick 0x112a_2（tag=102）。名字有歧义，它做的是 tag 102 = 个性签名。"""
    return 构造改自己属性(自己uin, 102, 内容)


def 构造输入状态(uid, 聊天类型, 事件):
    """输入状态 SetInputStatus 0xcd4_1 —— 请求表第一项就叫 reqBody，外面还包一层。"""
    内 = 拼(字节段(1, 文本=uid), 变长(2, 聊天类型), 变长(3, 事件))
    return 构造Oidb(3284, 1, 字节段(1, 内), 0)


def 构造翻译(en="", zh="", 词们=None):
    """英译中 0x990_2"""
    翻译体 = 拼(字节段(1, 文本=en), 字节段(2, 文本=zh))
    for 词 in (词们 or []):
        翻译体 += 字节段(3, 文本=词)
    体 = 拼(字节段(2, 翻译体), 变长(10, 1), 变长(12, 1))
    return 构造Oidb(0x990, 2, 体, 0)


def 构造戳一戳(目标uin, 群号=None):
    """戳一戳 SendPoke：0xed3_1 { 1 uin, 2 groupUin, 5 friendUin, 6 ext }"""
    群 = int(群号 or 0)
    poke = 拼(变长(1, 目标uin), 变长(2, 群), 变长(5, 0 if 群 else 目标uin), 变长(6, 0))
    return 构造Oidb(3795, 1, poke, 0)


# ---------------- 群管理造包 ----------------

def 构造踢人(群号, 目标uid, 拒绝添加=False):
    return 拼(变长(1, 群号), 字节段(2, 文本=目标uid), 变长(3, 1 if 拒绝添加 else 0))


def 构造禁言(群号, 目标uid, 时长秒=0):
    return 拼(变长(1, 群号), 字节段(2, 文本=目标uid), 变长(3, 时长秒))


def 构造全员禁言(群号, 启用=True):
    return 拼(变长(1, 群号), 变长(2, 1 if 启用 else 0))


def 构造设管理员(群号, 目标uid, 启用=True):
    return 拼(变长(1, 群号), 字节段(2, 文本=目标uid), 变长(3, 1 if 启用 else 0))


def 构造退群(群号):
    return 变长(1, 群号)


def 构造改群名(群号, 群名):
    return 拼(变长(1, 群号), 字节段(2, 文本=群名))


def 构造设群备注(群号, 备注):
    return 拼(变长(1, 群号), 字节段(2, 文本=备注))


# ---------------------------------------------------------------- 编解码（用户定：也放 Python）
# 字段号在 Python 里一目了然、随手改。Rust 原语只剩 发包/收包/状态/持久化。
# 跟 Rust message_builder / 原语服务.编码段 / 线消息到json 逐字段对齐。

def _hex(b):
    return b.hex() if isinstance(b, (bytes, bytearray)) else (b or "")


def _入(数据_hex=None, 文本=None, 数据=None):
    """三种输入统一成 bytes：hex 串 / 文本 / 裸字节。"""
    if 文本 is not None:
        return 文本.encode("utf-8")
    if 数据 is not None:
        # 数据= 期望 bytes，但也容错 hex str（历史调用混用）
        return bytes(数据) if isinstance(数据, (bytes, bytearray, memoryview)) else bytes.fromhex(str(数据))
    if isinstance(数据_hex, (bytes, bytearray)):
        return bytes(数据_hex)
    s = 数据_hex or ""
    return bytes.fromhex(s) if s else b""


# ---------------- 低层字段编码 ----------------

def 变长编码(值):
    """varint 值本身（不带 tag）。"""
    值 = int(值 or 0) & ((1 << 64) - 1)
    出 = bytearray()
    while True:
        b = 值 & 0x7F
        值 >>= 7
        if 值 == 0:
            出.append(b)
            break
        出.append(b | 0x80)
    return bytes(出)


def 变长(号, 值):
    """varint 字段（值 0 时不写 —— 贴近 protobuf 惯例）。"""
    值 = int(值 or 0)
    if 值 == 0:
        return b""
    return 含零变长(号, 值)


def 含零变长(号, 值):
    """允许为 0 的 varint 字段（关全员禁言 state=0 这种"0 即指令"用）。"""
    return 变长编码((int(号) << 3) | 0) + 变长编码(int(值 or 0))


def 字节段(号, 数据_hex=None, 文本=None, 数据=None):
    """length-delimited 字段（空数据不写）。"""
    b = _入(数据_hex, 文本, 数据)
    if not b:
        return b""
    return 含空字节(号, 数据=b)


def 含空字节(号, 数据_hex=None, 文本=None, 数据=None):
    """允许为空的 length-delimited 字段（清空群名片这种"空值即清除"用）。"""
    b = _入(数据_hex, 文本, 数据)
    return 变长编码((int(号) << 3) | 2) + 变长编码(len(b)) + b


def 拼(*段们):
    """若干段（bytes/hex 串/None）拼成一个 body 的 bytes。"""
    出 = bytearray()
    for s in 段们:
        if not s:
            continue
        if isinstance(s, (bytes, bytearray)):
            出 += s
        else:
            出 += bytes.fromhex(s)
    return bytes(出)


# ---------------- 元素编码（段 → Elem） ----------------

def 文本元素(文本):
    """Elem{ text: TextElem{ 1: 文本 } }"""
    return 字节段(1, 数据=字节段(1, 文本=str(文本 or "")))


def 卡片元素(载荷):
    """Elem{ 51: LightApp{ 1: 0x01 + deflate(JSON) } } —— 卡片/小程序/合并转发预览卡"""
    import zlib
    压 = zlib.compressobj(level=9, wbits=-15)  # raw deflate，跟 flate2 DeflateEncoder 一致
    数据 = b"\x01" + 压.compress(str(载荷).encode("utf-8")) + 压.flush()
    return 字节段(51, 数据=字节段(1, 数据=数据))


def 编码段(段):
    """一个 OneBot 段 JSON → 一个 Elem 字节。对应 Rust 原语服务.编码段（逐字段对齐）。"""
    段 = 段 or {}
    类 = 段.get("type") or ""
    数据 = 段.get("data") or {}
    if 类 == "text":
        文 = 数据.get("text") or 段.get("text") or ""
        return 文本元素(文)
    if 类 == "face":
        idv = 数据.get("id") or 0
        try:
            idv = int(idv)
        except Exception:
            idv = 0
        内 = 含零变长(1, idv) + 含零变长(3, idv + 100)  # faceType = id + 100
        return 字节段(2, 数据=内)
    if 类 == "at":
        # 真机 @ = Text{ 1: "@显示名 ", 12: {3: 2, 4: uin, 9: uid} }（解树 里就是这么读的）。
        # 以前 1 里写的是**裸 QQ 号**、12 里也没有 uid —— QQ 不认成 @，就当普通文字
        # 显示成「@3367589263 哈？」，等于当群报了人家的号（2026-12-16 用户报的）。
        # 现在 1 写「@显示名 」（跟真人那条 "@沫雪 ..." 一模一样），uid 有就带上。
        qq = str(数据.get("qq") or "")
        uin = int(qq) if qq.isdigit() else 0
        名 = str(数据.get("name") or 数据.get("名字") or "").strip()
        if not 名:
            # 名字缺了宁可让调用方改走引用：发「@123456」还是报号
            raise ValueError("at 段缺 name（显示名），要先查到对方群名片/昵称")
        m12 = 变长(3, 2) + 变长(4, uin)
        uid = str(数据.get("uid") or "").strip()
        if uid:
            m12 += 字节段(9, 文本=uid)
        文 = 字节段(1, 文本="@" + 名 + " ") + 字节段(12, 数据=m12)
        return 字节段(1, 数据=文)
    if 类 == "reply":
        # 引用段 Elem45 = SourceMsg（照 Lagrange ReplyEntity.Build 与 SourceMsg 字段表）：
        #   1: origSeqs  ← **群序号 message_seq**（小号，如 898984），不是 message_id！
        #   2: senderUin（0）/ 4: flag（0 = 客户端按 8 的 SourceMsgId 自己拉原消息）
        #   3: time（当前时间）
        #   8: pbReserve = SourceMsgResvAttr{ 2: oriMsgType=2, 3: sourceMsgId=message_id, 6: senderUid }
        # 2026-12-16 之前只写了 1 且塞的是 message_id（几十亿的 msgId）→ 客户端找不到原消息，
        # 引用块显示成「自己 · 1970/01/01 08:00 · 自己的上一句」（用户 17:47 截图报「引用出问题了」）。
        seq = str(数据.get("seq") or "")
        idv = str(数据.get("id") or "")
        # 序号 0 / 非数字 = 拿不到真群序号（2026-12-19 07:38 实锤：消息索引表的「序号」列恒 0，
        # 待回复项把 0 当 seq 发出去 → 服务端 result=120「发送失败」，整条消息被拒）。
        # 宁可不挂引用、老老实实发文字，也不能发一条必被拒的消息。
        # 注意：不许再退回拿 id 当 seq —— msgId 不是群序号，带上一样被拒。
        if not seq.isdigit():
            seq = ""
        if not (seq.isdigit() and int(seq) > 0):
            return b""
        uid = str(数据.get("uid") or "")
        内 = 变长(1, int(seq)) + 变长(3, int(time.time()))
        if idv.isdigit() or uid:
            保 = 变长(2, 2)
            if idv.isdigit():
                保 += 变长(3, int(idv))
            if uid:
                保 += 字节段(6, 文本=uid)
            内 += 字节段(8, 数据=保)
        return 字节段(45, 数据=内)
    if 类 == "custom_face":
        md5_hex = str(数据.get("md5") or "")
        if not md5_hex:
            eid = str(数据.get("emoji_id") or "")
            件 = eid.split("_")
            if len(件) >= 5:
                md5_hex = 件[4]
        if len(md5_hex) != 32:
            raise ValueError("custom_face 段缺 md5 或 emoji_id")
        md5 = bytes.fromhex(md5_hex)
        return 字节段(8, 数据=字节段(13, 数据=md5))
    raise ValueError("还不支持 %s 段" % 类)


# ---------------- Oidb 外壳 / 发送请求 ----------------

OIDB前缀 = "OidbSvcTrpcTcp."
C2C_CMD = 11
命令名 = "MessageSvc.PbSendMsg"


def 构造Oidb(命令, 子命令, body, 保留=0):
    """OidbBase{ 1: command, 2: subCommand, 4: body, 12: 保留 } → {"cmd","body_hex"}。

    `保留` 置 1 的场合（0xfe1_2 / 0xfe5_2 这类 uinForm）不能漏，漏了恒回业务码。
    """
    内 = 拼(
        变长(1, int(命令)),
        变长(2, int(子命令)),
        字节段(4, 数据=body if isinstance(body, (bytes, bytearray)) else bytes.fromhex(body or "")),
        变长(12, int(保留 or 0)),
    )
    cmd = "%s0x%x_%s" % (OIDB前缀, int(命令), int(子命令))
    return {"cmd": cmd, "body_hex": _hex(内)}


def 发解析(原, 命令, 子命令, body, 超时=8.0, 保留=0):
    """造包 + 发包解析 一条龙：直接拿 OneBot 结果。body 可以是 bytes 或 hex。"""
    b = body if isinstance(body, (bytes, bytearray)) else bytes.fromhex(body or "")
    包 = 构造Oidb(命令, 子命令, b, 保留)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 超时})


def _路由和内容头(群号, 用户号, 对方uid):
    if 群号 is not None and 群号 != 0:
        路由 = 字节段(2, 数据=变长(1, int(群号)))
        内容头 = 变长(1, 1)
    else:
        路由内 = 变长(1, int(用户号 or 0))
        if 对方uid:
            路由内 += 字节段(2, 文本=对方uid)
        路由 = 字节段(1, 数据=路由内)
        内容头 = 变长(1, 1) + 变长(3, C2C_CMD)
    return 路由, 内容头


def 构造请求多段(元素们, 群号=None, 用户号=None, 对方uid="", 随机=0, 客户端序号=0, 时间戳=0):
    """多段元素发送请求（MessageSvc.PbSendMsg）。元素们 是若干**已编好的 Elem 字节**。

    **RichText.elems 是 repeated，每个元素各占一个 #2**。
    """
    路由, 内容头 = _路由和内容头(群号, 用户号, 对方uid or "")
    富文本 = b"".join(字节段(2, 数据=元) for 元 in (元素们 or []))
    消息体 = 字节段(1, 数据=富文本)
    出 = 拼(
        字节段(1, 数据=路由),
        字节段(2, 数据=内容头),
        字节段(3, 数据=消息体),
        变长(4, 客户端序号),
        变长(5, 随机),
        字节段(12, 数据=变长(1, 时间戳)),  # ctrl{ msgFlag }
    )
    return {"cmd": 命令名, "body_hex": _hex(出)}


def 取发送参数(体):
    """从 PbSendMsg 请求体读回 客户端序号(#4)/随机(#5)/时间(#12#1) —— 私聊撤回的唯一凭据。"""
    m = 解树(体 if isinstance(体, (bytes, bytearray)) else bytes.fromhex(体 or ""))
    内 = _子解(m, 12)
    return {
        "客户端序号": m.取varint(4) or 0,
        "随机": m.取varint(5) or 0,
        "时间": (内.取varint(1) if 内 else 0) or 0,
    }


def 解发送回包(体):
    """解 SendMessageResponse：#1 result · #2 errMsg · #3 timestamp1 · #11 groupSequence · #14 privateSequence"""
    m = 解树(体 if isinstance(体, (bytes, bytearray)) else bytes.fromhex(体 or ""))
    return {
        "result": m.取varint(1) or 0,
        "errMsg": m.取string(2) or "",
        "时间": m.取varint(3) or 0,
        "群序号": m.取varint(11) or 0,
        "私聊序号": m.取varint(14) or 0,
        "message_id": m.取varint(11) or m.取varint(14) or 0,
    }


# ---------------- 解包（Python 侧 protobuf → JSON 树） ----------------

def _读varint(buf, i):
    出 = 0
    移 = 0
    while i < len(buf):
        b = buf[i]
        i += 1
        出 |= (b & 0x7F) << 移
        if b & 0x80 == 0:
            return 出, i
        移 += 7
        if 移 >= 64:
            break
    return 出, i


def 解树(数据):
    """裸 protobuf 字节 → 解树.树。嵌套只试解一层（跟 Rust 线消息到json 一致）。"""
    from untree import 树
    buf = 数据 if isinstance(数据, (bytes, bytearray)) else bytes.fromhex(数据 or "")
    return 树({"字段们": _解一层(buf) or []})


def _子解(hex_或_树, 号):
    """取 #号 的 bytes 字段再解一层 → 新的 树；不是 bytes/解不开回 None。"""
    from untree import 树
    m = hex_或_树 if isinstance(hex_或_树, 树) else 解树(hex_或_树)
    b = m.取bytes_hex(号)
    if not b:
        return None
    内 = _解一层(bytes.fromhex(b))
    return 树({"字段们": 内}) if 内 is not None else None


def _解一层(buf):
    """解一层 protobuf → 项们列表；解不开/不合法回 None（调用方退 hex）。"""
    项们 = []
    i = 0
    while i < len(buf):
        try:
            键, i = _读varint(buf, i)
        except Exception:
            return None
        号 = 键 >> 3
        型 = 键 & 7
        if 号 == 0:
            return None
        if 型 == 0:
            v, i = _读varint(buf, i)
            项们.append({"字段号": 号, "类型": "varint", "值": v})
        elif 型 == 1:
            if i + 8 > len(buf):
                return None
            v = int.from_bytes(buf[i:i + 8], "little")
            i += 8
            项们.append({"字段号": 号, "类型": "fixed64", "值": v})
        elif 型 == 5:
            if i + 4 > len(buf):
                return None
            v = int.from_bytes(buf[i:i + 4], "little")
            i += 4
            项们.append({"字段号": 号, "类型": "fixed32", "值": v})
        elif 型 == 2:
            长, i = _读varint(buf, i)
            if i + 长 > len(buf):
                return None
            b = buf[i:i + 长]
            i += 长
            项们.append({"字段号": 号, "类型": "bytes", "值": b.hex()})
        else:
            return None
    return 项们 or None


def 解包(正文_hex):
    """发包回的 正文_hex → 解树.树（跟 Rust 解包原语同构，Python 侧解）。"""
    return 解树(bytes.fromhex(正文_hex or ""))


# ================================ 陌生申请构造器（照 message_builder.rs 729-766）================

def 构造陌生申请列表(条数, uk=b""):
    """陌生申请列表 GetDoubtBuddyReq 0xd69_0 { 1:1, 2:{ 1:条数, 2:游标 } }（两层）。"""
    内 = 拼(变长(1, 条数), 字节段(2, 数据=bytes(uk or b"")))
    体 = 拼(变长(1, 1), 字节段(2, 数据=内))
    return 构造Oidb(3433, 0, 体, 0)


def 构造陌生申请拒绝(uid):
    """陌生申请拒绝 RejectDoubtBuddyReq 0xd69_0 { 1:1, 3:{ 1:uid } }。"""
    内 = 拼(字节段(1, 文本=uid))
    体 = 拼(变长(1, 1), 字节段(3, 数据=内))
    return 构造Oidb(3433, 0, 体, 0)


def 构造陌生申请同意(uid):
    """陌生申请同意 approve-doubt-buddy-req 3442 { 1:selfUid(空), 2:targetUid }。"""
    体 = 拼(含空字节(1, 文本=""), 字节段(2, 文本=uid))
    return 构造Oidb(3442, 0, 体, 0)


# ================================ 群文件构造器（照 message_builder.rs 766-900）================

def 构造群分享链接(群号):
    """GetGroupShareLink 0x9060_3（36960_3）。group 在 #12，type=2，保留位=1。"""
    群内 = 拼(变长(1, 群号), 字节段(3, 文本=""), 变长(4, 1))
    体 = 拼(变长(1, 2), 字节段(12, 数据=群内))
    return 构造Oidb(36960, 3, 体, 1)


def 构造群标签(群类型):
    return 构造Oidb(38524, 0, 变长(1, 群类型), 0)


def 构造群待办(群号):
    return 构造Oidb(38004, 0, 拼(变长(1, 群号), 变长(2, 1)), 0)


def 构造发布群文件(群号, 文件id, bus_id):
    """0x6d9_4（1753_4）。"""
    import time as _t
    随机 = (int(_t.time() * 1e9) ^ 0x5BD1) & 0x7FFFFFFF
    内 = 拼(变长(1, bus_id), 字节段(2, 文本=文件id), 变长(3, 随机), 变长(5, 1))
    体 = 拼(变长(1, 群号), 变长(2, 2), 字节段(3, 数据=内))
    return 构造Oidb(1753, 4, 字节段(5, 数据=体), 1)


def 构造转存群文件(群号, 文件id, app_id, bus_id):
    """0x6d9_0（1753_0）。"""
    内 = 拼(变长(1, 群号), 变长(2, app_id), 变长(3, bus_id), 字节段(4, 文本=文件id))
    return 构造Oidb(1753, 0, 字节段(1, 数据=内), 1)


def 构造群文件上传申请(群号, 文件夹, 名字, 本地路径, 大小, sha1, md5, app_id, bus_id, entrance):
    """0x6d6_0（1750_0）上传申请。"""
    import time as _t
    纳 = int(_t.time() * 1e9)
    随机20 = bytes(((纳 >> ((i % 8) * 8)) & 0xFF) ^ ((i * 37) & 0xFF) for i in range(20))
    内 = 拼(变长(1, 群号), 变长(2, app_id), 变长(3, bus_id), 变长(4, entrance),
            字节段(5, 文本=文件夹), 字节段(6, 文本=名字), 字节段(7, 文本=本地路径),
            含零变长(8, 大小), 字节段(9, 数据_hex=sha1), 字节段(10, 数据=随机20),
            字节段(11, 数据_hex=md5), 变长(15, 1))
    return 构造Oidb(1750, 0, 字节段(1, 数据=内), 1)


def 构造群文件上传完成(群号, 文件id, app_id, bus_id):
    """0x6d9_4（1753_4）上传收尾。"""
    import time as _t
    随机 = (int(_t.time() * 1e9) ^ 0x2F31) & 0x7FFFFFFF
    内文件 = 拼(变长(1, bus_id), 字节段(2, 文本=文件id), 含零变长(3, 随机),
               字节段(4, 文本="{}"), 变长(5, 1))
    内 = 拼(变长(1, 群号), 变长(2, app_id), 字节段(3, 数据=内文件))
    return 构造Oidb(1753, 4, 字节段(5, 数据=内), 1)


def 组群文件扩展(文件名, 大小, md5, check_key, file_key, file_id, bus_id, 自己uin, 群号, 主机名, 端口):
    """highway 群/私文件上传扩展字段（FileUploadExt，照 NRM proto-defs/highway.ts 逐字段对齐）。

    FileUploadExt{ entry:pb<100> FileUploadEntry, unknown200:pb<200> }
      FileUploadEntry{ busiBuff:pb<100>, fileEntry:pb<200>, clientInfo:pb<300>,
                       fileNameInfo:pb<400>, host:pb<500> FileUploadHostConfig }
      FileUploadHostConfig{ hosts:pb_repeated<200> FileUploadHost }
      FileUploadHost{ url:pb<1> FileUploadUrl{ unknown:1, host:2 }, port:pb<2> }
    """
    业务 = 拼(变长(1, bus_id), 变长(100, 自己uin), 变长(200, 群号), 变长(400, 群号))
    文件项 = 拼(变长(100, 大小), 字节段(200, 数据=md5), 字节段(300, 数据=check_key),
               字节段(400, 数据=md5), 字节段(600, 文本=file_id), 字节段(700, 数据=file_key))
    客户端 = 拼(变长(100, 3), 字节段(200, 文本="100"), 变长(300, 3),
               字节段(400, 文本="1.1.1"), 变长(600, 4))
    名 = 字节段(100, 文本=文件名)
    # host 块：hosts<200>{ url<1>{unknown:1, host:2}, port:2 }（域名在 url.host，端口在 host.port）
    址 = 拼(变长(1, 1), 字节段(2, 文本=主机名))
    一台 = 拼(字节段(1, 数据=址), 变长(2, 端口))          # FileUploadHost{ url:1, port:2 }
    主机 = 字节段(200, 数据=一台)                           # hosts repeated<200>
    项 = 拼(字节段(100, 数据=业务), 字节段(200, 数据=文件项), 字节段(300, 数据=客户端),
            字节段(400, 数据=名), 字节段(500, 数据=主机))
    return 拼(字节段(100, 数据=项), 变长(200, 0))           # FileUploadExt{ entry:100, unknown200:200 }


# ================================ 私聊文件构造器（照 NRM proto-defs media.ts / message.ts / action.ts）================
# 链路：0xE37_1700 申请 → highway 95 → 0xE37_800 收尾 → PbSendMsg(trans0x211 + msgContent FileExtra)。
# 字段号逐个照抄 NRM：upload-private-file-request.ts / finalize-offline-file.ts /
# buildPrivateFileUploadExt / message.ts sendC2cFile / action.ts RoutingTrans0x211。


def 构造私聊文件上传申请(自己uid, 对方uid, 名字, 大小, sha1, md5, 头md5):
    """0xE37_1700（3639_1700）私聊文件上传申请（preflight）。

    OidbPrivateFileUploadReq{ 1:1700, 19:upload{ 10:senderUid, 20:receiverUid,
      30:fileSize, 40:fileName, 50:md510MCheckSum, 60:sha1CheckSum, 70:localPath,
      110:md5CheckSum }, 101:businessId=3, 102:clientType=1, 200:flagSupportMediaPlatform=1 }。
    md510MCheckSum = 前 10002432 字节（0x98A000）的 md5，不是 10^7（NRM #157 实测）。
    回包 upload 块：10:retCode · 20:retMsg · 90:uuid · 110:boolFileExist · 100:uploadKey
      · 200:fileAddon(fileHash) · 210:rtpMediaPlatformUploadAddress · 220:mediaPlatformUploadKey。
    """
    内 = 拼(字节段(10, 文本=自己uid), 字节段(20, 文本=对方uid),
            含零变长(30, 大小), 字节段(40, 文本=名字),
            字节段(50, 数据=头md5), 字节段(60, 数据=sha1),
            字节段(70, 文本="/"), 字节段(110, 数据=md5))
    体 = 拼(变长(1, 1700), 字节段(19, 数据=内),
            变长(101, 3), 变长(102, 1), 变长(200, 1))
    return 构造Oidb(3639, 1700, 体, 0)


def 构造私聊文件收尾(自己uid, 对方uid, 文件id, 文件hash):
    """0xE37_800（3639_800）c2c 离线文件收尾（finalize，highway 传完后调）。

    OidbOfflineFileFinalizeReq{ 1:800, 10:body{ 10:senderUid, 20:receiverUid,
      30:fileUuid, 40:fileHash }, 101:3, 102:1, 200:1 }。
    回包 10{ 30:metadata{ 3:field3, 100:field100, 101:field101, 110:field110, 130:timestamp1 } }
    —— metadata 组进 PbSendMsg 的 FileExtra.field6（下载路由，缺了部分收端客户端下载失败）。
    """
    内 = 拼(字节段(10, 文本=自己uid), 字节段(20, 文本=对方uid),
            字节段(30, 文本=文件id), 字节段(40, 文本=文件hash))
    体 = 拼(变长(1, 800), 字节段(10, 数据=内),
            变长(101, 3), 变长(102, 1), 变长(200, 1))
    return 构造Oidb(3639, 800, 体, 0)


def 组私聊文件扩展(名字, 大小, md5, sha1, file_id, upload_key, 自己uin, 主机名, 端口):
    """highway 私聊文件上传扩展（FileUploadExt，照 NRM buildPrivateFileUploadExt 逐字段对齐）。

    与群文件版（组群文件扩展）的差别（NRM #157 真机实测）：
      · busiBuff 只写 senderUin(#100) —— 不带 busId：带 102 会让大文件收尾失败
        （上传被收下但永不落成可下载，收端看到文件但下载全挂）
      · checkKey(#300) = sha1（群版是 check_key），md5S2(#400) = md5
      · 外壳多 #1=100 / #2=1，尾 #200=1
    """
    业务 = 变长(100, 自己uin)                       # busiBuff{ senderUin }（0 值字段不上线）
    文件项 = 拼(含零变长(100, 大小), 字节段(200, 数据=md5), 字节段(300, 数据=sha1),
               字节段(400, 数据=md5), 字节段(600, 文本=file_id), 字节段(700, 数据=upload_key))
    客户端 = 拼(变长(100, 3), 字节段(200, 文本="100"), 变长(300, 3),
               字节段(400, 文本="1.1.1"), 变长(600, 4))
    名 = 字节段(100, 文本=名字)
    址 = 拼(变长(1, 1), 字节段(2, 文本=主机名))     # FileUploadUrl{ unknown:1, host:2 }
    一台 = 拼(字节段(1, 数据=址), 变长(2, 端口))    # FileUploadHost{ url:1, port:2 }
    主机 = 字节段(200, 数据=一台)                   # hosts repeated<200>
    项 = 拼(字节段(100, 数据=业务), 字节段(200, 数据=文件项), 字节段(300, 数据=客户端),
            字节段(400, 数据=名), 字节段(500, 数据=主机))
    return 拼(变长(1, 100), 变长(2, 1), 字节段(100, 数据=项), 变长(200, 1))


def 构造私聊文件消息(对方uid, 文件id, 名字, 大小, md5, 文件hash, 元数据, 自己uid,
                 随机, 客户端序号, 时间戳):
    """PbSendMsg（C2C 离线文件）—— 路由走 trans0x211，文件数据走 msgContent（FileExtra）。

    与普通消息（构造请求多段）的三处差别（照 NRM message.ts sendC2cFile + action.ts）：
      · routingHead 是 #15 trans0x211{ 2:ccCmd=4, 8:uid } —— 走常规 c2c 槽会被服务端拒
      · contentHead 不写 c2cCmd（普通 C2C 写的 11 是 go-cqhttp 遗留值，文件消息必须是 0）
      · 文件元数据在 messageBody.msgContent(#2) 的 FileExtra —— 不进 elems，
        服务端不读 richText.notOnlineFile
    元数据 = 0xE37_800 回包 metadata 的 dict（None = 收尾没跑 → 不带 field6）。
    NotOnlineFile 的 fileType(#1)/dangerEvel(#50) 是 0 也必须上线（服务端入参校验查）。
    """
    路由 = 字节段(15, 数据=拼(变长(2, 4), 字节段(8, 文本=对方uid)))
    内容头 = 变长(1, 1)                              # c2cCmd(#3) 不写 = 0
    文件 = 拼(含零变长(1, 0),                        # fileType=0 也要上线
              字节段(3, 文本=文件id), 字节段(4, 数据=md5), 字节段(5, 文本=名字),
              含零变长(6, 大小), 变长(9, 1),           # subcmd=1
              含零变长(50, 0),                        # dangerEvel=0 也要上线
              变长(55, 时间戳 + 7 * 24 * 3600),        # expireTime = now + 7 天
              字节段(57, 文本=文件hash))
    附加 = 字节段(1, 数据=文件)                      # FileExtra{ file:1 }
    if 元数据:
        里 = 拼(变长(1, 元数据.get("field110") or 0),
                字节段(4, 文本=文件id), 字节段(5, 文本=名字),
                变长(6, 元数据.get("field3") or 0),
                字节段(7, 数据=元数据.get("field101") or b""),
                字节段(8, 数据=元数据.get("field100") or b""),
                变长(9, 元数据.get("timestamp1") or 0),
                字节段(14, 文本=文件hash),
                字节段(15, 文本=自己uid), 字节段(16, 文本=对方uid))
        附加 += 字节段(6, 数据=字节段(2, 数据=里))   # FileExtra{ field6: PrivateFileExtra{ field2 } }
    消息体 = 字节段(2, 数据=附加)                    # messageBody{ msgContent:2 }
    出 = 拼(字节段(1, 数据=路由), 字节段(2, 数据=内容头), 字节段(3, 数据=消息体),
            变长(4, 客户端序号), 变长(5, 随机),
            字节段(12, 数据=变长(1, 时间戳)))
    return {"cmd": 命令名, "body_hex": _hex(出)}
