#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动作入口.py —— QQ 动作层进程入口（Python 常变层的 worker）。

把 动作库.注册.处理动作 挂成一个本地服务，同时接受两种协议：
  · 行协议：一行 JSON {"action","params"} → 一行 JSON 结果（全量测试.py / Rust 转发用）
  · HTTP POST：POST /<action> + JSON body（机器人 消息通道.http_json 直接调用）

Python 动作经 原语客户端 调 Rust 原语（造包/发包/解包）。

于是 QQ 的动作链是：
    机器人 → HTTP POST :3000/<action> → 本进程 Python 动作库
           →（原语）→ Rust 原语服务（造包/发包/解包）→ QQ 载荷
动作逻辑全在 Python（常变好改），协议原语在 Rust（不变编译）。
"""

import json
import os
import socket
import sys
import threading

本层 = os.path.dirname(os.path.abspath(__file__))
协议库 = os.path.dirname(本层)
sys.path.insert(0, 本层)
# 先认协议库自己的 primitive_client（进程内直调 primitive_service），
# 别让 OneBot 下那份旧的 Rust 3020 客户端抢了同名 import。
sys.path.insert(0, 协议库)
# QQ 协议端会从同一个协议项目根计算 OneBot 路径。
源码根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
_onebot = os.path.join(源码根, "OneBot")
if _onebot not in sys.path:
    sys.path.append(_onebot)

import register as 注册  # noqa: E402  动作总入口（分发到 message/query/group/…）


def 启动(端点="127.0.0.1:3031"):
    主机, _, 港 = 端点.rpartition(":")
    套 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    套.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    套.bind((主机 or "127.0.0.1", int(港 or 3031)))
    套.listen(8)
    print("[QQ动作层] Python 动作库已挂：监听 %s:%s（HTTP+行协议双栈）" % (主机, 套.getsockname()[1]), flush=True)
    while True:
        连, _ = 套.accept()
        threading.Thread(target=_陪, args=(连,), daemon=True).start()


def _是HTTP请求(首行):
    """首行是不是 HTTP 请求行（POST /xxx HTTP/1.1）。"""
    return 首行.startswith((b"POST ", b"GET ", b"PUT ", b"DELETE ", b"OPTIONS "))


def _陪HTTP(连, 首行, 剩):
    """HTTP POST /<action> + JSON body → HTTP 200 + JSON result。"""
    try:
        # 解析请求行：POST /get_image HTTP/1.1
        部 = 首行.decode("utf-8", "replace").split()
        方法 = 部[0] if 部 else ""
        路径 = 部[1] if len(部) > 1 else "/"
        动作 = 路径.lstrip("/").split("?")[0]     # /get_image → get_image

        # 读 header 直到空行，拿 Content-Length
        缓 = 剩
        while b"\r\n\r\n" not in 缓 and b"\n\n" not in 缓:
            块 = 连.recv(65536)
            if not 块:
                break
            缓 += 块
        if b"\r\n\r\n" in 缓:
            头部字节, 缓 = 缓.split(b"\r\n\r\n", 1)
        elif b"\n\n" in 缓:
            头部字节, 缓 = 缓.split(b"\n\n", 1)
        else:
            头部字节, 缓 = 缓, b""

        内容长度 = 0
        for 行 in 头部字节.decode("utf-8", "replace").splitlines():
            if 行.lower().startswith("content-length:"):
                try:
                    内容长度 = int(行.split(":", 1)[1].strip())
                except ValueError:
                    内容长度 = 0

        # 读 body
        while len(缓) < 内容长度:
            块 = 连.recv(65536)
            if not 块:
                break
            缓 += 块
        体 = 缓[:内容长度]

        # 解析参数
        try:
            参数 = json.loads(体.decode("utf-8") or "{}") if 体 else {}
        except Exception:                                       # noqa: BLE001
            参数 = {}
        if not isinstance(参数, dict):
            参数 = {}

        # 执行动作
        try:
            回 = 注册.处理动作(动作, 参数)
        except Exception as e:                                  # noqa: BLE001
            回 = {"status": "failed", "retcode": 1500,
                  "message": "%s: %s" % (type(e).__name__, e), "data": None}
        if 回 is None:
            回 = {"status": "failed", "retcode": 1404,
                  "message": "未知动作：%s" % 动作, "data": None}

        # 回 HTTP 响应
        响应体 = json.dumps(回, ensure_ascii=False, default=str).encode("utf-8")
        响应头 = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n"
            "\r\n" % len(响应体)
        ).encode("utf-8")
        连.sendall(响应头 + 响应体)
    except Exception as e:                                      # noqa: BLE001
        print("[QQ动作层] HTTP 处理异常：%s" % e, flush=True)
        try:
            错 = json.dumps({"status": "failed", "retcode": 1500,
                             "message": str(e), "data": None}).encode()
            连.sendall(
                ("HTTP/1.1 500 Internal Server Error\r\n"
                 "Content-Type: application/json\r\n"
                 "Content-Length: %d\r\n\r\n" % len(错)).encode() + 错)
        except Exception:                                      # noqa: BLE001
            pass


def _陪行协议(连, 首行, 剩):
    """行协议：一行 JSON {"action","params"} → 一行 JSON 结果。"""
    缓 = 剩
    行 = 首行
    try:
        while True:
            try:
                请求 = json.loads(行.decode("utf-8") or "{}")
            except Exception:                                    # noqa: BLE001
                连.sendall((json.dumps({"status":"failed","retcode":1400,
                    "message":"请求不是 JSON","data":None})+"\n").encode())
            else:
                动作 = str(请求.get("action") or "")
                参数 = 请求.get("params") or {}
                try:
                    回 = 注册.处理动作(动作, 参数)
                except Exception as e:                              # noqa: BLE001
                    回 = {"status":"failed","retcode":1500,
                          "message":"%s: %s" % (type(e).__name__, e),"data":None}
                if 回 is None:
                    回 = {"status": "failed", "retcode": 1404,
                          "message": "未知动作：%s" % 动作, "data": None}
                连.sendall((json.dumps(回, ensure_ascii=False, default=str)+"\n").encode())
            # 下一行
            while b"\n" not in 缓:
                块 = 连.recv(65536)
                if not 块:
                    return
                缓 += 块
            行, 缓 = 缓.split(b"\n", 1)
    except Exception:                                          # noqa: BLE001
        pass


if __name__ == "__main__":
    启动(os.environ.get("QQ_ACTION_WORKER", "127.0.0.1:3031"))


def _陪(连):
    """连接处理线程：读首行，判协议，派给 _陪HTTP 或 _陪行协议。"""
    try:
        首行 = 连.recv(4096)
        if not 首行:
            连.close()
            return
        # 找到第一个换行，剩下的给处理函数
        i = 首行.find(b"\n")
        if i >= 0:
            剩 = 首行[i+1:]
            首行 = 首行[:i]
        else:
            剩 = b""
        if _是HTTP请求(首行):
            _陪HTTP(连, 首行, 剩)
        else:
            _陪行协议(连, 首行, 剩)
    except Exception:
        try:
            连.close()
        except Exception:
            pass
