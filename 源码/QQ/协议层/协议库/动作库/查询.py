#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""query.py —— QQ 查询类动作（Python 常变层，含手写 protobuf 字段解析）。

分层（2026-12-12 用户定）：
    Rust 原语只出「构造Oidb / 构造好友列表 / 构造群列表 / 发包 / 解包 / 状态」等通用收发。
    **字段解析（按字段号抠数据）在 Python 写**（本文件），解树.py 提供取字段工具。

每个动作 = 调原语造包发包 → 解包拿 JSON 树 → Python 逐字段抠 → 组 OneBot JSON。
"""

from 解树 import 树, 解群成员列表, 历史转事件, _成子
import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def _线转字典(原, 正文_hex):
    try:
        from 协议核心 import 线消息转字典
        return 线消息转字典(造.解包(正文_hex))
    except Exception:                                            # noqa: BLE001
        return {}


def 取好友列表(原, params):
    """get_friend_list：OIDB 0xfd4_1 好友列表，分页拉全。字段解析在 Python。"""
    每页 = int(params.get("count") or 300)
    好友们 = []
    见过 = set()
    cookie_hex = ""
    while True:
        包 = 造.构造好友列表(每页, bytes.fromhex(cookie_hex or ""))
        try:
            r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
        except RuntimeError as e:
            return _错(1500, "0xfd4_1 无应答：%s" % e)
        if r.get("业务码", 0) != 0:
            return _错(r.get("业务码"), "好友列表被拒（业务码=%s）" % r.get("业务码"),
                       {"已取": len(好友们)})
        根 = 造.解包(r.get("正文_hex", ""))
        新cookie_hex = ""
        本页 = 0
        for f in 根.全部字段():
            if f.get("字段号") == 2 and f.get("类型") == "bytes":
                新cookie_hex = f.get("值") or ""
            elif f.get("字段号") == 101 and f.get("类型") in ("msg", "bytes"):
                # 回包里好友条目是 bytes(嵌套 protobuf hex)，用 造.解包 解成子树
                内 = 树(f.get("值")) if f.get("类型") == "msg" else 造.解包(f.get("值") or "")
                项 = {"user_id": 0, "uid": "", "属性": {}}
                for g in 内.全部字段():
                    if g.get("字段号") == 3 and g.get("类型") in ("varint", "fixed32", "fixed64"):
                        项["user_id"] = int(g.get("值") or 0)
                    elif g.get("字段号") == 1 and g.get("类型") in ("string", "bytes"):
                        项["uid"] = 内.取string(1) or ""
                    elif g.get("字段号") == 10001 and g.get("类型") == "msg":
                        属性 = 树(g.get("值"))
                        码 = 属性.取varint(1) or 0
                        值f = 属性.取字段(2)
                        值 = None
                        if 值f:
                            if 值f.get("类型") in ("varint", "fixed32", "fixed64"):
                                值 = int(值f.get("值") or 0)
                            elif 值f.get("类型") == "bytes":
                                值 = 值f.get("值")  # hex
                        if 码:
                            项["属性"][str(码)] = 值
                if 项["user_id"] and 项["user_id"] not in 见过:
                    见过.add(项["user_id"])
                    好友们.append(项)
                    本页 += 1
                    # 记 uid 映射（内存 + 持久），供私信 取uid 用
                    if 项["uid"]:
                        try:
                            原.调("存uid", {"uin": 项["user_id"], "uid": 项["uid"]})
                        except Exception:                                # noqa: BLE001
                            pass
        if not 新cookie_hex or 新cookie_hex == cookie_hex or 本页 == 0:
            break
        cookie_hex = 新cookie_hex
    return _好(好友们)


def 取群列表(原, params):
    """get_group_list：OIDB 0xfe5_2 群列表。字段解析在 Python。

    群列表应答不带群名/人数（实测群信息只有 群主uid/f8/f34/f4000），
    群名从持久层学（原语 查群名），人数同理。
    """
    包 = 造.构造群列表()
    try:
        r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    except RuntimeError as e:
        return _错(1500, str(e), [])
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "群列表被拒：%s" % r.get("文案"), [])
    根 = 造.解包(r.get("正文_hex", ""))
    出 = []
    for f in 根.重复(2):
        if not isinstance(f, 树):
            continue
        群号 = f.取varint(3) or 0
        if not 群号:
            continue
        信息 = f.取子(4) or 树({})
        群主uid = ""
        者 = 信息.取子(1)
        if 者:
            群主uid = 者.取string(2) or ""
        学名 = 原.调("查群名", {"群号": 群号}) or ""
        出.append({
            "group_id": 群号,
            "group_name": 学名 or (信息.取string(5) or ""),
            "member_count": 信息.取varint(4) or 0,
            "member_max": 信息.取varint(3) or 0,
            "create_time": 信息.取varint(2) or 0,
            "question": 信息.取string(19) or "",
            "owner_uid": 群主uid,
            "remark": f.取string(5) or "",
            "mute_all": (信息.取varint(10) == 4294967295),
        })
    return _好(出)


def 取群信息(原, params):
    """get_group_info：OIDB 0xfe7 群详情。字段解析在 Python（对应 Rust actions/query.rs 取群信息）。

    真机实测应答结构（2026-12-11 校正）：
        根 = {1: {1:群号, 2:0, 3: 群资料{...}}}
        群资料字段：f1 群主uid, f2 createTime, f5 人数上限, f6 当前人数,
                   f15 群名, f16 群简介, f21 群号, f24 入群问题
    """
    群号 = int(params.get("group_id") or 0)
    if not 群号:
        return _错(1400, "缺 group_id")
    自号 = int(原.调("取自己账号") or 0)
    包 = 造.构造群详情(群号, 自号)
    try:
        r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    except RuntimeError as e:
        return _错(1500, "群详情无应答：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "群详情被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    内 = 根.取子(1) or 根
    详 = 内.取子(3) or 内
    群名 = 详.取string(15) or ""
    出 = {
        "group_id": 群号,
        "group_name": 群名,
        "member_count": 详.取varint(6) or 0,
        "member_max": 详.取varint(5) or 0,
        "create_time": 详.取varint(2) or 0,
        "level": 详.取varint(10) or 0,
        "owner_uid": 详.取bytes_hex(1) or "",
        "question": 详.取string(24) or "",
        "notice_preview": 详.取string(16) or "",
        "group_desc": 详.取string(16) or "",
    }
    # 群名存进持久层（get_group_list 补群名用）
    if 群名:
        try:
            原.调("存群名", {"群号": 群号, "群名": 群名})
        except Exception:                                    # noqa: BLE001
            pass
    return _好(出)



# ---------------------------------------------------------------- 成员 / 缓存 / 历史 / 已读
# 从 Rust actions/query.rs 翻来（渐进翻译：翻好的走 Python，没翻的走 Rust 兜底）。
# 构造在 造.py，解树在 解树.py，只经 原语 发包/持久化（传输与状态留 Rust）。


def 取群成员列表(原, params):
    """get_group_member_list：OIDB 0xfe7_3 群成员列表（0xfe7_3 开关表在 造.构造群成员列表）。"""
    群号 = int(params.get("group_id") or 0)
    if not 群号:
        return _错(1400, "取群成员列表缺 group_id")
    包 = 造.构造群成员列表(群号, b"")
    r = None
    for _试 in range(2):
        try:
            r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 20.0})
            break
        except RuntimeError as e:
            if _试 == 0:
                continue
            return _错(1500, "群成员列表无应答：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "群成员被拒：%s" % r.get("文案"))
    自号 = int(原.调("取自己账号") or 0)
    成员们 = 解群成员列表(造.解包(r.get("正文_hex", "")), 自号)
    return _好(成员们)


def 取群成员信息(原, params):
    """get_group_member_info：拉一遍成员列表再按 user_id 找（没快照，跟 Rust 兜底同款）。"""
    群号 = int(params.get("group_id") or 0)
    user_id = int(params.get("user_id") or 0)
    if not 群号 or not user_id:
        return _错(1400, "取群成员信息缺 group_id 或 user_id")
    包 = 造.构造群成员列表(群号, b"")
    r = None
    for _试 in range(2):
        try:
            r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 20.0})
            break
        except RuntimeError as e:
            if _试 == 0:
                continue
            return _错(1500, "群成员列表无应答：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "群成员被拒：%s" % r.get("文案"))
    自号 = int(原.调("取自己账号") or 0)
    成员们 = 解群成员列表(造.解包(r.get("正文_hex", "")), 自号)
    for m in 成员们:
        if int(m.get("user_id") or 0) == user_id:
            return _好(m)
    return _错(1404, "群里没这个人")


def 取本地消息缓存(原, params):
    """get_msg_cache / get_local_msg_history：SQLite 秒回，不发包。

    给 message_id 查单条；否则按 会话(群号/私聊+发送者) 拉最近 N 条。
    """
    if params.get("message_id") is not None:
        mid = int(params.get("message_id") or 0)
        hit = 原.调("查消息", {"mid": mid})
        if hit is None:
            return _错(1404, "本地缓存里没有 message_id=%s" % mid)
        return _好(hit)
    群号 = params.get("group_id")
    群号 = int(群号) if 群号 is not None else None
    发送者 = params.get("user_id")
    发送者 = int(发送者) if 发送者 is not None else None
    条数 = int(params.get("count") or 20)
    私聊 = bool(params.get("private") or False)
    拉 = 原.调("拉历史", {"群号": 群号, "私聊": 私聊, "发送者": 发送者,
                    "条数": 条数, "倒序": True}) or {}
    rows = 拉.get("消息") or []
    return _好({"消息": rows, "条数": len(rows), "统计": 原.调("持久统计") or {}})


def 取uid映射(原, params):
    """get_uid_map：持久层 uin↔uid 映射查询。"""
    if params.get("uin") is not None:
        uin = int(params.get("uin") or 0)
        uid = 原.调("查uid", {"uin": uin}) or ""
        return _好({"uin": uin, "uid": uid})
    全 = (原.调("全部uid") or {}).get("映射") or []
    表 = [[x.get("uin"), x.get("uid")] for x in 全]
    return _好({"映射": 表, "条数": len(表)})


def 取群历史(原, params):
    """get_group_msg_history：SsoGetGroupMsg 拉一段历史 → 事件列表。

    要 message_seq（末位）；不给就查持久层最新序号，都没有就 1404。
    """
    群号 = int(params.get("group_id") or 0)
    if not 群号:
        return _错(1400, "拉历史缺 group_id")
    末 = int(params.get("message_seq") or 0)
    if not 末:
        末 = int(原.调("最新序号", {"群号": 群号}) or 0)
    if not 末:
        return _错(1404, "不知道这个群的消息序号（先让群里有人说句话，或直接带 message_seq）")
    条数 = int(params.get("count") or 20)
    体 = 造.构造拉群历史(群号, max(末 - 条数, 1), 末)
    try:
        r = 原.调("发包", {"cmd": 造.命令名_群历史, "body_hex": 体.hex(),
                    "超时": 10.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, "群历史无应答：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "群历史被拒：%s" % r.get("文案"))
    自号 = int(原.调("取自己账号") or 0)
    消息们 = 历史转事件(造.解包(r.get("正文_hex", "")), 自号)
    return _好({"messages": 消息们, "字节数": len(bytes.fromhex(r.get("正文_hex", "") or ""))})


def 取单条消息(原, params):
    """get_msg：本地索引定位 (群号, 序号) → 拉一小段回来找这条。"""
    if params.get("message_id") is None:
        return _错(1400, "缺 message_id")
    mid = int(params.get("message_id") or 0)
    记 = 原.调("查索引", {"mid": mid})
    if not 记:
        return _错(1404, "本地索引里没有 message_id=%s（重启会清索引）" % mid)
    群号 = int(记.get("群号") or 0)
    序号 = int(记.get("序号") or 0)
    if not 群号 or not 序号:
        return _错(1404, "索引里这条消息没有序号，取不了")
    自号 = int(原.调("取自己账号") or 0)
    体 = 造.构造拉群历史(群号, max(序号 - 2, 1), 序号)
    try:
        r = 原.调("发包", {"cmd": 造.命令名_群历史, "body_hex": 体.hex(),
                    "超时": 10.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, "群历史无应答：%s" % e)
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "群历史被拒：%s" % r.get("文案"))
    事件 = 历史转事件(造.解包(r.get("正文_hex", "")), 自号)
    for ev in 事件:
        if int(ev.get("message_id") or 0) == mid or int(ev.get("message_seq") or 0) == 序号:
            return _好(ev)
    return _错(1404, "服务端这一段里没有这条，附近有 %d 条" % len(事件), {"附近": 事件})


def _解已读回执(正文_hex):
    """SsoReadedReportResp → {"码","说明","群":{群号:[读,最新]},"私聊":{uid:[读,最新,时间]}}。"""
    根 = 造.解包(正文_hex or "")
    码 = 根.取varint(1) or 0
    说明 = 根.取string(2) or ""
    群 = {}
    私聊 = {}
    for f in 根.全部字段():
        号 = f.get("字段号")
        if 号 not in (3, 4):
            continue
        条 = _成子(f)
        if 条 is None:
            continue
        if 号 == 3:
            # 群回执：#3 群号、#4 readSeq、#5 latestSeq
            群[str(条.取varint(3) or 0)] = [条.取varint(4) or 0, 条.取varint(5) or 0]
        else:
            # 私聊回执：#3 targetUin（常 0）、#4 uid、#5 readSeq、#6 latestSeq、#7 time
            值 = [条.取varint(5) or 0, 条.取varint(6) or 0, 条.取varint(7) or 0]
            uid键 = 条.取string(4) or ""
            uin键 = 条.取varint(3) or 0
            if uid键:
                私聊[uid键] = 值
            if uin键:
                私聊[str(uin键)] = 值
    return {"码": 码, "说明": 说明, "群": 群, "私聊": 私聊}


def 标记已读(原, params):
    """mark_msg_as_read：SsoReadedReport 两步——先探（seq=0 不会把已读往回推），落后才补。

    会话已读回执在群里对别人可见（「已读」提示），所以只在真的落后时才补发。
    """
    群号 = int(params.get("group_id") or 0)
    用户号 = int(params.get("user_id") or 0)
    if params.get("message_id") is not None and not 群号 and not 用户号:
        记 = 原.调("查索引", {"mid": int(params.get("message_id") or 0)})
        if 记:
            群号 = int(记.get("群号") or 0)
            用户号 = int(记.get("用户号") or 0)
    if not 群号 and not 用户号:
        return _错(1400, "缺 group_id / user_id（或给一条本地索引里的 message_id）")
    uid = ""
    if 用户号:
        uid = 原.调("查uid", {"uin": 用户号}) or ""
        if not uid:
            return _错(1404, "不知道 user_id=%s 的 uid" % 用户号)

    def 发送(群们, 私聊们):
        体 = 造.构造已读上报(群们, 私聊们)
        try:
            r = 原.调("发包", {"cmd": 造.命令名_已读上报, "body_hex": 体.hex(),
                        "超时": 8.0, "裸": True})
        except RuntimeError:
            return None
        if r.get("业务码", 0) != 0:
            return {"码": r.get("业务码"), "说明": r.get("文案") or "", "群": {}, "私聊": {}}
        return _解已读回执(r.get("正文_hex", ""))

    探 = 发送([(群号, 0)] if 群号 else [], [(uid, 0, 0)] if uid else [])
    if 探 is None:
        return _错(1500, "已读上报没应答（可能被限流，隔几秒再试）")
    if int(探.get("码") or 0) != 0:
        return _错(探.get("码"), "已读上报被拒：%s" % 探.get("说明"))

    群待补 = []
    私聊待补 = []
    if 群号:
        条 = (探.get("群") or {}).get(str(群号))
        if 条:
            读, 最新 = int(条[0] or 0), int(条[1] or 0)
            if 最新 > 读:
                群待补.append((群号, 最新))
    if uid:
        条 = (探.get("私聊") or {}).get(uid) or (探.get("私聊") or {}).get(str(用户号))
        if 条:
            读, 最新, 时间 = int(条[0] or 0), int(条[1] or 0), int(条[2] or 0)
            if 最新 > 读:
                私聊待补.append((uid, 时间, 最新))

    if not 群待补 and not 私聊待补:
        return _好({"already_read": True,
                    "group_id": 群号 or None, "user_id": 用户号 or None, "探测": 探})

    确 = 发送(群待补, 私聊待补)
    if 确 is None:
        return _错(1500, "已读确认没应答", {"探测": 探})
    结果 = {
        "群_log": (探.get("群") or {}),
        "群_确认": (确.get("群") or {}),
        "群号": 群号 or None,
        "用户号": 用户号 or None,
    }
    if 群号:
        条 = (确.get("群") or {}).get(str(群号))
        if 条:
            读, 最新 = int(条[0] or 0), int(条[1] or 0)
            结果["read_seq"] = 读
            结果["latest_seq"] = 最新
            结果["已读到位"] = 读 >= 最新
    if 用户号:
        结果["私聊_确认"] = (确.get("私聊") or {})
    if int(确.get("码") or 0) != 0:
        return _错(确.get("码"), "已读确认被拒：%s" % 确.get("说明"), 结果)
    return _好(结果)



# ---------------------------------------------------------------- 注册


# ================================================================ 查询剩余域（对应 Rust actions/query.rs 后半段）
# 纯发包组 JSON：构造 → 发包 → 解树 → 组结果。字段号逐个照抄 query.rs。

def 艾特全体剩余(原, params):
    """get_at_all_remain —— 0x8a7_0。#2 群剩、#3 号剩、#6 可艾特。"""
    群号 = params.get("group_id") or 0
    自己 = int(原.调("取自己账号") or 0)
    if not 群号:
        return _错(1400, "缺 group_id")
    if not 自己:
        return _错(1400, "还不知道自己的账号")
    体 = 造.拼(造.变长(1, 1), 造.变长(2, 2), 造.变长(3, 1),
              造.变长(4, 自己), 造.变长(5, 群号), 造.变长(6, 0))
    包 = 造.构造Oidb(0x8a7, 0, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "@全体剩余查询被拒（业务码=%s）%s" % (r.get("业务码"), r.get("文案")))
    内 = 造.解包(r.get("正文_hex", ""))
    return _好({
        "can_at_all": (内.取varint(6) or 0) != 0,
        "remain_at_all_count_for_group": 内.取varint(2) or 0,
        "remain_at_all_count_for_uin": 内.取varint(3) or 0,
    })


def 转字典(体_hex, 深度=0):
    """任意 protobuf → 嵌套 dict（字段号→值）。对应 Rust query::转字典。"""
    if not 体_hex or 深度 > 8:
        return None
    try:
        m = 造.解包(体_hex)
    except Exception:                                            # noqa: BLE001
        return None
    出 = {}
    for f in m.全部字段():
        类 = f.get("类型")
        值 = f.get("值")
        if 类 == "bytes":
            try:
                s = bytes.fromhex(值 or "").decode("utf-8")
                可打印 = (not s) or all(32 <= ord(c) < 127 or ord(c) >= 160 for c in s)
                if 可打印:
                    出[str(f.get("字段号"))] = s
                    continue
            except Exception:                                    # noqa: BLE001
                pass
            出[str(f.get("字段号"))] = 转字典(值, 深度 + 1) or 值
        else:
            出[str(f.get("字段号"))] = 值
    return 出


def 原始转储(原, params):
    """oidb_dump —— 裸发包，自己解头三字段 / #4 明文 / #11 附件 / 整包 hex。"""
    名字 = params.get("名字") or ""
    主 = params.get("cmd") or ""
    if not 主 and not 名字:
        return _错(1400, "缺 cmd（形如 0xcde）或 名字（完整 serviceCmd）")
    子号 = params.get("sub") or 0
    body_s = params.get("body") or ""
    try:
        载荷 = bytes.fromhex(body_s) if body_s else b""
    except Exception:                                            # noqa: BLE001
        return _错(1400, "body 不是合法 hex")
    if 名字:
        命令, 体 = 名字, 载荷
    else:
        主号 = int(主, 16) if 主.lower().startswith("0x") else int(主 or 0)
        包 = 造.构造Oidb(主号, 子号, 载荷, 0)
        命令, 体 = 包["cmd"], bytes.fromhex(包["body_hex"])
    超时 = params.get("超时") or 8.0
    try:
        r = 原.调("发包", {"cmd": 命令, "body_hex": 体.hex(), "超时": 超时, "裸": True})
    except RuntimeError as e:
        return _错(1500, "%s 无应答：%s" % (命令, e))
    裸 = bytes.fromhex(r.get("正文_hex", ""))
    根 = 造.解包(裸.hex())
    头 = {}
    明文 = b""
    附件 = []
    for f in 根.全部字段():
        号 = f.get("字段号")
        值 = f.get("值")
        if 号 in (1, 2, 3) and f.get("类型") == "varint":
            头[str(号)] = 值
        elif 号 == 4 and f.get("类型") == "bytes":
            明文 = bytes.fromhex(值 or "")
        elif 号 == 11 and f.get("类型") == "bytes":
            b = bytes.fromhex(值 or "")
            项 = {"长": len(b)}
            try:
                内 = 造.解包(b.hex())
                for g in 内.全部字段():
                    if g.get("类型") == "bytes" and len(bytes.fromhex(g.get("值") or "")) <= 64:
                        bb = bytes.fromhex(g.get("值") or "")
                        try:
                            项[str(g.get("字段号"))] = bb.decode("utf-8")
                        except Exception:                        # noqa: BLE001
                            项[str(g.get("字段号"))] = bb.hex()
                    elif g.get("类型") == "varint":
                        项["%s号" % g.get("字段号")] = g.get("值")
            except Exception:                                    # noqa: BLE001
                pass
            附件.append(项)
    明文值 = None
    if 明文:
        try:
            明文值 = 转字典(明文.hex(), 0)
        except Exception:                                        # noqa: BLE001
            明文值 = None
    return _好({
        "字节数": len(裸), "头": 头,
        "明文体字节数": len(明文), "明文体": 明文值,
        "附件": 附件, "hex": 裸.hex(),
    })


def 取库密钥(原, params):
    """get_db_key —— 0xcde_2。读库文件头部 47 处 128 字符 hex 盐 → 换密钥。"""
    路 = params.get("db_path") or ""
    if not 路:
        return _错(1400, "缺 db_path")
    try:
        with open(路, "rb") as fh:
            fh.seek(47)
            盐段 = fh.read(128)
        salt = 盐段.decode("ascii") if all(c in b"0123456789abcdefABCDEF" for c in 盐段) else ""
    except Exception as e:                                        # noqa: BLE001
        return _错(1404, "读不到库文件 %s：%s" % (路, e))
    if not salt:
        return _错(1404, "%s 头部偏移 47 处不是 128 字符 hex 盐" % 路)
    内层 = 造.拼(造.字节段(1, 文本=salt))
    体 = 造.字节段(2, 数据=内层)
    包 = 造.构造Oidb(3294, 2, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "0xcde_2 应答说不行：%s" % r.get("文案"))
    密钥 = ""
    内 = 造.解包(r.get("正文_hex", ""))
    for f in 内.全部字段():
        if f.get("字段号") == 2:
            层 = 造.解包(f.get("值") or "")
            if 层:
                for g in 层.全部字段():
                    if g.get("字段号") == 1:
                        try:
                            密钥 = bytes.fromhex(g.get("值") or "").decode("utf-8")
                        except Exception:                        # noqa: BLE001
                            密钥 = ""
    return _好({"db_key": 密钥, "salt": salt})


def 英翻中(原, params):
    """translate_en2zh / en2zh —— 0x990_2。"""
    词们 = [w for w in (params.get("words") or []) if w]
    if not 词们 and (params.get("text") or ""):
        词们 = [params.get("text")]
    if not 词们:
        return _错(1400, "缺 words/text")
    翻译体 = 造.拼(造.字节段(1, 文本="en"), 造.字节段(2, 文本="zh"),
                  *[造.字节段(3, 文本=w) for w in 词们])
    体 = 造.拼(造.字节段(2, 数据=翻译体), 造.变长(10, 1), 造.变长(12, 1))
    包 = 造.构造Oidb(0x990, 2, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "翻译被拒：%s" % r.get("文案"))
    return _好(转字典(r.get("正文_hex", ""), 0))


def 在线设备(原, _params):
    """get_online_clients —— 在线设备快照（QQ 只在设备变化时推）。"""
    快照 = 原.调("在线设备快照")
    if 快照:
        return _好({"clients": 快照, "收到过推送": True, "台数": len(快照) if isinstance(快照, list) else 0})
    r = _好({"clients": [], "收到过推送": False})
    r["message"] = "还没收到过在线设备推送（QQ 只在设备变化时推）"
    return r


def 取私聊历史(原, params):
    """get_private_msg_history / get_friend_msg_history —— SsoGetRoamMsg（裸协议）。"""
    号 = params.get("user_id") or 0
    if not 号:
        return _错(1400, "缺 user_id")
    uid = 原.调("取uid", {"uin": 号}) or ""
    if not uid:
        return _错(1404, "不知道 user_id=%s 的 uid（先让 TA 发条消息）" % 号)
    条数 = params.get("count") or 20
    import time as _t
    时间 = max(int(params.get("time") or 0), 0, int(_t.time()))
    随机 = params.get("random") or 0
    方向 = bool(params.get("direction") if params.get("direction") is not None else True)
    body = 造.构造拉私聊历史(uid, 时间, 随机, 条数, 方向)
    try:
        r = 原.调("发包", {"cmd": 造.命令名_私聊历史, "body_hex": body.hex() if isinstance(body, (bytes, bytearray)) else body, "超时": 10.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, "SsoGetRoamMsg 无应答：%s" % e)
    自号 = int(原.调("取自己账号") or 0)
    from 解树 import 私聊历史转事件
    事件, 游标 = 私聊历史转事件(造.解包(r.get("正文_hex", "")), 自号)
    if (游标.get("result") or 0) != 0:
        return _错(游标.get("result") or 1, "私聊历史被拒：%s" % (游标.get("说明") or "无说明"),
                   {"事件": 事件, "分页": 游标})
    下一页 = 游标.get("下一页") or {}
    完 = bool(游标.get("is_complete"))
    r2 = _好(事件)
    r2["message"] = "共 %d 条 · 下一页游标 time=%s random=%s · 到底=%s" % (
        len(事件), 下一页.get("time") or 0, 下一页.get("random") or 0, 完)
    return r2


def 取下载rkey(原):
    """0x9067_202 拉 rkey 表 → {类型: (rkey, 期)}。"""
    common = 造.拼(造.变长(1, 1), 造.变长(2, 202))
    scene = 造.拼(造.变长(101, 2), 造.变长(102, 1), 造.变长(200, 0))
    client = 造.拼(造.变长(1, 2))
    头 = 造.拼(造.字节段(1, 数据=common), 造.字节段(2, 数据=scene), 造.字节段(3, 数据=client))
    类型们 = 造.拼(*[造.变长(1, t) for t in (10, 20, 2)])
    体 = 造.拼(造.字节段(1, 数据=头), 造.字节段(4, 数据=类型们))
    包 = 造.构造Oidb(36967, 202, 体, 1)
    表 = {}
    try:
        r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 10.0})
        外层 = 造.解包(r.get("正文_hex", ""))
        for f in 外层.全部字段():
            if f.get("字段号") != 4:
                continue
            组 = 造.解包(f.get("值") or "")
            for g in (组.全部字段() if 组 else []):
                if g.get("字段号") != 1:
                    continue
                项 = 造.解包(g.get("值") or "")
                值 = ""
                期 = 0
                类 = 0
                for k in (项.全部字段() if 项 else []):
                    号, 值k = k.get("字段号"), k.get("值")
                    if 号 == 1 and k.get("类型") == "bytes":
                        try:
                            值 = bytes.fromhex(值k or "").decode("utf-8")
                        except Exception:                        # noqa: BLE001
                            值 = ""
                    elif 号 == 2 and k.get("类型") == "varint":
                        期 = int(值k or 0)
                    elif 号 == 5 and k.get("类型") == "varint":
                        类 = int(值k or 0)
                if 值:
                    表[类] = (值, 期)
    except Exception:                                            # noqa: BLE001
        pass
    return 表


def 下载rkey(原, _params):
    """oidb_fetch_download_rkeys —— 拉 rkey 表并缓存。"""
    表 = 取下载rkey(原)
    if not 表:
        return _错(1500, "0x9067_202 没给 rkey（可能被限流，隔几秒再试）")
    from 解树 import rkey缓存
    rkey缓存.设({str(k): v[0] for k, v in 表.items()})
    取 = lambda k: (表.get(k, ("", 0))[0] or "")[:12]             # noqa: E731
    return _好({
        "rkeys": {str(k): {"rkey": v[0], "ttl": v[1]} for k, v in 表.items()},
        "私聊图": 取(10), "群图": 取(20), "兜底": 取(2),
    })


def 解转发节点们(根_or_hex, 自号):
    """合并转发回包 → [节点]。对应 Rust query::解转发节点们。"""
    根 = 造.解包(根_or_hex) if isinstance(根_or_hex, str) else 根_or_hex
    出 = []
    for f in (根.全部字段() if 根 else []):
        if f.get("字段号") != 7:
            continue
        包 = 造.解包(f.get("值") or "")
        if not 包:
            continue
        def 子(号):
            for x in 包.全部字段():
                if x.get("字段号") == 号:
                    return 造.解包(x.get("值") or "")
            return None
        头 = 子(1)
        uin = 头.取varint(1) if 头 else 0
        转 = None
        if 头:
            for x in 头.全部字段():
                if x.get("字段号") == 7:
                    转 = 造.解包(x.get("值") or "")
        名 = (转.取string(6) if 转 else "") or ""
        内容头 = 子(2)
        时间 = 内容头.取varint(6) if 内容头 else 0
        体3 = 子(3)
        文本 = ""
        if 体3:
            文本 = 体3.取string(1) or ""
        出.append({"user_id": uin, "name": 名, "time": 时间, "content": 文本})
    return 出


def 取合并转发(原, params):
    """get_forward_msg —— SsoRecvLongMsg（裸协议）→ 节点们。"""
    res = params.get("id") or params.get("res_id") or ""
    if not res:
        return _错(1400, "合并转发缺 res_id")
    自号 = int(原.调("取自己账号") or 0)
    自己uid = 原.调("取uid", {"uin": 自号}) or ""
    if not 自己uid:
        return _错(1404, "还不知道自己的 uid")
    body = 造.构造取合并转发(res, 自己uid)
    try:
        r = 原.调("发包", {"cmd": 造.命令名_取合并转发, "body_hex": body.hex() if isinstance(body, (bytes, bytearray)) else body, "超时": 8.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, str(e))
    正文 = bytes.fromhex(r.get("正文_hex", ""))
    节点们 = 解转发节点们(正文.hex(), 自号)
    return _好({"messages": 节点们, "字节数": len(正文)})



# ================================================================ query 缺口补充（照 query.rs 1352-1520）

def 取群成员列表原始(原, params):
    """get_group_member_list_raw —— 0xfe7_3 原始回包整树。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    _包 = 造.构造群成员列表(群号, b"")
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "群成员列表被拒：%s" % r.get("文案"))
    return _好(_线转字典(原, r.get("正文_hex", "")))


def 取管理权限(原, params):
    """get_group_admin_permissions / oidb_get_admin_permissions —— 0x9164_2。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    us = []
    if params.get("user_id"):
        us.append(params.get("user_id"))
    if params.get("user_ids"):
        us.extend(params.get("user_ids"))
    if not us:
        return _错(1400, "缺 user_id / user_ids")
    段 = [造.变长(1, 群号)]
    for u in us:
        段.append(造.字节段(2, 文本=str(u)))
    包 = 造.构造Oidb(0x9164, 2, 造.拼(*段), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0, "裸": True})
    return _好(_线转字典(原, r.get("正文_hex", "")))


def 机器人号段(原, params):
    """oidb_fetch_robot_uin_ranges —— 0x496_0。"""
    体 = 造.拼(造.变长(5, 1), 造.变长(6, params.get("type") or 1),
               造.变长(7, params.get("version") or 0),
               造.变长(8, params.get("aio_keyword_version") or 0))
    包 = 造.构造Oidb(1174, 0, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "0x496_0 应答说不行")
    根 = 造.解包(r.get("正文_hex", ""))
    正文 = b""
    for f in 根.全部字段():
        if f.get("字段号") == 4 and f.get("类型") == "bytes":
            正文 = bytes.fromhex(f.get("值") or "")
    return _好(转字典(正文.hex(), 0))


def AI语音列表(原, params):
    """oidb_fetch_ai_voice_list —— 0x929d_0（带保留位）。"""
    体 = 造.变长(2, params.get("chat_type") or 1)
    包 = 造.构造Oidb(37533, 0, 体, 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 10.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "0x929d_0 应答说不行")
    return _好(转字典(r.get("正文_hex", ""), 0))


def AI语音合成(原, params):
    """oidb_fetch_ai_voice —— 0x929b_0（带保留位）。"""
    文 = (params.get("text") or "").strip()
    声音 = (params.get("voice_id") or "").strip()
    if not 文 or not 声音:
        return _错(1400, "缺 text / voice_id")
    群号 = params.get("group_id") or 0
    体 = 造.拼(造.变长(1, 群号), 造.字节段(2, 文本=声音), 造.字节段(3, 文本=文),
               造.变长(4, params.get("chat_type") or 1),
               造.字节段(5, 数据=造.字节段(1, 文本=str(params.get("session_id") or "0"))))
    包 = 造.构造Oidb(37531, 0, 体, 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 20.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "0x929b_0 应答说不行")
    return _好(转字典(r.get("正文_hex", ""), 0))


# ================================================================ uid/uin 映射（持久层）
def 查uin(原, params):
    """查uin：uid → uin（持久层 uid 表）。"""
    uid = params.get("uid") or ""
    if not uid:
        return _错(1400, "缺 uid")
    uin = 原.调("查uin", {"uid": uid})
    return _好({"uin": uin or 0})


def 查uid(原, params):
    """查uid：uin → uid（持久层 uid 表）。"""
    uin = params.get("uin") or 0
    if not uin:
        return _错(1400, "缺 uin")
    uid = 原.调("查uid", {"uin": uin})
    return _好({"uid": uid or ""})


def 存uid(原, params):
    """存uid：uin ↔ uid 映射（持久层 uid 表）。"""
    uin = params.get("uin") or 0
    uid = params.get("uid") or ""
    if not uin or not uid:
        return _错(1400, "缺 uin/uid")
    原.调("存uid", {"uin": uin, "uid": uid})
    return _好({"done": True})


# ================================================================ 注册（OneBot 标准名 + 别名）
动作表 = {
    "get_friend_list": 取好友列表,
    "oidb_fetch_friend_list_page": 取好友列表,
    "get_group_list": 取群列表,
    "oidb_fetch_group_list": 取群列表,
    "get_group_info": 取群信息,
    "get_group_member_list": 取群成员列表,
    "get_group_member_info": 取群成员信息,
    "get_msg_cache": 取本地消息缓存,
    "get_local_msg_history": 取本地消息缓存,
    "get_uid_map": 取uid映射,
    "get_group_msg_history": 取群历史,
    "get_msg": 取单条消息,
    "mark_msg_as_read": 标记已读,
    "get_at_all_remain": 艾特全体剩余,
    "get_group_at_all_remain": 艾特全体剩余,
    "oidb_get_at_all_remain": 艾特全体剩余,
    "oidb_dump": 原始转储,
    "get_db_key": 取库密钥,
    "q_raw_dbkey": 取库密钥,
    "translate_en2zh": 英翻中,
    "en2zh": 英翻中,
    "get_online_clients": 在线设备,
    "get_private_msg_history": 取私聊历史,
    "get_friend_msg_history": 取私聊历史,
    "oidb_fetch_download_rkeys": 下载rkey,
    "get_forward_msg": 取合并转发,
    "get_group_member_list_raw": 取群成员列表原始,
    "get_group_admin_permissions": 取管理权限,
    "oidb_get_admin_permissions": 取管理权限,
    "oidb_fetch_robot_uin_ranges": 机器人号段,
    "oidb_fetch_ai_voice_list": AI语音列表,
    "oidb_fetch_ai_voice": AI语音合成,
    "q_raw_forward": 取合并转发,
    "查uin": 查uin,
    "查uid": 查uid,
    "存uid": 存uid,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
