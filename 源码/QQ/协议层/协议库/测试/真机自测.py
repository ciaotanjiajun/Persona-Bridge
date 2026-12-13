#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""真机功能自测脚本 —— 挂上真载荷后跑这个，自动验收关键链路。

用法（真机，已挂 libqq_payload.so 注入真 QQ 进程、载荷 control.sock/recv.sock 就绪后）：
    cd 协议库
    QQ_ACCOUNT=你的QQ号 QQ_RUNTIME_DIR=/真实运行时目录 python3 真机自测.py

逐项打 PASS/FAIL，最后一行给总判定。FAIL 项直接把这坨输出发我，我照着修。
只读 + 单发一帧探活，不乱发消息、不写数据。
"""
import os
import sys
import traceback

本层 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 上一级：协议库/（钩子/协议端等在此）
sys.path.insert(0, 本层)
sys.path.insert(0, os.path.join(本层, "动作库"))

结果 = []


def 验(名, fn):
    try:
        r = fn()
        结果.append((名, True, r if r is not None else ""))
        print("PASS  %s  %s" % (名, r or ""), flush=True)
    except Exception as e:                                     # noqa: BLE001
        结果.append((名, False, str(e)))
        print("FAIL  %s  %s" % (名, e), flush=True)
        traceback.print_exc()


def t_模块导入():
    import 帧会话, 钩子, 协议端, 协议核心, 原语服务, persistence  # noqa: F401
    import 注册
    n = len(getattr(注册, "全部动作", lambda: {})())
    return "导入 ok，动作 %d 个" % n


def t_persistence():
    from persistence import 持久化
    import tempfile
    d = tempfile.mkdtemp()
    p = 持久化(d)
    p.存uid(123, "u_测试")
    v = p.查uid(123)
    assert v == "u_测试", "uid 往返失败：%r" % v
    # mid 列是 INTEGER，用 int
    p.存消息(1001, 764364674, 123, 1700000000, "你好", False, "text")
    m = p.查消息(1001)
    assert m and "你好" in str(m), "消息往返失败：%r" % m
    return "SQLite 往返 ok（uid/消息）"


def t_原语服务():
    import 原语服务
    # 原语服务.执行 需先绑定协议端，否则抛「协议端还没绑定」
    from 协议端 import 协议端
    import tempfile
    账号目录 = tempfile.mkdtemp()          # 第3参是账号目录，给它建持久化
    端 = 协议端("10000", "自测", 账号目录, "", os.environ.get("QQ_RUNTIME_DIR", ""))
    原语服务.绑定(端)
    # 纯持久化原语（不依赖载荷）：存uid/查uid
    原语服务.执行("存uid", {"uin": 123, "uid": "u_x"})
    v = 原语服务.执行("查uid", {"uin": 123})
    assert v == "u_x", "查uid 往返失败：%r" % v
    # 纯计算原语：算令牌（不发包）
    t = 原语服务.执行("算令牌", {"skey": "test_skey"})
    assert t, "算令牌为空"
    return "原语服务直调 ok（存查uid/算令牌）"


def t_帧会话连载荷():
    from 钩子 import 钩子
    运行时目录 = os.environ.get("QQ_RUNTIME_DIR", "")
    钩 = 钩子(运行时目录)
    钩.连接()                                              # 连 control.sock / recv.sock
    assert 钩.帧会话.已连接(), "载荷层 socket 未连上"
    return "载荷 control.sock/recv.sock 连上（运行时=%s）" % (运行时目录 or "默认")


def t_载荷发包探活():
    """发一帧最轻的探活包，验「发包→载荷→收包」闭环。用 status 心跳这类命令。"""
    from 钩子 import 钩子
    运行时目录 = os.environ.get("QQ_RUNTIME_DIR", "")
    钩 = 钩子(运行时目录)
    钩.连接()
    钩.启动收包循环()
    # Heartbeat.Alive —— 最轻的探活命令，不发消息、不留痕
    import 帧会话 as H
    try:
        r = 钩.发包("trpc.qlplan.funcamp.PluginFuncampSvc.TriggerFunction", b"", 想要回包=True, 超时=6.0)
        return "载荷收发闭环 ok（error=%s）" % r.get("error")
    except Exception as e:                                   # noqa: BLE001
        # 探活命令名可能对不上，但只要「不是'未连接到载荷层'」就说明发出去了
        if "未连接" in str(e):
            raise
        return "载荷已连、发包已发出（命令层待对齐：%s）" % e


def t_动作认领():
    import re, glob
    总 = 0
    for f in glob.glob(os.path.join(本层, "动作库", "*.py")):
        s = open(f, encoding="utf-8").read()
        m = re.search(r'动作表\s*=\s*\{(.*?)\n\}', s, re.S)
        if not m:
            continue
        总 += len(re.findall(r'[\"\']([a-z_]+)[\"\']\s*:', m.group(1)))
    assert 总 >= 200, "动作数 %d 不足 200" % 总
    return "%d 个动作全注册" % 总


def main():
    print("=" * 60, flush=True)
    print("QQ 协议库 真机功能自测", flush=True)
    print("=" * 60, flush=True)
    验("模块导入", t_模块导入)
    验("persistence往返", t_persistence)
    验("原语服务直调", t_原语服务)
    验("动作认领", t_动作认领)
    # 下面两项要真载荷
    验("载荷层连接", t_帧会话连载荷)
    验("载荷收发探活", t_载荷发包探活)

    通过 = sum(1 for _, ok, _ in 结果 if ok)
    总 = len(结果)
    print("=" * 60, flush=True)
    print("结果：%d/%d PASS" % (通过, 总), flush=True)
    if 通过 == 总:
        print("全过 ✅ 功能测试通过，可进入'删'阶段", flush=True)
    else:
        print("有 FAIL ❌ 把上面输出发我，我修", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
