#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动作worker.py —— 让 Python 协议端挂到 Rust OneBot 骨架上的「动作后端」。

为什么有它（架构分层，2026-12-12）：
    OneBot 共用层（HTTP + token 鉴权 + action 路由 + 11/12 翻译 + 投递）已经 Rust 化
    （连接/源码/OneBot/源码层 的 动作服务.rs / onebot端.rs）。但 B 站 / 抖音的
    **协议层仍是 Python**（平台规则总在变、逆向签名/HTTP 用 Python 更顺手）。
    这两者之间就靠本文件接线：Rust 收到一个 action → 本地 socket 转发到这里 →
    这里跑协议端的 `处理动作` → 结果回给 Rust → Rust 投回机器人。

    于是「OneBot 那一行」只有一份（Rust），平台知识各归各的语言：
        Rust  OneBot 骨架（不常改、编译一次永久跑）
        Python 协议层（B站/抖音，天天改、改完重启就生效）

接口跟原来的 `动作服务(协议端, 主机, 端口, token)` 一致（启动/停），
所以协议端 main() 里换一行 import 就接上，别的都不用动。
它自己**不起 HTTP**，只起一个本地 TCP 端点等 Rust 来连。
"""

import json
import os
import socket
import threading
import time

import 日志控制


def _端点():
    """Rust ↔ Python 的动作端点（Python 侧**监听**，Rust 连过来）。

    优先环境变量 ONEBOT_ACTION_ENDPOINT（host:port），没有就退回文件约定：
    账号目录下 `动作端点.json`（{"host":..,"port":..}，由启动入口统一分配，两端都读同一份）。
    """
    环 = os.environ.get("ONEBOT_ACTION_ENDPOINT", "").strip()
    if 环:
        主机, _, 港 = 环.rpartition(":")
        return 主机 or "127.0.0.1", int(港 or 0)
    return "127.0.0.1", 0


class 动作worker:
    def _服务(self):
        """接受 Rust 骨架的连接，读一行 action，答一行结果。"""
        while self._跑:
            try:
                连, _ = self._监听.accept()
            except socket.timeout:
                continue
            except Exception:
                if self._跑:
                    time.sleep(0.1)
                continue
            try:
                行 = self._读行(连)
                if 行:
                    self._答一行(连, 行)
            except Exception:
                pass
            finally:
                try:
                    连.close()
                except Exception:
                    pass

    """把 `协议端.处理动作` 挂到 Rust OneBot 骨架的本地动作后端。

    跟旧 `动作服务` 同接口：`启动()` 起线程、`停()` 收工。
    这里**监听**一个本地端点，等 Rust 动作服务连过来转发 action。
    """

    def __init__(self, 协议端, 主机=None, 端口=None, token=None):
        self.协议端 = 协议端
        self.token = token or ""
        self._主机, self._端口 = _端点()
        self._监听 = None
        self._跑 = False

    def 启动(self):
        self._跑 = True
        self._监听 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._监听.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._监听.bind((self._主机, self._端口))
        self._监听.listen(8)
        self._监听.settimeout(1.0)
        # 回填实际端口（端口 0 自动分配时有用，写回端点文件给 Rust 读）
        self._端口 = self._监听.getsockname()[1]
        self._写端点()
        threading.Thread(target=self._服务, daemon=True,
                         name="onebot-action-worker").start()
        日志控制.打("常规", "动作后端已挂到 Rust OneBot（监听 %s:%s）"
                            % (self._主机, self._端口))
        return self

    def 停(self):
        self._跑 = False
        try:
            if self._监听:
                self._监听.close()
        except Exception:                                        # noqa: BLE001
            pass

    # ---- HTTP 直接服务（不依赖 Rust） ----
    def 起HTTP(self, 主机=None, 端口=None, token=None):
        """直接起 HTTP 动作服务（POST /<action> + JSON body），不等 Rust。

        跟 QQ 动作入口.py 同协议：机器人 http_json 直接调。
        """
        import http.server
        import urllib.parse
        _host = 主机 or "127.0.0.1"
        _port = int(端口 or 0)
        _token = token or self.token or ""
        _协议端 = self.协议端

        class _Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                路 = self.path.split("?")[0].lstrip("/")
                if _token:
                    auth = self.headers.get("Authorization") or ""
                    if auth not in ("Bearer " + _token, "Token " + _token, _token):
                        self.send_response(403)
                        self.end_headers()
                        self.wfile.write(b'{"status":"failed","retcode":1403}')
                        return
                try:
                    长 = int(self.headers.get("Content-Length") or 0)
                    体 = self.rfile.read(长) if 长 else b"{}"
                    import json as _j
                    params = _j.loads(体) if 体.strip() else {}
                except Exception:
                    params = {}
                try:
                    答 = _协议端.处理动作(路, params)
                except Exception as e:
                    答 = {"status": "failed", "retcode": 1500, "message": str(e)}
                import json as _j
                出 = _j.dumps(答, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(出)))
                self.end_headers()
                self.wfile.write(出)

        self._http = http.server.ThreadingHTTPServer((_host, _port), _Handler)
        self._http_port = self._http.server_address[1]
        threading.Thread(target=self._http.serve_forever, daemon=True,
                         name="onebot-http").start()
        日志控制.打("常规", "HTTP 动作服务已挂 http://%s:%d（不依赖 Rust）"
                            % (_host, self._http_port))
        return self._http_port

    def 停HTTP(self):
        try:
            if self._http:
                self._http.shutdown()
        except Exception:                                        # noqa: BLE001
            pass

    def _写端点(self):
        try:
            目 = getattr(self.协议端, "账号目录", "") or ""
            if 目:
                with open(os.path.join(目, "动作端点.json"), "w", encoding="utf-8") as f:
                    json.dump({"host": self._主机, "port": self._端口}, f, ensure_ascii=False)
        except Exception:                                        # noqa: BLE001
            pass

    # ---------------------------------------------------------------- 内部
    def _读行(self, 连):
        缓 = b""
        while b"\n" not in 缓:
            块 = 连.recv(65536)
            if not 块:
                return None
            缓 += 块
        行, _ = 缓.split(b"\n", 1)
        return 行

    def _答一行(self, 连, 行):
        try:
            请求 = json.loads(行.decode("utf-8") or "{}")
        except Exception:                                        # noqa: BLE001
            self._发(连, {"status": "failed", "retcode": 1400, "message": "请求不是 JSON", "data": None})
            return
        动作 = str(请求.get("action") or "")
        参数 = 请求.get("params") or {}
        try:
            回 = self.协议端.处理动作(动作, 参数)
        except NotImplementedError as e:                          # noqa: BLE001
            回 = {"status": "failed", "retcode": 1404, "message": str(e), "data": None}
        except Exception as e:                                  # noqa: BLE001
            回 = {"status": "failed", "retcode": 1500,
                  "message": "%s: %s" % (type(e).__name__, e), "data": None}
        self._发(连, 回)

    def _发(self, 连, 对象):
        try:
            体 = (json.dumps(对象, ensure_ascii=False, default=str) + "\n").encode("utf-8")
            连.sendall(体)
        except Exception as e:                                  # noqa: BLE001
            日志控制.打("错误", "动作后端回包失败：%s" % e)


# 旧名兼容：协议端里写 `动作服务(...)` 也能用（换 import 即接线）。
动作服务 = 动作worker
