#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语客户端.py —— Python 动作层调 Rust 协议原语的跨语言客户端。

分层（固定=编译/Rust，扩展=Python）：
    Rust 只出「字段→字节 / 字节→树 / 发包」这些**不变的协议原语**（编译一次）。
    Python 调它们拼包（造.py）、解包取值（解树.py）、做全部动作业务（常变好改）。

线协议跟 动作入口.py / B站抖音 的动作worker 一致：**一行一个 JSON，一行一个结果**。
    请求  {"原语":"变长","参数":{"号":1,"值":123}}   或   {"原语":"发包解析","参数":{...}}
    回    {"ok":true,"值":...}  /  {"ok":false,"错误":"..."}

Rust 侧对端是 qq-protocol 的「原语服务」（引擎服务.rs）。
"""

import json
import os
import socket
import threading


def 端点():
    """Rust 原语服务的地址（host:port）。

    优先环境变量 QQ_PRIMITIVE_ENDPOINT；没有就退回 127.0.0.1:3020（跟 Rust 原语服务 main.rs 的默认一致）。
    """
    环 = os.environ.get("QQ_PRIMITIVE_ENDPOINT", "").strip()
    if 环:
        主机, _, 港 = 环.rpartition(":")
        return 主机 or "127.0.0.1", int(港 or 3020)
    return "127.0.0.1", 3020


class 原语:
    """一条到 Rust 原语服务的连接。`调(名, 参数)` 发一个原语、拿结果。"""

    def __init__(self, 端=None):
        self._主机, self._端口 = 端 if 端 else 端点()
        self._套 = None
        # 一条 socket 一次只能一个人用：并发 原.调 会在同一条连接上收发串包，
        # 症状是回包对不上号、卡死。加锁串行化。
        self._锁 = threading.Lock()

    def 调(self, 名, 参数=None):
        """调一个原语。A1：优先直调 Python 原语服务（原语服务.py），不走 socket 到 Rust。"""
        # A1 彻底派：原语全在 Python，直调 原语服务.执行
        try:
            import 原语服务
            return 原语服务.执行(名, 参数 or {})
        except ImportError:
            pass                      # 没有 Python 原语服务 → 退回 socket（兼容）
        except Exception as e:
            raise RuntimeError("原语 %s 调用失败：%s" % (名, e))
        with self._锁:
            请求 = {"原语": 名, "参数": 参数 or {}}
            try:
                答 = self._往返(请求)
            except Exception as e:                               # noqa: BLE001
                raise RuntimeError("原语 %s 调用失败：%s" % (名, e))
            if isinstance(答, dict) and 答.get("ok") is False:
                raise RuntimeError("原语 %s 被拒：%s" % (名, 答.get("错误") or "?"))
            return 答.get("值") if isinstance(答, dict) and "值" in 答 else 答

    # ---------------------------------------------------------------- 内部
    def _往返(self, 请求):
        套 = self._连()
        try:
            体 = (json.dumps(请求, ensure_ascii=False, default=str) + "\n").encode("utf-8")
            套.sendall(体)
            行 = self._读行(套)
            if 行 is None:
                raise RuntimeError("原语服务关了连接")
            return json.loads(行)
        except Exception:
            self._断()
            raise

    def _连(self):
        if self._套 is None:
            self._套 = socket.create_connection((self._主机, self._端口), timeout=10)
            self._套.settimeout(30)
        return self._套

    def _断(self):
        try:
            if self._套:
                self._套.close()
        except Exception:                                        # noqa: BLE001
            pass
        self._套 = None

    def _读行(self, 套):
        缓 = b""
        while b"\n" not in 缓:
            块 = 套.recv(65536)
            if not 块:
                return None
            缓 += 块
        行, _ = 缓.split(b"\n", 1)
        return 行.decode("utf-8", "replace")
