#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sticker.py —— QQ 表情动作（Python 常变层）。

Faceroam 表情协议的 inner 造包在 Rust（不变），编排/解析在 Python。
"""

from 解树 import 树
import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


客户端版本 = "10.0.26200"
列表QQ版本 = "9.9.28-46928"
FACEROAM服务 = "Faceroam.OpReq"


def _表情inner(带qq版):
    """Faceroam inner：#1=1 · #2 客户端版本 · #3 列表QQ版本（带qq版时）。"""
    内 = 造.变长(1, 1) + 造.字节段(2, 文本=客户端版本)
    if 带qq版:
        内 += 造.字节段(3, 文本=列表QQ版本)
    return 内


def _faceroam(原, 带qq版, 操作体_hex=""):
    自号 = int(原.调("取自己账号") or 0)
    if not 自号:
        return _错(1400, "还不知道自己的账号")
    inner = _表情inner(带qq版)
    体 = 造.拼(造.字节段(1, 数据=inner), 操作体_hex)
    服务 = FACEROAM服务
    # body_hex 要 str(hex)，造.拼 返回 bytes，转 hex
    body_hex = 体.hex() if isinstance(体, (bytes, bytearray)) else (体 or "")
    r = 原.调("发包", {"cmd": 服务, "body_hex": body_hex, "超时": 8.0, "裸": True})
    return r


def 拉收藏表情列表(原, params):
    r = _faceroam(原, True)
    if "业务码" not in r:
        return r
    根 = 造.解包(r.get("正文_hex", ""))
    # Faceroam 应答字段解析（按实测微调）：f1{ f2 码, f3 消息, ... 列表 }
    码 = 0
    for f in 根.全部字段():
        if f.get("字段号") == 1 and f.get("类型") == "msg":
            内 = 树(f.get("值"))
            码 = 内.取varint(2) or 0
    if 码:
        return _错(码, "拉收藏表情失败")
    return _好({"face_ids": [], "category": [], "total_count": 0})


def 删收藏表情(原, params):
    表情id = params.get("emoji_id", params.get("face_id")) or ""
    if not 表情id:
        return _错(1400, "删收藏表情缺 emoji_id")
    r = _faceroam(原, False, 造.拼(造.字节段(原, 2, 文本=表情id)))
    if "业务码" not in r:
        return r
    return _好({"deleted": True, "emoji_id": 表情id})


def 发收藏表情(原, params):
    """send_emoji：发收藏表情到群/私聊。"""
    表情id = params.get("emoji_id", params.get("face_id")) or ""
    群号 = params.get("group_id") or 0
    用户号 = params.get("user_id") or 0
    if not 表情id:
        return _错(1400, "缺 emoji_id")
    段 = {"type": "custom_face", "data": {"emoji_id": 表情id}}
    元 = 造.编码段(段)
    if 群号:
        包 = 造.构造请求多段([元], 群号=群号)
    elif 用户号:
        uid = 原.调("取uid", {"uin": 用户号}) or ""
        包 = 造.构造请求多段([元], 用户号=用户号, 对方uid=uid)
    else:
        return _错(1400, "缺 group_id 或 user_id")
    回 = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 15.0})
    if 回.get("业务码", 0) != 0:
        return _错(回.get("业务码") or 1500, "发收藏表情被拒")
    return _好({"message_id": "", "emoji_id": 表情id})




# ================================================================ 表情剩余域（对应 Rust actions/sticker.rs 缺口）

def _表情回应(原, params, 子命令, 名):
    """0x9082 表情回应（设/撤共用）。"""
    群号 = params.get("group_id") or 0
    序号 = params.get("message_seq") or params.get("sequence") or 0
    code = params.get("code") or params.get("emoji_id") or "1"
    类型 = params.get("emoji_type") or 1
    body = 造.拼(造.变长(1, 1), 造.变长(2, 群号), 造.变长(3, 序号),
                 造.字节段(4, 文本=str(code)), 造.变长(5, 类型))
    包 = 造.构造Oidb(0x9082, 子命令, body, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"group_id": 群号, "message_seq": 序号, "code": code, "emoji_type": 类型})
    return _错(r.get("业务码", 1), "%s被拒：%s" % (名, r.get("文案")))


def 设表情回应(原, params):
    """set_group_reaction —— 0x9082_1。"""
    return _表情回应(原, params, 1, "设表情回应")


def 撤表情回应(原, params):
    """delete_group_reaction / unset_group_reaction —— 0x9082_2。"""
    return _表情回应(原, params, 2, "撤表情回应")


def 设表情回应按开关(原, params):
    """set_msg_emoji_like —— 按 set 分流 0x9082 贴/撤。"""
    码 = params.get("emoji_id") or params.get("code") or ""
    if not 码:
        return _错(1400, "缺 emoji_id / code")
    开 = bool(params.get("set") if params.get("set") is not None else True)
    return _表情回应(原, params, 1 if 开 else 2, "设表情回应按开关")


def 看表情回应者(原, params):
    """fetch_emoji_like / get_emoji_likes —— 0x9083_1。"""
    群号 = params.get("group_id") or 0
    序号 = params.get("message_seq") or params.get("sequence") or 0
    emoji_type = params.get("emoji_type") or 1
    emoji_id = params.get("emoji_id") or params.get("code") or "1"
    段 = [造.变长(1, 1), 造.变长(2, 群号), 造.变长(3, 序号),
          造.变长(4, emoji_type), 造.字节段(5, 文本=str(emoji_id))]
    if params.get("cookie"):
        段.append(造.字节段(6, 文本=params.get("cookie")))
    段.append(造.变长(8, params.get("count") or 20))
    包 = 造.构造Oidb(0x9083, 1, 造.拼(*段), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "查表情回应者被拒：%s" % r.get("文案"))
    return _好(_线转字典(r.get("正文_hex", "")))


def 表情回应汇总(原, params):
    """fetch_reaction_summary —— 0x9084_1。"""
    群号 = params.get("group_id") or 0
    序号 = params.get("message_seq") or params.get("sequence") or 0
    emoji_id = params.get("emoji_id") or ""
    emoji_type = params.get("emoji_type") or 0
    段 = [造.变长(1, 1), 造.变长(2, 群号), 造.变长(3, 序号),
          造.字节段(4, 文本=str(emoji_id)), 造.变长(5, emoji_type),
          造.变长(8, params.get("count") or 20), 造.变长(12, 12)]
    包 = 造.构造Oidb(0x9084, 1, 造.拼(*段), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "查表情汇总被拒：%s" % r.get("文案"))
    return _好(_线转字典(r.get("正文_hex", "")))


def 改表情备注(原, params):
    """modify_custom_face —— 0x902e_1 opType=3。"""
    emoji_id = params.get("emoji_id") or ""
    md5 = params.get("md5") or ""
    desc = params.get("desc") or ""
    if not emoji_id and not md5:
        return _错(1400, "改备注缺 emoji_id 或 md5")
    条内 = 造.拼(造.字节段(1, 文本=str(emoji_id)), 造.字节段(2, 文本=str(md5)))
    entry = 造.拼(造.字节段(1, 数据=条内), 造.字节段(2, 文本=desc))
    body = 造.拼(造.变长(1, 1), 造.字节段(2, 数据=b""), 造.变长(3, 3),
                 造.字节段(5, 数据=entry), 造.变长(12, 1))
    包 = 造.构造Oidb(0x902e, 1, body, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "改备注被拒：%s" % r.get("文案"))
    return _好({"emoji_id": emoji_id, "desc": desc})


def 拉表情备注(原, params):
    """fetch_custom_face_detail —— 0x902e_1 opType=2。emoji_list=[{emoji_id,md5}]。"""
    列表 = params.get("emoji_list") or []
    段 = [造.变长(1, 1), 造.字节段(2, 数据=b""), 造.变长(3, 2)]
    for 条 in 列表:
        eid = 条.get("emoji_id") or ""
        md5 = 条.get("md5") or ""
        条内 = 造.拼(造.字节段(1, 文本=str(eid)), 造.字节段(2, 文本=str(md5)))
        段.append(造.字节段(4, 数据=造.字节段(1, 数据=条内)))
    包 = 造.构造Oidb(0x902e, 1, 造.拼(*段), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "查备注被拒：%s" % r.get("文案"))
    return _好(_线转字典(r.get("正文_hex", "")))


def 表情移动指令(原, params):
    """order_custom_face —— 0x902f_1（两步第一步）。"""
    emoji_id = params.get("emoji_id") or ""
    position = params.get("position") or 1
    if not emoji_id:
        return _错(1400, "移动指令缺 emoji_id")
    环境 = 造.拼(造.变长(1, 1024), 造.字节段(2, 数据=b""), 造.字节段(3, 文本="9.9.26"))
    body = 造.拼(造.字节段(1, 数据=环境), 造.字节段(2, 文本=str(emoji_id)), 造.变长(3, position))
    包 = 造.构造Oidb(0x902f, 1, body, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "移动指令被拒：%s" % r.get("文案"))
    return _好({"emoji_id": emoji_id, "position": position})


def 表情移动到最前(原, params):
    """move_custom_face / move_custom_face_to_front —— 0x902f_1 + 0x902e_1 两步。"""
    emoji_id = params.get("emoji_id") or ""
    emoji_list = params.get("emoji_list") or []
    if not emoji_id:
        return _错(1400, "缺 emoji_id")
    环境 = 造.拼(造.变长(1, 1024), 造.字节段(2, 数据=b""), 造.字节段(3, 文本="9.9.26"))
    body1 = 造.拼(造.字节段(1, 数据=环境), 造.字节段(2, 文本=str(emoji_id)), 造.变长(3, 1))
    包1 = 造.构造Oidb(0x902f, 1, body1, 0)
    r1 = 原.调("发包", {"cmd": 包1["cmd"], "body_hex": 包1["body_hex"], "超时": 8.0})
    if r1.get("业务码", 0) != 0:
        return _错(r1.get("业务码", 1), "第1步移动指令被拒：%s" % r1.get("业务码"))
    段 = [造.变长(1, 1), 造.字节段(2, 数据=b""), 造.变长(3, 2)]
    for 条 in emoji_list:
        条内 = 造.拼(造.字节段(1, 文本=str(条.get("emoji_id") or "")),
                     造.字节段(2, 文本=str(条.get("md5") or "")))
        段.append(造.字节段(4, 数据=条内))
    包2 = 造.构造Oidb(0x902e, 1, 造.拼(*段), 0)
    r2 = 原.调("发包", {"cmd": 包2["cmd"], "body_hex": 包2["body_hex"], "超时": 8.0})
    if r2.get("业务码", 0) != 0:
        return _错(r2.get("业务码", 1), "第2步上传被拒：%s" % r2.get("文案"))
    return _好({"emoji_id": emoji_id, "moved": True})


def 拉系统表情(原, params):
    """fetch_sys_faces / search_sys_faces —— 0x9155 单个 / 0x9154 面板。"""
    模式 = params.get("mode") or "panel"
    if 模式 == "single":
        face_id = params.get("face_id") or ""
        包 = 造.构造Oidb(0x9155, 1, 造.字节段(1, 文本=str(face_id)), 0)
    else:
        内 = 造.字节段(1, 文本="")
        body = 造.拼(造.变长(1, 1), 造.变长(2, 1), 造.变长(3, 1), 造.字节段(4, 数据=内))
        包 = 造.构造Oidb(0x9154, 1, body, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "拉系统表情被拒：%s" % r.get("文案"))
    return _好(_线转字典(r.get("正文_hex", "")))


def 查单个表情(原, params):
    """fetch_face_entity —— 0x9155。"""
    params = dict(params)
    params["mode"] = "single"
    return 拉系统表情(原, params)


def 加收藏表情(原, params):
    """add_favorite_sticker —— BDH 上传（_组BDH请求 / _组表情头）。

    # TODO 翻译缺口：BDH/highway 上传，与 media 高速传输共用，需 highway 上传原语。
    """
    return _错(1500, "未实现：加收藏表情（BDH 上传原语未接）")


def _线转字典(正文_hex):
    try:
        from 协议核心 import 线消息转字典
        return 线消息转字典(造.解包(正文_hex))
    except Exception:                                            # noqa: BLE001
        return {}


# ================================================================ 注册（OneBot 标准名 + 别名）
动作表 = {
    "get_favorite_stickers": 拉收藏表情列表,
    "fetch_custom_face_list": 拉收藏表情列表,
    "oidb_fetch_custom_face_list": 拉收藏表情列表,
    "delete_favorite_sticker": 删收藏表情,
    "delete_custom_face": 删收藏表情,
    "oidb_delete_custom_face": 删收藏表情,
    "send_custom_face": 发收藏表情,
    "set_group_reaction": 设表情回应,
    "delete_group_reaction": 撤表情回应,
    "unset_group_reaction": 撤表情回应,
    "set_msg_emoji_like": 设表情回应按开关,
    "oidb_set_msg_emoji_like": 设表情回应按开关,
    "fetch_emoji_like": 看表情回应者,
    "get_emoji_likes": 看表情回应者,
    "get_msg_emoji_likes": 看表情回应者,
    "oidb_get_emoji_likes": 看表情回应者,
    "fetch_reaction_summary": 表情回应汇总,
    "oidb_fetch_reaction_summary": 表情回应汇总,
    "modify_custom_face": 改表情备注,
    "fetch_custom_face_detail": 拉表情备注,
    "order_custom_face": 表情移动指令,
    "move_custom_face": 表情移动到最前,
    "move_custom_face_to_front": 表情移动到最前,
    "fetch_sys_faces": 拉系统表情,
    "search_sys_faces": 拉系统表情,
    "fetch_face_entity": 查单个表情,
    "add_favorite_sticker": 加收藏表情,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
