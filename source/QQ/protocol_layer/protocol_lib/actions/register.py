#!/usr/bin/env python3
import importlib
# -*- coding: utf-8 -*-
"""注册.py —— QQ 动作总入口（Python 常变层的分发器）。

对应 Rust 的 actions/mod.rs「接口注册表」，但这一层是 **Python**：
加动作 / 改逻辑 / 组 JSON 都在这里，改完重启就生效，不碰 Rust。

各模块（message / query / group / sticker / media / qzone …）逐个从 Rust 翻译过来，
每个暴露 `处理(原, action, params)`，不认的动作返回 None 让下一个接。
原语经 原语客户端（跨语言到 Rust 原语服务）调。
"""


from primitive_client import 原语

# 逐个翻译好的动作模块登记在这里。
模块们 = []
for _名 in ("message", "query", "group_admin", "account", "friend", "group_settings", "emoji", "media", "space", "forward", "group_extension", "group_file", "flash_photo", "fast_channel", "voice"):
    模块们.append(importlib.import_module(_名))

_原 = None


def _客户端():
    global _原
    if _原 is None:
        _原 = 原语()
    return _原


def 处理动作(action, params):
    """QQ 动作总入口：在 Python 动作库里找，没有模块认领返回 None。

    调用方拿到 None 回「未知动作」。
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
    return None
