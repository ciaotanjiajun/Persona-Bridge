#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""注册.py —— QQ 动作总入口（Python 常变层的分发器）。

对应 Rust 的 actions/mod.rs「接口注册表」，但这一层是 **Python**：
加动作 / 改逻辑 / 组 JSON 都在这里，改完重启就生效，不碰 Rust。

各模块（message / query / group / sticker / media / qzone …）逐个从 Rust 翻译过来，
每个暴露 `处理(原, action, params)`，不认的动作返回 None 让下一个接。
原语经 原语客户端（跨语言到 Rust 原语服务）调。
"""

import os

from 原语客户端 import 原语, 端点

# 逐个翻译好的动作模块登记在这里（还没翻的先不登记，走 Rust 兜底）。
模块们 = []
for _名 in ("message", "query", "group", "account", "friend", "group_settings", "sticker", "media", "qzone", "forward", "group_ext", "group_file", "flash", "highway", "voice"):
    try:
        模块们.append(__import__(_名))
    except Exception as e:                                       # noqa: BLE001
        print("[动作库] 加载 %s 失败：%s" % (_名, e), flush=True)

_原 = None


def _客户端():
    global _原
    if _原 is None:
        _原 = 原语(端点())
    return _原


def 处理动作(action, params):
    """QQ 动作总入口：先在 Python 动作库里找，找不到返回 None（让 Rust 兜底）。

    这样可以**渐进翻译**：已翻好的动作走 Python，没翻的继续走 Rust actions，
    互不影响，翻一个接一个。
    """
    原 = _客户端()
    for m in 模块们:
        try:
            r = m.处理(原, action, params)
        except Exception as e:                                   # noqa: BLE001
            return {"status": "failed", "retcode": 1500,
                    "message": "%s: %s" % (type(e).__name__, e), "data": None}
        if r is not None:
            return r
    return None  # 没翻的动作，走 Rust 兜底
