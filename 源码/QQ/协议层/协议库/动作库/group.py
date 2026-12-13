#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""group.py —— QQ 群管理动作（Python 常变层）。

分层：造包（构造禁言/踢人/构造Oidb…）→ Rust 原语（协议编码，不变）；
     编排 + 字段解析（目标uid 查表、组结果）→ Python（本文件，常变）。
"""

from 解树 import 树
import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def 目标uid(原, 群号, uin):
    """user_id → uid：先查持久化映射，没有就拉群成员列表找，找到存起来。

    字段解析（解群成员列表）在 Python，符合「解析留 Python」。
    """
    uid = 原.调("查uid", {"uin": uin})
    if uid:
        return uid
    包 = 造.构造群成员列表(群号, b"")
    try:
        r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    except RuntimeError:
        return None
    if r.get("业务码", 0) != 0:
        return None
    自号 = int(原.调("取自己账号") or 0)
    成员们 = 解群成员列表(原, r.get("正文_hex", ""), 自号)
    for m in 成员们:
        if m.get("user_id") == uin:
            u = m.get("uid")
            if u:
                原.调("存uid", {"uin": uin, "uid": u})
                return u
    return None


def 解群成员列表(原, 正文_hex, 自号):
    """群成员列表回包 → [{user_id, uid, ...}]。字段解析在 Python。"""
    根 = 造.解包(正文_hex)
    出 = []
    # 群成员条目在 repeated #3（跟 Rust msgparse 对齐；具体字段号按实测微调）
    for f in 根.重复(3):
        if not isinstance(f, 树):
            continue
        项 = {"user_id": f.取varint(1) or 0, "uid": f.取string(2) or ""}
        if 项["user_id"]:
            出.append(项)
    return 出


def 禁言(原, params):
    """set_group_ban：禁言/解禁（duration=0 解禁）。"""
    群号 = params.get("group_id") or 0
    用户 = params.get("user_id") or 0
    if not 群号 or not 用户:
        return _错(1400, "缺 group_id / user_id")
    uid = 目标uid(原, 群号, 用户)
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 用户)
    时长 = int(params.get("duration") or 0)
    体 = 造.构造禁言(群号, uid, 时长)
    包 = 造.构造Oidb(4691, 1, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 全员禁言(原, params):
    """set_group_whole_ban：全员禁言开关（enable 不给默认关）。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    开 = bool(params.get("enable") or False)
    体 = 造.构造全员禁言(群号, 开)
    包 = 造.构造Oidb(2202, 0, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 踢人(原, params):
    """set_group_kick：踢人。"""
    群号 = params.get("group_id") or 0
    用户 = params.get("user_id") or 0
    if not 群号 or not 用户:
        return _错(1400, "缺 group_id / user_id")
    uid = 目标uid(原, 群号, 用户)
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 用户)
    拒加 = bool(params.get("reject_add_request") or False)
    体 = 造.构造踢人(群号, uid, 拒加)
    包 = 造.构造Oidb(2208, 1, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 设管理员(原, params):
    """set_group_admin：设/取消管理员。"""
    群号 = params.get("group_id") or 0
    用户 = params.get("user_id") or 0
    if not 群号 or not 用户:
        return _错(1400, "缺 group_id / user_id")
    uid = 目标uid(原, 群号, 用户)
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 用户)
    开 = bool(params.get("enable") if params.get("enable") is not None else True)
    体 = 造.构造设管理员(群号, uid, 开)
    包 = 造.构造Oidb(4246, 1, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 改群名(原, params):
    """set_group_name：改群名。

    群名走 0x89a_0(2202_0) settings #3（真机试探定位：#3 改名生效）。
    以前错走 0x89a_15，被拒 retcode 1006。settings 造包照 group_settings._发89a 同款。
    """
    群号 = params.get("group_id") or 0
    名 = params.get("group_name", params.get("name")) or ""
    if not 群号 or not 名:
        return _错(1400, "缺 group_id / group_name")
    settings = 造.字节段(3, 文本=名)          # settings #3 = 群名
    段 = [造.变长(1, 群号), 造.字节段(2, 数据=settings)]
    包 = 造.构造Oidb(2202, 0, 造.拼(*段), 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 退群(原, params):
    """set_group_leave：退群。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    体 = 造.构造退群(群号)
    包 = 造.构造Oidb(4247, 1, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 设群备注(原, params):
    """set_group_remark：设群备注（只有自己看得到）。

    按 NRM 参考：SetGroupRemark **0xf16_1**(3862_1)，请求 { 1 inner{ 1 groupId, 3 remark }, 12 field12=0 }。
    以前错走 0x89a_27(2202_27) 被拒。
    """
    群号 = params.get("group_id") or 0
    备注 = params.get("remark") or ""
    if not 群号:
        return _错(1400, "缺 group_id")
    inner = 造.变长(1, 群号) + 造.字节段(3, 文本=备注)     # inner{1:groupId, 3:remark}
    体 = 造.字节段(1, 数据=inner) + 造.变长(12, 0)          # {1:inner, 12:0}
    包 = 造.构造Oidb(0xf16, 1, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


# ---------------------------------------------------------------- 注册
def 改群名片(原, params):
    """set_group_card —— 0x8fc_3（2300_3）。注意卡在 #8 不是 #2。"""
    群号 = params.get("group_id") or 0
    用户 = params.get("user_id") or 0
    if not 群号 or not 用户:
        return _错(1400, "缺 group_id / user_id")
    uid = 目标uid(原, 群号, 用户)
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 用户)
    卡 = params.get("card") or ""
    内 = 造.拼(造.字节段(1, 文本=uid), 造.字节段(8, 文本=卡))
    体 = 造.拼(造.变长(1, 群号), 造.字节段(3, 数据=内))
    包 = 造.构造Oidb(2300, 3, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 设头衔(原, params):
    """set_group_special_title —— 0x8fc_2（2300_2）。"""
    群号 = params.get("group_id") or 0
    用户 = params.get("user_id") or 0
    if not 群号 or not 用户:
        return _错(1400, "缺 group_id / user_id")
    uid = 目标uid(原, 群号, 用户)
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 用户)
    头衔 = params.get("special_title") or ""
    永久 = bool(params.get("permanent") if params.get("permanent") is not None else True)
    过期 = -1 if 永久 else (params.get("expire") or 0)
    内 = 造.拼(造.字节段(1, 文本=uid), 造.字节段(5, 文本=头衔),
               造.变长(6, 过期 & ((1 << 64) - 1)), 造.字节段(7, 文本=头衔))
    体 = 造.拼(造.变长(1, 群号), 造.字节段(3, 数据=内))
    包 = 造.构造Oidb(2300, 2, 体, 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


动作表 = {
    "set_group_ban": 禁言,
    "set_group_whole_ban": 全员禁言,
    "set_group_kick": 踢人,
    "set_group_admin": 设管理员,
    "set_group_name": 改群名,
    "set_group_leave": 退群,
    "set_group_remark": 设群备注,
    "set_group_card": 改群名片,
    "set_group_special_title": 设头衔,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
