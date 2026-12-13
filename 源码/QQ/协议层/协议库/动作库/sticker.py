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
    r = _faceroam(原, False, 造.拼(造.字节段(2, 文本=表情id)))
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


def _组BDH请求(uin, md5, 字节数):
    """ImgStore.BDHExpressionRoam 请求体（对照历史真机跑通版 e51ce7f 的 BDHExpressionRoamReq）。

    结构三层，别再混：内层(#3 的 body，字段 1-16) + 尾(#1001) 是**分开**的两段。
    以前把 尾 塞进 内 层、还用含零变长写 0 值，服务器解内层字段错乱 → 回 'para error'。
    """
    内 = (造.变长(1, 0) + 造.变长(2, uin) + 造.变长(3, 0) + 造.字节段(4, 数据=md5)
          + 造.变长(5, 字节数) + 造.变长(7, 2) + 造.变长(8, 0) + 造.变长(9, 1)
          + 造.字节段(13, 文本="1.0.0") + 造.变长(16, 1))
    内尾 = 造.变长(1, 0) + 造.变长(2, 0) + 造.字节段(3, 文本="0")
    尾 = 造.字节段(1, 数据=内尾) + 造.变长(2, 1)
    return (造.变长(1, 3) + 造.变长(2, 1) + 造.字节段(3, 数据=内)
            + 造.变长(7, 9) + 造.字节段(1001, 数据=尾))


def _组表情头(uin, 总长, md5, token, emoji_id):
    """highway head（commandId=9）。serviceTicket 用 BDH token。"""
    基 = (造.变长(1, 1) + 造.字节段(2, 文本=str(uin)) + 造.字节段(3, 文本="PicUp.DataUp")
          + 造.变长(4, 1) + 造.变长(5, 0) + 造.变长(6, 总长) + 造.变长(7, 16) + 造.变长(8, 9))
    段 = (造.变长(1, 0) + 造.含零变长(2, 总长) + 造.含零变长(3, 0) + 造.含零变长(4, 总长)
          + 造.字节段(6, 数据=token) + 造.字节段(8, 数据=md5) + 造.字节段(9, 数据=md5))
    emoji_wrap = 造.字节段(1, 文本=emoji_id)
    return (造.字节段(1, 数据=基) + 造.字节段(2, 数据=段) + 造.字节段(3, 数据=emoji_wrap)
            + 造.含零变长(4, 0) + 造.变长(8, 9))


def 加收藏表情(原, params):
    """add_favorite_sticker —— BDH 上传：取会话→BDHExpressionRoam申请token→highway一帧。"""
    路 = params.get("file") or params.get("path") or ""
    if not 路:
        return _错(1400, "收藏表情要 file（本地图片路径）")
    try:
        数据 = open(路, "rb").read()
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "读不到图片：%s" % e)
    if not 数据:
        return _错(1400, "图片是空的")
    import highway
    md5 = highway.算md5(数据)
    uin = int(原.调("取自己账号") or 0)
    emoji_id = "%s_0_0_0_%s_0_0" % (uin, md5.hex().upper())
    会话 = highway.高速会话(原)
    if 会话.get("status") != "ok":
        return _错(1500, "取 highway 会话失败")
    # BDHExpressionRoam 申请 token
    体 = _组BDH请求(uin, md5, len(数据))
    r = 原.调("发包", {"cmd": "ImgStore.BDHExpressionRoam", "body_hex": 体.hex(), "超时": 15.0, "裸": True})
    if not r.get("正文_hex"):
        return _错(1500, "BDHExpressionRoam 无应答")
    根 = 造.解包(r.get("正文_hex", "") or "")
    # token = 响应 #3(body) 的 #8（对照历史真机版 e51ce7f：#3.inner.#8）
    token = ""
    for f in 根.全部字段():
        if f.get("字段号") == 3 and f.get("类型") in ("bytes", "msg"):
            内 = 造.解包(f.get("值") or "")
            if 内:
                token = 内.取bytes_hex(8) or ""
    if not token:
        return _错(1500, "BDHExpressionRoam 响应里没 token")
    # highway 上传一帧
    头 = _组表情头(uin, len(数据), md5, bytes.fromhex(token), emoji_id)
    帧 = highway.打包帧(头, 数据)
    d = 会话["data"]
    for s in (d.get("servers") or []):
        try:
            体段 = highway.发一帧(s["ip"], s["port"], uin, 帧, 40)
            回头, _ = highway.解帧(体段) or (None, None)
            if 回头 is None:
                continue
            根2 = 造.解包(回头.hex())
            错误码 = 根2.取varint(3) or 0
            if 错误码 == 0:
                return _好({"emoji_id": emoji_id, "uploaded": True})
        except Exception:                                        # noqa: BLE001
            continue
    return _错(1500, "加收藏表情 highway 上传失败")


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
