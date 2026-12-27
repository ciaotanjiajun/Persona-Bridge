#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语客户端.py —— Python 动作层调 QQ 协议「原语」的客户端（跨语言到 Rust）。

分层（2026-12-12 用户定）：固定/不常变的协议原语（造包/发包/解包/状态）在 Rust，
常变的动作编排在 Python。本文件是 Python 侧那头——一行 JSON 一个原语调用。

用法：
    from primitive_client import 原语
    r = 原语("127.0.0.1:3020")
    我 = r.调("取自己账号")                      # → "1508472365"
    包 = r.调("构造群列表")                       # → {"cmd":..,"body_hex":..}
    回 = r.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"]})
    树 = r.调("解包", {"正文_hex": 回["正文_hex"]})  # → protobuf 的 JSON 树

二进制一律 hex 编码过线；解包在 Rust 侧做好，Python 拿纯 JSON 树，不碰 protobuf。
"""

import json
import os
import socket


class 原语:
    """一个 QQ 协议端的原语端点（Rust 原语服务）。连接一次，可多次调。"""

    def __init__(self, 端点="127.0.0.1:3020"):
        主机, _, 港 = str(端点).rpartition(":")
        self._主机 = 主机 or "127.0.0.1"
        self._端口 = int(港 or 0)
        self._套 = None

    # ------------------------------------------------------------- 对外
    def 调(self, 原语名, 参数=None):
        """调一个原语，返回 `值`；失败抛 RuntimeError（带 Rust 侧的错）。"""
        请求 = json.dumps({"原语": 原语名, "参数": 参数 or {}},
                          ensure_ascii=False) + "\n"
        try:
            if self._套 is None:
                self._套 = socket.create_connection((self._主机, self._端口), timeout=8)
                self._套.settimeout(30)
            self._套.sendall(请求.encode("utf-8"))
            行 = self._读行()
        except Exception as e:                                    # noqa: BLE001
            self.关()
            raise RuntimeError("原语 %s 调用失败：%s" % (原语名, e))
        if 行 is None:
            self.关()
            raise RuntimeError("原语 %s：Rust 侧关了连接" % 原语名)
        try:
            答 = json.loads(行)
        except Exception as e:                                    # noqa: BLE001
            raise RuntimeError("原语 %s 回包不是 JSON：%s" % (原语名, e))
        if not 答.get("ok"):
            raise RuntimeError("原语 %s 报错：%s" % (原语名, 答.get("错")))
        return 答.get("值")

    def 关(self):
        try:
            if self._套:
                self._套.close()
        except Exception:                                        # noqa: BLE001
            pass
        self._套 = None

    # ------------------------------------------------------------- 内部
    def _读行(self):
        缓 = b""
        while b"\n" not in 缓:
            块 = self._套.recv(65536)
            if not 块:
                return None
            缓 += 块
        行, _ = 缓.split(b"\n", 1)
        return 行.decode("utf-8", "replace")


def 端点():
    """动作层该连哪个原语端点（跟 Rust 侧 QQ_PRIMITIVE_PORT 对齐）。"""
    return os.environ.get("QQ_PRIMITIVE_ENDPOINT", "127.0.0.1:3020")
