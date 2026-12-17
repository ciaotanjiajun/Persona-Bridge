#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""转写信箱.py —— 语音转写（pttTrans）结果的收发信箱。

为什么要这个信箱：pttTrans 是「发请求 → 服务端异步推结果」两段式。
同步回包只说收到（errCode=0，正文里**没有**文字），真正转出来的字走
MsgPush 的 0x210/61 推回来（2026-12-17 真机抓包实证：请求 mid=1709492975，
回包 65 字节无正文，随后一条 0x210/61 推送里带着「不是，这玩意儿咋溜呀？…」）。

所以 fetch_ptt_text 发完请求就在这等推送；协议端收包线程收到推送往这填。
"""

import threading
import time

_锁 = threading.Lock()
_信箱 = {}          # msgId -> {"事件": Event, "文本": str, "时间": ts}
_保留秒 = 300       # 信箱最多留 5 分钟，防止长跑堆积


def _清旧(现在=None):
    """丢掉过期条目（调用方已持锁）。"""
    现在 = 现在 or time.time()
    for mid in list(_信箱):
        位 = _信箱[mid]
        if 现在 - (位.get("时间") or 现在) > _保留秒:
            _信箱.pop(mid, None)


def 记(msgId, 文本):
    """推送回来时填一条（协议端收包线程调）。"""
    mid = int(msgId or 0)
    if not mid:
        return
    with _锁:
        _清旧()
        位 = _信箱.setdefault(mid, {"事件": threading.Event(), "文本": "", "时间": 0})
        位["文本"] = str(文本 or "")
        位["时间"] = time.time()
        位["事件"].set()


def 取(msgId):
    """只看已经到的，不等。"""
    with _锁:
        位 = _信箱.get(int(msgId or 0))
        return (位 or {}).get("文本", "")


def 等(msgId, 超时=8.0):
    """等这条消息的转写文本；超时返回空串（不猜、不编）。"""
    mid = int(msgId or 0)
    if not mid:
        return ""
    with _锁:
        _清旧()
        位 = _信箱.setdefault(mid, {"事件": threading.Event(), "文本": "", "时间": time.time()})
        事件 = 位["事件"]
    if 事件.is_set():
        return 取(mid)
    事件.wait(max(0.0, float(超时)))
    return 取(mid)


def 清(msgId=None):
    """清一条或全清（测试/收尾用）。"""
    with _锁:
        if msgId is None:
            _信箱.clear()
        else:
            _信箱.pop(int(msgId), None)
