#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语客户端.py —— Python 动作层调 Python 协议原语的入口。

A1：原语全部在 原语服务.py 里，`原语.调(名, 参数)` 直接调用 原语服务.执行。
"""


class 原语:
    """调原语：`调(名, 参数)` 发一个原语、拿结果。"""

    def 调(self, 名, 参数=None):
        import primitive_service as 原语服务
        try:
            return 原语服务.执行(名, 参数 or {})
        except Exception as e:
            raise RuntimeError("原语 %s 调用失败：%s" % (名, e))
