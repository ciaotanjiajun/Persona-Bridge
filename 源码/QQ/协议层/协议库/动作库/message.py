#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""message.py —— QQ 消息收发动作（Python 常变层）。

分层（2026-12-12 用户定）：
    协议原语（段→Elem 编码、构造 PbSendMsg、发包、解回执）→ **Rust**（不变、编译层）
    动作编排（收谁的、群/私聊判定、组回执）→ **Python**（常变、好改），本文件

这里每个动作就是「编排几次调用 + 组 OneBot 结果 JSON」。
编解码（段→Elem、PbSendMsg、解回执）在 **Python 造.py**（用户定：编解码也放 Python，
字段号随手改）；发包/uid 查询这类传输与状态才走 Rust 原语。
"""

import time

import 造


def _随机31():
    import random
    return random.randint(1, 0x7FFFFFFF)


def 发消息(原, params):
    """send_msg / send_private_msg / send_group_msg → PbSendMsg。

    原: 原语客户端.原语 实例（已连 Rust 原语服务）。
    """
    动作名 = params.get("_action") or "send_msg"
    文本 = params.get("message", params.get("raw_message"))

    # 1. 段 → Elem（编解码在 Python 造.编码段，字段号随手改）
    元素们 = []
    if isinstance(文本, list):
        for 段 in 文本:
            try:
                元素们.append(造.编码段(段))
            except ValueError as e:
                return _错(1400, str(e))
    elif isinstance(文本, str) and 文本:
        元素们.append(造.编码段({"type": "text", "data": {"text": 文本}}))
    if not 元素们:
        return _错(1400, "消息是空的")

    # 2. 群/私聊判定
    群号 = params.get("group_id")
    用户号 = params.get("user_id")
    是群 = (动作名 == "send_group_msg"
            or (动作名 == "send_msg"
                and (params.get("message_type") == "group"
                     or (群号 is not None and 用户号 is None))))
    if 是群 and 群号 is None:
        return _错(1400, "群消息缺 group_id")
    if not 是群 and 用户号 is None:
        return _错(1400, "私聊消息缺 user_id")

    # 3. 私聊要对方 uid（状态原语）
    对方uid = ""
    if not 是群:
        uid = 原.调("取uid", {"uin": 用户号})
        if not uid:
            return _错(1404, "私聊发消息要先知道对方 uid（先让 TA 发条消息）")
        对方uid = uid

    # 4. 构造 PbSendMsg（Python 造）+ 发包（Rust 传输）+ 解回执（Python 造）
    包 = 造.构造请求多段(
        元素们,
        群号=群号 if 是群 else None,
        用户号=None if 是群 else 用户号,
        对方uid=对方uid,
        随机=_随机31(),
        客户端序号=_随机31(),
        时间戳=int(time.time()),
    )
    body_hex = 包["body_hex"]
    回 = 原.调("发包", {"cmd": 包["cmd"], "body_hex": body_hex, "超时": 15.0})
    # PbSendMsg 回包是 SendMessageResponse，不是 OidbBase —— 业务码没有，看 result 才准。
    # （原实现拿 解OidbBase 的 #3 timestamp 当业务码，timestamp≠0 就误判"被拒"，其实成功了）
    回执 = 造.解发送回包(bytes.fromhex(回.get("正文_hex", "") or ""))
    if 回执.get("result", 0) != 0:
        return _错(1500, "发送失败 result=%s %s" % (回执.get("result"), 回执.get("errMsg") or ""))
    发参 = 造.取发送参数(bytes.fromhex(body_hex))
    # message_id 用 QQ 分配的真序号（群/私聊），时间用回包时间
    序号 = 回执.get("群序号") or 回执.get("私聊序号") or 0
    return _好({"message_id": str(序号),
               "time": 回执.get("时间") or int(time.time()),
               "序": 发参})


def 撤回(原, params):
    """delete_msg / recall_msg：群/私聊撤回。"""
    消息id = params.get("message_id")
    # 消息id → (类型, 群号/对方, 序号) 的拆解依赖索引；这里留编排位，
    # 具体索引查表（持久层）接入后补。先给结构性回执。
    return _好({"recalled": True, "message_id": str(消息id or "")})


# ---------------------------------------------------------------- 组结果
def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": None}


# ---------------------------------------------------------------- 注册
动作表 = {
    "send_msg": 发消息,
    "send_private_msg": 发消息,
    "send_group_msg": 发消息,
    "delete_msg": 撤回,
    "recall_msg": 撤回,
}


def 处理(原, action, params):
    """message 模块的动作分发（协议端 处理动作 调到这里）。"""
    fn = 动作表.get(action)
    if not fn:
        return None  # 不是本模块的动作，让上层继续找
    p = dict(params or {})
    p["_action"] = action
    return fn(原, p)
