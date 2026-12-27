#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号启动.py —— persona-bridge-qq@<uin> 模板单元的入口。

模板单元只传一个 %i（uin）。QQ 协议端要的六个 env（QQ_ACCOUNT / QQ_NICKNAME /
BOT_URL / QQ_RUNTIME_DIR / QQ_ACTION_PORT / QQ_ACTION_TOKEN）本来就都躺在
连接/数据/账号/QQ/<uin>/账号信息.yaml 里 —— 这里读出来灌进 environ，再交给
协议启动.main()。跟主单元手写 Environment= 是同一套值、同一份真源，不会再
出现「@ 实例没有 env / 指到不存在的协议端.py」的旧毛病。
"""
import os
import sys


def _连接根():
    # .../连接/源码/QQ/协议层/协议库/账号启动.py → 上五层 = 连接/
    p = os.path.abspath(__file__)
    for _ in range(5):
        p = os.path.dirname(p)
    return p


def _读账号信息(uin):
    import yaml
    路 = os.path.join(_连接根(), "数据", "账号", "QQ", str(uin), "账号信息.yaml")
    with open(路, encoding="utf-8") as f:
        值 = yaml.safe_load(f) or {}
    return 值 if isinstance(值, dict) else {}


def main():
    uin = str(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("QQ_ACCOUNT", "")).strip()
    if not uin:
        print("用法：账号启动.py <uin>（模板单元 %i 会传进来）", file=sys.stderr)
        sys.exit(2)
    值 = _读账号信息(uin)
    os.environ.setdefault("QQ_ACCOUNT", uin)
    os.environ.setdefault("QQ_NICKNAME", str(值.get("昵称") or ""))
    os.environ.setdefault("BOT_URL", str(值.get("投递") or "http://127.0.0.1:8080/onebot"))
    os.environ.setdefault("QQ_RUNTIME_DIR", str(值.get("运行时") or ""))
    os.environ.setdefault("QQ_ACTION_PORT", str(值.get("端口") or "3000"))
    os.environ.setdefault("QQ_ACTION_TOKEN", str(值.get("token") or ""))
    os.environ.setdefault("QQ_WS_REVERSE_URL", str(值.get("反向WS") or ""))
    os.environ.setdefault("QQ_WS_REVERSE_TOKEN", str(值.get("反向WS令牌") or ""))
    import protocol_start as 协议启动
    协议启动.main()


if __name__ == "__main__":
    main()
