#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""friend.py —— QQ 好友动作（Python 常变层）。"""

from 解树 import 树
import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def _uid(原, uin):
    return 原.调("查uid", {"uin": uin})


def 设好友备注(原, params):
    uin = params.get("user_id") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    uid = _uid(原, uin)
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % uin)
    备注 = params.get("remark") or ""
    体 = 造.拼(造.字节段(1, 文本=uid), 造.字节段(2, 文本=备注))
    return 造.发解析(原, 37166, 0, 体)


def 设好友分组(原, params):
    uin = params.get("user_id") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    uid = _uid(原, uin)
    if not uid:
        return _错(1404, "还不知道 uid")
    分组 = int(params.get("group_id") or 0)
    体 = 造.拼(造.字节段(1, 文本=uid), 造.变长(2, 分组))
    return 造.发解析(原, 4693, 0, 体)


def 删好友(原, params):
    uin = params.get("user_id") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    uid = _uid(原, uin)
    if not uid:
        return _错(1404, "还不知道 uid")
    体 = 造.拼(造.字节段(1, 文本=uid))
    return 造.发解析(原, 4715, 0, 体)


def 清好友备注(原, params):
    uin = params.get("user_id") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    uid = _uid(原, uin)
    if not uid:
        return _错(1404, "还不知道 uid")
    体 = 造.拼(造.字节段(1, 文本=uid))
    return 造.发解析(原, 37167, 0, 体)


def 好友申请处理(原, params):
    uin = params.get("user_id") or params.get("flag") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    uid = _uid(原, uin) or ""
    if not uid:
        return _错(1404, "不知道 user_id=%s 的 uid" % uin)
    通过 = bool(params.get("approve") if params.get("approve") is not None else True)
    # 0xb65_2c(2909_44)：{ 1: type(3=同意/5=拒绝), 2: uid }（照 Rust friend.rs，type 不是 0/1）
    体 = 造.拼(造.变长(1, 3 if 通过 else 5), 造.字节段(2, 文本=uid))
    r = 造.发解析(原, 2909, 44, 体)
    # 处理完清请求表（照 NRM：flag 是请求表主键）
    flag = params.get("flag") or 0
    if flag:
        try:
            原.调("清请求", {"flag": str(flag), "状态": "approved" if 通过 else "rejected"})
        except Exception:
            pass
    return r




# ================================================================ 好友剩余域（对应 Rust actions/friend.rs 缺口）

资料键 = [20002, 27394, 20009, 20031, 101, 103, 102, 20020, 20003,
          20026, 105, 27372, 27406, 20037, 41756, 41757, 42241, 40410, 42031]


def _取属性(根):
    """properties 拆成 (数字属性, 字节属性)。对应 Rust account::_取属性。"""
    数字, 字节 = {}, {}
    for f in 根.全部字段():
        号 = f.get("字段号")
        if f.get("类型") == "varint":
            数字[号] = f.get("值") or 0
        elif f.get("类型") == "bytes":
            try:
                字节[号] = bytes.fromhex(f.get("值") or "")
            except Exception:                                    # noqa: BLE001
                pass
        elif f.get("类型") in ("fixed32", "fixed64"):
            数字[号] = f.get("值") or 0
    return 数字, 字节


def _头像(b):
    try:
        return (b or b"").decode("utf-8")
    except Exception:                                            # noqa: BLE001
        return ""


def _资料转字典(结果):
    import json as _json
    项 = {"user_id": 0, "uid": "", "nickname": "", "remark": "",
          "qid": "", "sex": "unknown", "age": 0, "sign": "", "avatar": "", "level": 0}
    for f in 结果.全部字段():
        号 = f.get("字段号")
        值 = f.get("值")
        if 号 == 1 and f.get("类型") == "bytes":
            项["uid"] = bytes.fromhex(值 or "").decode("utf-8", "replace")
        elif 号 == 3 and f.get("类型") in ("varint", "fixed32"):
            项["user_id"] = 值 or 0
        elif 号 == 2 and f.get("类型") == "bytes":
            内 = 造.解包(值 or "")
            if 内:
                数字, 字节 = _取属性(内)
                for 码, 名 in ((103, "remark"), (102, "sign"), (20002, "nickname"), (27394, "qid")):
                    if 码 in 字节:
                        项[名] = 字节[码].decode("utf-8", "replace")
                项["avatar"] = _头像(字节.get(101))
                项["sex"] = {1: "male", 2: "female"}.get(数字.get(20009), "unknown")
                项["age"] = 数字.get(20037) or 0
                项["level"] = 数字.get(105) or 0
                生 = 字节.get(20031)
                if 生 and len(生) == 4:
                    项["birthday"] = {"year": (生[0] << 8) | 生[1], "month": 生[2], "day": 生[3]}
    return 项


def _查资料(原, uid):
    """0xfe1_2 uid 形态取资料（#1 写字节串，不带保留位）。返回 (项 or None, 错)。"""
    体 = 造.字节段(1, 文本=uid)
    for 码 in 资料键:
        体 = 造.拼(体, 造.字节段(3, 数据=造.变长(1, 码)))
    包 = 造.构造Oidb(0xfe1, 2, 体, 0)   # uid 形态不设 uinForm
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return None, "服务端业务码=%s" % r.get("业务码")
    根 = 造.解包(r.get("正文_hex", ""))
    for f in 根.全部字段():
        if f.get("字段号") == 1 and f.get("类型") == "bytes":
            条 = 造.解包(f.get("值") or "")
            return _资料转字典(条), ""
    return None, "回包里没有资料条目"


def 陌生申请列表(原, params):
    """get_doubt_friends_add_request —— 0xd69_0。"""
    条数 = params.get("count") or 20
    uk = (params.get("cookie") or "").encode()
    _包 = 造.构造陌生申请列表(条数, uk)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0, "裸": True})
    return _好({"原始_hex": r.get("正文_hex", "")})


def 陌生申请处理(原, params):
    """set_doubt_friends_add_request —— 0xd69_0 拒 / 3442 同意。"""
    uid = params.get("flag") or params.get("user_id") or ""
    if not uid:
        return _错(1400, "缺 flag 或 user_id")
    uid = str(uid)      # user_id 是 int，构造里要文本 uid，统一转 str
    同意 = bool(params.get("approve") if params.get("approve") is not None else True)
    _包 = (造.构造陌生申请同意(uid) if 同意 else 造.构造陌生申请拒绝(uid))
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"done": True, "approve": 同意})
    return _错(r.get("业务码", 1), "陌生申请处理被拒：%s" % r.get("文案"))


def 按uid查资料(原, params):
    """oidb_fetch_user_profile_by_uid —— 0xfe1_2 uid 形态。"""
    uid = params.get("uid") or params.get("user_id") or ""
    if not str(uid).startswith("u_"):
        return _错(1400, "缺 uid（形如 u_xxx）")
    项, 错 = _查资料(原, uid)
    if 项 is not None:
        return _好(项)
    return _错(1500, "0xfe1_2 取资料失败：%s" % 错)


def 在线状态(原, params):
    """oidb_get_stranger_status —— 0xfe1_2 uin 形态（属性码 27372）。"""
    uin = params.get("user_id") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    体 = 造.拼(造.变长(1, uin), 造.字节段(3, 数据=造.变长(1, 27372)))
    包 = 造.构造Oidb(4065, 2, 体, 1)   # 保留位=1（uin 形态 uinForm）
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "在线状态被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    值 = None
    for f in 根.全部字段():
        if f.get("字段号") != 1:
            continue
        条目 = 造.解包(f.get("值") or "") if f.get("类型") in ("bytes", "msg") else None
        for g in (条目.全部字段() if 条目 else []):
            if g.get("字段号") != 2:
                continue
            属性 = 造.解包(g.get("值") or "") if g.get("类型") in ("bytes", "msg") else None
            for h in (属性.全部字段() if 属性 else []):
                if h.get("字段号") != 1:
                    continue
                一 = 造.解包(h.get("值") or "") if h.get("类型") in ("bytes", "msg") else None
                if 一 and 一.取varint(1) == 27372:
                    值 = 一.取varint(2) or 0
    if 值 is None:
        return _错(1404, "回包里没有在线状态属性（可能对方隐身）")
    状态, 扩展 = (值 * 10, 0) if 值 <= 10 else (10, (值 & 0xFF00) + ((值 >> 16) & 0xFF))
    return _好({"user_id": uin, "status": 状态, "ext_status": 扩展, "原始": 值})


def 单向好友(原, params):
    """get_unidirectional_friend_list —— 0xe17_0（JSON 业务参数，专用 wireName）。"""
    import json as _json
    自号 = int(原.调("取自己账号") or 0)
    if not 自号:
        return _错(1400, "还不知道自己的账号")
    条数 = params.get("count") or 99
    请求 = _json.dumps({"start": 0, "count": 条数})
    命令 = "MQUpdateSvc_com_qq_ti.web.OidbSvc.0xe17_0"
    体 = 造.拼(造.变长(2, 0), 造.字节段(3, 文本=请求))
    try:
        r = 原.调("发包", {"cmd": 命令, "body_hex": 体.hex(), "超时": 8.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, "%s 无应答：%s" % (命令, e))
    根 = 造.解包(r.get("正文_hex", ""))
    业务码 = 根.取varint(3) or 0
    if 业务码:
        return _错(业务码, "单向好友被拒（业务码=%s）" % 业务码)
    解 = None
    try:
        解 = _json.loads(根.取string(4) or "{}")
    except Exception:                                            # noqa: BLE001
        解 = {}
    if (解.get("ActionStatus") or "").upper() != "OK":
        return _错((解.get("ErrorCode") or 1), "单向好友查询失败：%s" % (解.get("ErrorInfo") or ""))
    return _好(解.get("rpt_block_list") or [])


# ================================================================ 注册（OneBot 标准名 + 别名）

# ============ 好友/群申请列表（接 persistence 持久层）============
def 好友申请列表(原, params):
    """get_friend_requests —— 持久层查请求表。"""
    条数 = params.get("count") or 50
    try:
        r = 原.调("查请求", {"kind": "friend", "状态": "pending", "条数": 条数})
    except Exception as e:                                       # noqa: BLE001
        return _错(1500, "查好友申请失败：%s" % e)
    return _好(r or [])


def 加群请求列表(原, params):
    """get_group_requests —— 持久层查请求表。"""
    条数 = params.get("count") or 50
    try:
        r = 原.调("查请求", {"kind": "group", "状态": "pending", "条数": 条数})
    except Exception as e:                                       # noqa: BLE001
        return _错(1500, "查加群申请失败：%s" % e)
    return _好(r or [])


动作表 = {
    "set_friend_remark": 设好友备注,
    "set_friends_category": 设好友分组,
    "delete_friend": 删好友,
    "clear_friend_remark": 清好友备注,
    "set_friend_add_request": 好友申请处理,
    "handle_friend_request": 好友申请处理,
    "get_doubt_friends_add_request": 陌生申请列表,
    "set_doubt_friends_add_request": 陌生申请处理,
    "oidb_fetch_user_profile_by_uid": 按uid查资料,
    "oidb_get_stranger_status": 在线状态,
    "get_unidirectional_friend_list": 单向好友,
    "oidb_get_unidirectional_friend_list": 单向好友,
    "get_friend_requests": 好友申请列表,
    "get_group_requests": 加群请求列表,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
