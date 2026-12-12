#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动作入口.py —— QQ 动作层进程入口（Python 常变层的 worker）。

把 动作库.注册.处理动作 挂成一个本地服务，供 Rust 协议端的 处理动作 转发过来
（跟 B站/抖音 的 动作worker 同款线协议：一行 JSON 请求 {"action","params"}，
一行 JSON 结果）。Python 动作经 原语客户端 调 Rust 原语（造包/发包/解包）。

于是 QQ 的动作链是：
    机器人 → Rust OneBot 骨架 → Rust 协议端.处理动作 →（转发）→ 本进程 Python 动作库
           →（原语）→ Rust 原语服务（造包/发包/解包）→ QQ 载荷
动作逻辑全在 Python（常变好改），协议原语在 Rust（不变编译）。
"""

import json
import os
import socket
import sys
import threading

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)
sys.path.insert(0, os.path.dirname(本层))          # 协议库/（原语客户端.py 在这层）
sys.path.insert(0, "/home/Rinagi/Downloads/Bot/连接/源码/OneBot")

import 注册  # noqa: E402  动作总入口（分发到 message/query/group/…）


def 启动(端点="127.0.0.1:3031"):
    主机, _, 港 = 端点.rpartition(":")
    套 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    套.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    套.bind((主机 or "127.0.0.1", int(港 or 3031)))
    套.listen(8)
    print("[QQ动作层] Python 动作库已挂：监听 %s:%s" % (主机, 套.getsockname()[1]), flush=True)
    while True:
        连, _ = 套.accept()
        threading.Thread(target=_陪, args=(连,), daemon=True).start()


def _陪(连):
    try:
        缓 = b""
        while True:
            while b"\n" not in 缓:
                块 = 连.recv(65536)
                if not 块:
                    return
                缓 += 块
            行, 缓 = 缓.split(b"\n", 1)
            try:
                请求 = json.loads(行.decode("utf-8") or "{}")
            except Exception:                                    # noqa: BLE001
                连.sendall((json.dumps({"status":"failed","retcode":1400,
                    "message":"请求不是 JSON","data":None})+"\n").encode())
                continue
            动作 = str(请求.get("action") or "")
            参数 = 请求.get("params") or {}
            try:
                回 = 注册.处理动作(动作, 参数)
            except Exception as e:                              # noqa: BLE001
                回 = {"status":"failed","retcode":1500,
                      "message":"%s: %s" % (type(e).__name__, e),"data":None}
            if 回 is None:
                # Python 动作库没这个动作 → 回 None，让 Rust 兜底
                回 = {"__未翻__": True}
            连.sendall((json.dumps(回, ensure_ascii=False, default=str)+"\n").encode())
    except Exception as e:                                      # noqa: BLE001
        print("[QQ动作层] 连接异常：%s" % e, flush=True)
    finally:
        try:
            连.close()
        except Exception:                                      # noqa: BLE001
            pass


if __name__ == "__main__":
    启动(os.environ.get("QQ_ACTION_WORKER", "127.0.0.1:3031"))
