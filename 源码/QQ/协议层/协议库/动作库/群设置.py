#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""group_settings.py —— QQ 群设置族（Python 常变层）。

对照 Rust actions/group_settings.rs。0x89a_0(2202) 一个命令做多件事，靠 settings 字段号区分：
  #17 全员禁言 · #16 入群方式 · #23/#24 成员权限 · #35/#36 搜索开关 · #42/#43 新成员历史
另含 分类标签(0x967d/0x967e) · 管理员接验证(0x904_1) · 群待办(0xf90_1/2/3) · 管理员细分权限(0x9c1c_2)。
"""

import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


# ================================================================ 0x89a_0 settings 公共发包
def _发89a(原, 群号, settings, 保留=0):
    段 = [造.变长(1, 群号), 造.字节段(2, 数据=b"".join(settings))]
    if 保留:
        段.append(造.变长(12, 保留))
    包 = 造.构造Oidb(2202, 0, 造.拼(*段), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        根 = 造.解包(r.get("正文_hex", ""))
        tip = 根.取string(5) or ""
        return _好({"ok": True, "tip": tip})
    return _错(r.get("业务码", 1), "0x89a_0 被拒：%s" % r.get("文案"))


def _权限位(名):
    return {"upload_album": 0x1, "create_group": 0x8000, "temporary_session": 0x10000}.get(名)


def 设成员权限(原, params):
    """set_group_member_permission —— 0x89a_0 settings #23/#24，一次改一位。"""
    群号 = params.get("group_id") or 0
    位名 = params.get("permission") or ""
    if not 群号:
        return _错(1400, "缺 group_id")
    掩 = _权限位(位名)
    if 掩 is None:
        return _错(1400, "permission 要是 upload_album / create_group / temporary_session 之一")
    当前 = params.get("current_privilege_flag") or 0
    允许 = bool(params.get("allow") if params.get("allow") is not None else True)
    新 = (当前 & ~掩) if 允许 else (当前 | 掩)
    settings = [造.含零变长(23, 新), 造.含零变长(24, 掩)]
    # NRM 的 SetMemberPermission **不带 #12**（带了业务码 319）
    return _发89a(原, 群号, settings, 0)


def 设入群方式(原, params):
    """set_group_add_option —— 0x89a_0 settings #16（+ #30/#31 问答）。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    类型 = params.get("add_type") or 0
    if 类型 not in (0, 1, 2, 3, 4, 5, 55):
        return _错(1400, "add_type 只能是 0/1/2/3/4/5/55")
    wire = 5 if 类型 == 55 else 类型
    题 = params.get("group_question") or ""
    答 = params.get("group_answer") or ""
    settings = [造.含零变长(16, wire)]
    if 类型 in (4, 5, 55):
        settings.append(造.字节段(30, 文本=题))
        # type=4 留 answer；type=5/55 是"只发问题"，answer 清空
        settings.append(造.字节段(31, 文本=(答 if wire == 4 else "")))
    return _发89a(原, 群号, settings, 0)


_历史掩码 = 0x4


def 设新成员历史(原, params):
    """set_new_member_history_visibility —— 0x89a_0 settings #42/#43。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    当前 = params.get("current_group_flag_ext4") or 0
    允许 = bool(params.get("visible") if params.get("visible") is not None else True)
    新 = (当前 | _历史掩码) if 允许 else (当前 & ~_历史掩码)
    settings = [造.含零变长(42, 新), 造.含零变长(43, _历史掩码)]
    return _发89a(原, 群号, settings, 1)


def 设群搜索开关(原, params):
    """set_group_search —— 0x89a_0 settings #35/#36。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    settings = []
    if params.get("no_finger_open") is not None:
        settings.append(造.含零变长(35, params.get("no_finger_open") or 0))
    if params.get("no_code_finger_open") is not None:
        settings.append(造.含零变长(36, params.get("no_code_finger_open") or 0))
    if not settings:
        return _错(1400, "至少给一个：no_finger_open / no_code_finger_open（空 settings 是 no-op）")
    return _发89a(原, 群号, settings, 0)


# ================================================================ 群分类标签（0x967d / 0x967e）
def _发分类标签(原, 命令, params):
    名 = params.get("name") or ""
    类 = params.get("group_class") or 1
    if not 名:
        return _错(1400, "缺 name")
    体 = 造.拼(造.变长(1, 类), 造.字节段(2, 文本=名))
    包 = 造.构造Oidb(命令, 0, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"ok": True})
    return _错(r.get("业务码", 1), "群分类标签被拒：%s" % r.get("文案"))


def 加群分类标签(原, params):
    """add_group_tag —— 0x967d。"""
    return _发分类标签(原, 0x967d, params)


def 删群分类标签(原, params):
    """delete_group_tag —— 0x967e。"""
    return _发分类标签(原, 0x967e, params)


# ================================================================ 管理员接验证（0x904_1）
def 设管理员接验证(原, params):
    """set_group_admin_receive_verify —— 0x904_1。"""
    群号 = params.get("group_id") or 0
    用户号 = params.get("user_id") or 0
    if not 群号 or not 用户号:
        return _错(1400, "缺 group_id / user_id")
    启用 = bool(params.get("enable") if params.get("enable") is not None else True)
    操作 = 造.拼(造.变长(1, 用户号), 造.变长(2, 1), 造.变长(3, 1 if 启用 else 0))
    体 = 造.拼(造.变长(1, 群号), 造.字节段(2, 数据=操作))
    包 = 造.构造Oidb(0x904, 1, 体, 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        # 回包 #2[]{ 1 uin } = 成功名单
        根 = 造.解包(r.get("正文_hex", ""))
        成功 = []
        for f in 根.全部字段():
            if f.get("字段号") == 2:
                结果 = 造.解包(f.get("值") or "")
                u = 结果.取varint(1) if 结果 else None
                if u:
                    成功.append(u)
        return _好({"successful_uins": 成功})
    return _错(r.get("业务码", 1), "群管理员接验证被拒：%s" % r.get("文案"))


# ================================================================ 群待办 CRUD（0xf90_1/2/3）
def _群待办(原, params, 子命令):
    群号 = params.get("group_id") or 0
    序号 = params.get("message_seq") or params.get("sequence") or 0
    if not 群号 or not 序号:
        return _错(1400, "缺 group_id / message_seq")
    体 = 造.拼(造.变长(1, 群号), 造.变长(2, 序号))
    包 = 造.构造Oidb(0xf90, 子命令, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"group_id": 群号, "message_seq": 序号})
    return _错(r.get("业务码", 1), "群待办被拒：%s" % r.get("文案"))


def 设群待办(原, params):
    """set_group_todo —— 0xf90_1。"""
    return _群待办(原, params, 1)


def 完成群待办(原, params):
    """complete_group_todo —— 0xf90_2。"""
    return _群待办(原, params, 2)


def 取消群待办(原, params):
    """cancel_group_todo —— 0xf90_3。"""
    return _群待办(原, params, 3)


# ================================================================ 管理员细分权限（0x9c1c_2）
# 真机实测（78物业）：get 通、set 业务码 319（服务端侧规则不匹配，不是构造错）。
# value：**1=启用 / 2=禁用**（不是 0/1）。
_踢人每日上限 = [0, 5, 10, 20, 50, 100, 200]


def 设管理员细分权限(原, params):
    """set_group_admin_permissions —— 0x9c1c_2。"""
    群号 = params.get("group_id") or 0
    uin = params.get("user_id") or 0
    if not 群号 or not uin:
        return _错(1400, "缺 group_id / user_id")
    撤 = params.get("recall_member_message")
    踢 = params.get("kick_member")
    每日 = params.get("kick_member_per_day")
    开关 = lambda 开: 1 if 开 else 2  # noqa: E731
    项们 = []
    if 踢 is not None:
        项 = 造.拼(造.变长(1, 1), 造.变长(2, 开关(踢)))
        if 踢:
            if 每日 not in _踢人每日上限:
                return _错(1400, "kick_member=true 时 kick_member_per_day 必须是 0/5/10/20/50/100/200 之一")
            项 = 造.拼(项, 造.字节段(3, 数据=造.变长(1, 每日)))
        项们.append(项)
    if 撤 is not None:
        项们.append(造.拼(造.变长(1, 2), 造.变长(2, 开关(撤))))
    if not 项们:
        return _错(1400, "至少给一个：kick_member / recall_member_message")
    段 = [造.变长(1, 群号), 造.变长(2, uin)]
    for 项 in 项们:
        段.append(造.字节段(3, 数据=项))
    包 = 造.构造Oidb(39964, 2, 造.拼(*段), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"ok": True})
    return _错(r.get("业务码", 1),
               "管理员细分权限被拒（业务码=%s，真机 319 是服务端规则不匹配）：%s" % (r.get("业务码"), r.get("文案")))


# ================================================================ 注册（OneBot 标准名）
动作表 = {
    "set_group_member_permission": 设成员权限,
    "oidb_set_member_permission": 设成员权限,
    "set_group_add_option": 设入群方式,
    "oidb_set_add_option": 设入群方式,
    "set_new_member_history_visibility": 设新成员历史,
    "oidb_set_new_member_history_visibility": 设新成员历史,
    "set_group_search": 设群搜索开关,
    "oidb_set_group_search": 设群搜索开关,
    "add_group_tag": 加群分类标签,
    "oidb_add_group_tag": 加群分类标签,
    "delete_group_tag": 删群分类标签,
    "oidb_delete_group_tag": 删群分类标签,
    "set_group_admin_receive_verify": 设管理员接验证,
    "oidb_set_group_admin_receive_verify": 设管理员接验证,
    "set_group_todo": 设群待办,
    "oidb_set_group_todo": 设群待办,
    "complete_group_todo": 完成群待办,
    "oidb_complete_group_todo": 完成群待办,
    "cancel_group_todo": 取消群待办,
    "oidb_cancel_group_todo": 取消群待办,
    "set_group_admin_permissions": 设管理员细分权限,
    "oidb_set_admin_permissions": 设管理员细分权限,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
