#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试引用段.py —— 引用段 Elem45(SourceMsg) 编码的离线断言（永久测试，不依赖 QQ）。

2026-12-16 17:47 用户截图报「引用出问题了」：
  她引用别人那条兔子图，显示成「喵鸣 · 1970/01/01 08:00 · 自己的上一句」。
  根因：造.编码段 reply 分支只写 #1，且塞的是 message_id（msgId，几十亿）——
  QQ 要的是**群序号 message_seq**（小号，如 898984），原消息 id 与发者 uid 要进 #8。
  照 Lagrange ReplyEntity.Build + SourceMsg/SourceMsgResvAttr 字段表修：
    45.1 origSeqs = seq · 45.3 time = now
    45.8 pbReserve = { 2: oriMsgType=2, 3: sourceMsgId(message_id), 6: senderUid }

跑法：python3 测试引用段.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import 造  # noqa: E402
import 解树  # noqa: E402
from 解树 import 成树, 解一个元素  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _拆(elem):
    段 = 解一个元素(elem)
    内 = 成树(造.解树(elem).取bytes_hex(45))
    return 段, 内


def 测_引用段带seq与reserve():
    elem = 造.编码段({"type": "reply", "data": {
        "id": "516627975", "seq": "898984", "uid": "u_C5ahnssretOcFKh3j1tnxw"}})
    段, 内 = _拆(elem)
    是(段 and 段.get("类型") == "引用", "没解成引用段: %r" % (段,))
    是(段.get("seq") == 898984, "45.1 该是群序号 898984: %r" % (段,))
    是((内.取varint(3) or 0) > 1700000000, "45.3 该带当前时间戳: %r" % (内.取varint(3),))
    保 = 成树(内.取bytes_hex(8))
    是(保.取varint(2) == 2, "8.2 oriMsgType 该是 2: %r" % (保.取varint(2),))
    是(保.取varint(3) == 516627975, "8.3 sourceMsgId 该是 message_id: %r" % (保.取varint(3),))
    是(保.取string(6) == "u_C5ahnssretOcFKh3j1tnxw", "8.6 该是发送者 uid: %r" % (保.取string(6),))


def 测_只给id退回旧行为不抛错():
    elem = 造.编码段({"type": "reply", "data": {"id": "516627975"}})
    段, 内 = _拆(elem)
    是(段 and 段.get("类型") == "引用", "只给 id 也该能编出引用段: %r" % (段,))
    是(段.get("seq") == 516627975, "只给 id 时 45.1 退回用 id: %r" % (段,))
    保 = 成树(内.取bytes_hex(8))
    是(保.取varint(3) == 516627975, "只给 id 时 8.3 也要有: %r" % (保.取varint(3),))


def 测_没有id也不崩():
    elem = 造.编码段({"type": "reply", "data": {}})
    段, 内 = _拆(elem)
    是(段 and 段.get("类型") == "引用", "空 data 也该能编: %r" % (段,))
    是(段.get("seq") == 0, "没给 seq 时为 0: %r" % (段,))


if __name__ == "__main__":
    测_引用段带seq与reserve()
    测_只给id退回旧行为不抛错()
    测_没有id也不崩()
    print("PASS —— 测试引用段 全绿，共 %d 断言" % 断言数[0])
