#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""main.py —— QQ 协议端 Python 启动入口（A1 彻底派）。

对照 Rust main.rs。启动流程：
  1. 读环境变量（账号/昵称/投递地址/运行时目录）
  2. 建持久化 + 协议端 + 钩子 + 原语服务绑定
  3. 等载荷挂上（不因此退出，防 systemd 永久 failed）
  4. 启动保活（心跳/看护/登录态轮询，在 协议端.跑 里）
  5. 跑协议端事件循环

A1：整条链全 Python（协议端/钩子/帧会话/原语服务/persistence/动作库），不依赖 Rust。
载荷层（libqq_payload.so）仍是 Rust 编译物，钩子 经 QHP1 帧连它。
"""

import os
import sys
import time

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)
sys.path.insert(0, os.path.join(本层, "actions"))


def 等载荷(端, 间隔=2, 次数=15):
    """等载荷挂上（不因此退出）。"""
    for i in range(次数):
        try:
            端.钩.连接()
            print("[主] 载荷已连接", flush=True)
            return True
        except Exception:                                         # noqa: BLE001
            print("[主] 等载荷连接… (%d/%d)" % (i + 1, 次数), flush=True)
            time.sleep(间隔)
    print("[主] 载荷暂时没挂上，继续跑（心跳/动作仍可用）", flush=True)
    return False


def 看护重连(端, 间隔=2):
    """后台补连：启动时载荷还没注入、或 QQ 重启换了新 pid 管道 → 每隔几秒重试，连上即恢复。"""
    while True:
        time.sleep(间隔)
        try:
            if not 端.钩.帧会话.已连接():
                端.钩.连接()
                print("[主] 载荷已补连", flush=True)
        except Exception:                                         # noqa: BLE001
            pass


def main():
    import primitive_service as 原语服务
    from protocol_side import 协议端
    from hook import 钩子

    账号 = os.environ.get("QQ_ACCOUNT", "")
    昵称 = os.environ.get("QQ_NICKNAME", "伊蕾娜")
    投递地址 = os.environ.get("BOT_URL", "http://127.0.0.1:8080/onebot")
    项目根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(本层)))))
    运行时目录 = os.environ.get("QQ_RUNTIME_DIR") or os.path.join(
        项目根, "数据", "账号", "QQ", str(账号), "运行时")
    动作端口 = int(os.environ.get("QQ_ACTION_PORT", "3000"))

    print("[主] QQ 协议端启动（Python，A1）", flush=True)
    print("[主] 账号: %s  昵称: %s" % (账号, 昵称), flush=True)

    # 1. 持久化 + 协议端 + 钩子
    账号目录 = 运行时目录 or ""
    端 = 协议端(账号, 昵称, 账号目录, 投递地址, 运行时目录)
    钩 = 钩子(运行时目录)
    端.设钩子(钩)

    # 2. 原语服务绑定（A1：Python 原语服务，动作层直调）
    原语服务.绑定(端)

    # 2.5 反向 WS（连 AstrBot 等 OneBot 框架）：QQ_WS_REVERSE_URL 有值才启
    ws反向地址 = os.environ.get("QQ_WS_REVERSE_URL", "").strip()
    if ws反向地址:
        try:
            _源 = os.path.abspath(os.path.join(本层, "..", "..", ".."))
            for _p in (os.path.join(_源, "OneBot"), _源):
                if _p not in sys.path:
                    sys.path.insert(0, _p)
            import 网络
            _ws = 网络.WS客户端(端, ws反向地址,
                               token=os.environ.get("QQ_WS_REVERSE_TOKEN", ""),
                               角色="Universal")
            _ws.启动()
            端._ws客户端集 = [_ws]
            print("[主] 反向 WS 已启动 → %s" % ws反向地址, flush=True)
        except Exception as e:                                    # noqa: BLE001
            print("[主] 反向 WS 起不来：%s" % e, flush=True)

    # 3. 起 HTTP 动作服务（动作入口.py 的 worker，供机器人调）—— 后台线程
    import threading

    def 起动作服务():
        try:
            import register as 动作库
            from action_entry import 启动
            os.environ.setdefault("QQ_ACTION_WORKER", "127.0.0.1:%d" % 动作端口)
            启动("127.0.0.1:%d" % 动作端口)
        except Exception as e:                                    # noqa: BLE001
            print("[主] 动作服务起不来：%s" % e, flush=True)

    threading.Thread(target=起动作服务, daemon=True).start()
    print("[主] 动作服务已挂 :%d" % 动作端口, flush=True)

    # 4. 等载荷 + 跑
    等载荷(端)
    端.跑()
    threading.Thread(target=看护重连, args=(端,), daemon=True, name="载荷补连").start()
    print("[主] 保活已启动（心跳/看护/登录态轮询）", flush=True)
    print("[主] 主循环挂起（心跳/收发在后台线程跑）", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("[主] 收到退出信号，协议端退出", flush=True)


if __name__ == "__main__":
    main()
