#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试at段.py —— @ 段编解码的纯离线断言（永久测试，不依赖 QQ）。

2026-12-16 用户报「群里 @ 人显示成 @3367589263（报 QQ 号）」：
  造.编码段 的 at 分支把 **裸 QQ 号** 写进 Text.1、12 里也没有 uid，
  QQ 不认成 @，当普通文字发出去。
真机证据（协议端.db 消息历史里真人那条）：
  Text.1 = "@沫雪 "（@ + 显示名 + 空格），12 = {3: 2, 4: uin, 9: uid}
现在：1 写 "@显示名 "、12 带 uid（有就带）；没 name 直接抛错，不许退回报号。

跑法：python3 测试at段.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import make as 造  # noqa: E402
import untree  # noqa: E402
from untree import 解一个元素  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_at带名字和uid():
    elem = 造.编码段({"type": "at", "data": {
        "qq": "785018504", "name": "沫雪", "uid": "u_abc"}})
    段 = 解一个元素(elem)
    是(段 and 段.get("类型") == "at", "没解成 at 段: %r" % (段,))
    是(str(段.get("qq")) == "785018504", "qq 错: %r" % (段,))
    是(段.get("名字") == "@沫雪 ", "Text.1 该是 '@沫雪 '（带空格）: %r" % (段,))
    是(段.get("uid") == "u_abc", "uid 没带进 12.9: %r" % (段,))


def 测_at没uid也能解():
    elem = 造.编码段({"type": "at", "data": {"qq": "785018504", "name": "沫雪"}})
    段 = 解一个元素(elem)
    是(段 and 段.get("类型") == "at", "无 uid 时没解成 at: %r" % (段,))
    是(段.get("名字") == "@沫雪 ", "无 uid 时名字错: %r" % (段,))
    是(段.get("uid") == "", "无 uid 时不该有 uid: %r" % (段,))


def 测_at没名字直接拒():
    try:
        造.编码段({"type": "at", "data": {"qq": "785018504"}})
    except ValueError as e:
        是("name" in str(e), "报错文案该提到 name: %s" % e)
        return
    raise AssertionError("没 name 的 at 段该抛 ValueError（不许退回报号）")


def 测_没名字不接受空串():
    try:
        造.编码段({"type": "at", "data": {"qq": "785018504", "name": "   "}})
    except ValueError:
        return
    raise AssertionError("name 只有空白也该拒")


if __name__ == "__main__":
    测_at带名字和uid()
    测_at没uid也能解()
    测_at没名字直接拒()
    测_没名字不接受空串()
    print("PASS —— 测试at段 全绿，共 %d 断言" % 断言数[0])
