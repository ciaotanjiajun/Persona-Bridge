#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""group_ext.py —— QQ 群管剩余域（Python 常变层）。

对照 Rust actions/group_ext.rs。分两类：
- **OIDB 直连**：精华(0xeac)、签到(0xeb7_1)、群申请列表(0x10c0_1)、群申请处理(0x10c8_1)、群扩展(0xef0_1)
- **网页 CGI**：群公告(web.qun.qq.com announce)、精华列表(qun.qq.com group_digest)、
  群荣誉(qun.qq.com interactive/honorlist)、今日签到名单(qun.qq.com v2/signin/trpc)

造包/解包在 Python（本文件 + 造.py / 解树.py）；发包/网页传输走 Rust 原语。
"""

import datetime
import json
import time

import 造
from 解树 import 树


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


_WEB_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


# ================================================================ 精华（0xeac）
def _精华定位(原, params):
    """从参数拿 (群号, 序号, 随机)。优先 message_id（本地索引里有 序号+随机）。"""
    群号 = params.get("group_id") or 0
    序号 = params.get("sequence") or params.get("message_seq") or 0
    随机 = params.get("random") or 0
    mid = params.get("message_id")
    if mid:
        记 = 原.调("查索引", {"mid": mid}) or {}
        群号 = 群号 or 记.get("群号") or 0
        序号 = 序号 or 记.get("序号") or 0
        随机 = 随机 or 记.get("随机") or 0
    if not 群号 or not 序号:
        raise ValueError("缺 group_id / sequence（或给一条本地索引里有的 message_id）")
    return 群号, 序号, 随机


def _发精华(原, 子命令, 群号, 序号, 随机):
    体 = 造.拼(造.变长(1, 群号), 造.变长(2, 序号), 造.变长(3, 随机))
    包 = 造.构造Oidb(0xeac, 子命令, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return r.get("业务码", 0)


def 设群精华(原, params):
    """set_essence_msg —— 0xeac_1。"""
    try:
        群号, 序号, 随机 = _精华定位(原, params)
    except ValueError as e:
        return _错(1400, str(e))
    try:
        码 = _发精华(原, 1, 群号, 序号, 随机)
    except RuntimeError as e:
        return _错(1500, "0xeac_1 无应答：%s" % e)
    if 码 == 0:
        return _好({"group_id": 群号, "sequence": 序号, "random": 随机})
    return _错(码, "设精华被拒（业务码=%s）" % 码, {"group_id": 群号, "sequence": 序号, "random": 随机})


def 撤群精华(原, params):
    """delete_essence_msg —— 0xeac_2。"""
    try:
        群号, 序号, 随机 = _精华定位(原, params)
    except ValueError as e:
        return _错(1400, str(e))
    try:
        码 = _发精华(原, 2, 群号, 序号, 随机)
    except RuntimeError as e:
        return _错(1500, "0xeac_2 无应答：%s" % e)
    if 码 == 0:
        return _好({"group_id": 群号, "sequence": 序号})
    return _错(码, "撤精华被拒（业务码=%s）" % 码)


# ================================================================ 网页 CGI 帮手
def _换罐(原, 域名="qun.qq.com"):
    g = 原.调("换cookie罐", {"域名": 域名}) or {}
    罐 = g.get("罐")
    return 罐, (g.get("串") or ""), g.get("调试") or {}


def 群精华列表(原, params):
    """get_essence_msg_list —— 走 qun.qq.com group_digest（不是 0xeac_0）。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    罐, 串, 调试 = _换罐(原, "qun.qq.com")
    if not 罐:
        return _错(1404, "拿不到 qun.qq.com 的 cookie（%s）" % (调试.get("_原文") or "p_skey 都没有"))
    令牌 = 原.调("算令牌", {"skey": 罐.get("p_skey") or 罐.get("skey") or ""})
    起 = params.get("page_start", params.get("start", 0)) or 0
    限 = params.get("page_limit", params.get("count", 50)) or 50
    址 = ("https://qun.qq.com/cgi-bin/group_digest/digest_list?bkn=%s&"
          "page_start=%s&page_limit=%s&group_code=%s" % (令牌, 起, 限, 群号))
    r = 原.调("取网页", {"址": 址, "头": {"Cookie": 串, "User-Agent": _WEB_UA}, "超时": 15})
    if r.get("码") != 200:
        return _错(1500, "群精华接口 HTTP %s：%s" % (r.get("码"), str(r.get("数据"))[:200]))
    数据 = r.get("数据") or {}
    if (数据.get("retcode") or 0) != 0:
        return _错(数据.get("retcode") or 1, "群精华被拒：%s" % (数据.get("retmsg") or 数据.get("retcode")), {"原始": 数据})
    内 = 数据.get("data") or {}
    条们 = []
    for 条 in (内.get("msg_list") or []):
        段们 = []
        for 段 in (条.get("msg_content") or []):
            if 段.get("text"):
                段们.append(段["text"])
            elif 段.get("image_url"):
                段们.append("[图片]")
            elif 段.get("file_name"):
                段们.append("[文件:%s]" % 段["file_name"])
            elif 段.get("share_title"):
                段们.append("[分享:%s]" % 段["share_title"])
        条们.append({
            "group_id": 条.get("group_code") or 群号,
            "message_seq": 条.get("msg_seq") or 0,
            "random": 条.get("msg_random") or 0,
            "sender_id": 条.get("sender_uin") or 0,
            "sender_name": 条.get("sender_nick") or "",
            "operator_id": 条.get("add_digest_uin") or 0,
            "operator_name": 条.get("add_digest_nick") or "",
            "time": 条.get("sender_time") or 0,
            "digest_time": 条.get("add_digest_time") or 0,
            "content": "".join(段们),
            "can_be_removed": bool(条.get("can_be_removed") or False),
            "片段": 条.get("msg_content") or [],
        })
    return _好({
        "messages": 条们,
        "is_end": bool(内.get("is_end") or False),
        "total": 内.get("total_count") or len(条们),
    })


# ================================================================ 群签到（0xeb7_1）
def 群签到(原, params):
    """send_group_sign —— 0xeb7_1。uin/群号编码成**字符串**，不是 varint。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    自号 = 原.调("取自己账号") or ""
    版本 = params.get("version") or "9.0.90"
    内 = 造.拼(
        造.字节段(1, 数据=str(自号).encode()),
        造.字节段(2, 数据=str(群号).encode()),
        造.字节段(3, 数据=str(版本).encode()),
    )
    体 = 造.字节段(2, 数据=内)
    包 = 造.构造Oidb(0xeb7, 1, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    码 = r.get("业务码", 0)
    if 码 == 0:
        return _好({"group_id": 群号})
    return _错(码, "群签到被拒（业务码=%s）" % 码, {"group_id": 群号})


# ================================================================ 群禁言名单（成员派生）
def 群禁言名单(原, params):
    """get_group_shut_list —— 成员列表派生（无独立 cmd），过滤 shut_up_timestamp。"""
    import query  # 复用已翻的 取群成员列表
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    出 = query.取群成员列表(原, {"group_id": 群号})
    if 出.get("status") != "ok":
        return 出
    现在 = int(time.time())
    名单 = []
    for m in (出.get("data") or []):
        到期 = m.get("shut_up_timestamp") or 0
        if 到期 > 现在:
            名单.append({
                "user_id": m.get("user_id") or 0,
                "nickname": m.get("nickname") or m.get("card") or "",
                "shut_up_time": 到期,
            })
    r = _好(名单)
    r["message"] = "共 %d 人禁言中" % len(名单)
    return r


# ================================================================ 群申请（0x10c0 / 0x10c8）
def 群申请列表(原, params):
    """get_group_system_msg —— 0x10c0_1 FetchGroupRequests。"""
    条数 = params.get("count") or 50
    游标 = params.get("cursor") or 0
    体 = [造.变长(1, 条数)]
    if 游标:
        体.append(造.变长(2, 游标))
    包 = 造.构造Oidb(0x10c0, 1, 造.拼(*体), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        根 = 造.解包(r.get("正文_hex", ""))
        return _好(_线转字典(根))
    return _错(r.get("业务码", 1), "群申请列表被拒：%s" % r.get("文案"))


def 群申请处理(原, params):
    """set_group_add_request —— 0x10c8_1 SetGroupNotification。"""
    群号 = params.get("group_id") or 0
    序号 = params.get("sequence") or 0
    同意 = bool(params.get("approve") or False)
    类型 = params.get("type") or 1
    理由 = params.get("reason") or ""
    if not 群号 or not 序号:
        return _错(1400, "缺 group_id / sequence")
    内 = 造.拼(造.变长(1, 序号), 造.变长(2, 类型), 造.变长(3, 群号), 造.字节段(4, 文本=理由))
    体 = 造.拼(造.变长(1, 1 if 同意 else 2), 造.字节段(2, 数据=内))
    包 = 造.构造Oidb(0x10c8, 1, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"done": True, "approve": 同意})
    return _错(r.get("业务码", 1), "群申请处理被拒：%s" % r.get("文案"))


def _线转字典(根):
    """线消息 → 轻量 dict（Rust 的 oidb::线消息转字典）。这里给结构化字段，够群申请用。"""
    if isinstance(根, str):
        根 = 造.解包(根)
    return {"原始_hex": getattr(根, "原始hex", "") or ""} if not hasattr(根, "全部字段") else {
        "字段数": len(根.全部字段())
    }


# ================================================================ 网页公告（web.qun.qq.com announce）
def _群网页(原, 路径, 表单, 来源):
    罐, 串, 调试 = _换罐(原, "qun.qq.com")
    if not 罐:
        raise RuntimeError("拿不到 qun.qq.com 的 cookie（%s）" % 调试.get("_原文", "p_skey 都没有"))
    体bkn = 原.调("算令牌", {"skey": 罐.get("skey") or ""})
    址bkn = 原.调("算令牌", {"skey": 罐.get("p_skey") or 罐.get("skey") or ""})
    表 = dict(表单)
    表["bkn"] = 体bkn
    址 = "https://web.qun.qq.com/cgi-bin/announce/%s?bkn=%s" % (路径, 址bkn)
    r = 原.调("取网页", {
        "址": 址, "体": json.dumps(表, ensure_ascii=False),
        "头": {"Cookie": 串, "Content-Type": "application/x-www-form-urlencoded",
               "Referer": 来源, "User-Agent": _WEB_UA},
        "超时": 15,
    })
    if r.get("码") != 200:
        raise RuntimeError("群公告接口 HTTP %s：%s" % (r.get("码"), str(r.get("数据"))[:200]))
    return r.get("数据") or {}


_公告来源 = "https://web.qun.qq.com/mannounce/index.html?_wv=1031&_bid=148"


def 取群公告(原, params):
    """get_group_notice。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    表单 = {
        "qid": 群号, "ft": 23,
        "s": params.get("start", -1) if params.get("start") is not None else -1,
        "n": params.get("count", 20) or 20,
        "i": 1, "ni": 1,
    }
    try:
        数据 = _群网页(原, "list_announce", 表单, _公告来源)
    except RuntimeError as e:
        return _错(1500, str(e))
    if (数据.get("ec") or 0) != 0:
        return _错(数据.get("ec") or 1, "群公告被拒：%s" % (数据.get("em") or 数据.get("ec")), {"原始": 数据})
    条们 = []
    for 条 in (数据.get("notice") or 数据.get("notices") or []):
        条们.append({
            "id": str(条.get("fid") or 条.get("id") or ""),
            "text": 条.get("msg") or 条.get("text") or "",
            "time": 条.get("t") or 条.get("time") or 条.get("pubt") or 0,
            "pinned": bool(条.get("pinned") or 条.get("pin") or 0),
            "sender": 条.get("u") or 条.get("sender") or "",
        })
    return _好({"notices": 条们})


def 发群公告(原, params):
    """send_group_notice。"""
    群号 = params.get("group_id") or 0
    正文 = params.get("content") or params.get("text") or ""
    if not 群号 or not 正文:
        return _错(1400, "缺 group_id / content")
    设置 = json.dumps({"is_show_edit_card": 0, "tip_window_type": 1, "confirm_required": 0})
    表单 = {
        "qid": 群号, "text": 正文,
        "pinned": params.get("pinned") or 0,
        "type": params.get("type") or 1,
        "settings": 设置,
    }
    路径 = "add_qun_instruction" if params.get("to_new_members") else "add_qun_notice"
    try:
        数据 = _群网页(原, 路径, 表单, _公告来源)
    except RuntimeError as e:
        return _错(1500, str(e))
    if (数据.get("ec") or 0) != 0:
        return _错(数据.get("ec") or 1, "群公告被拒：%s" % 数据.get("em"))
    return _好({"notice_id": str(数据.get("fid") or "")})


def 删群公告(原, params):
    """delete_group_notice（要 fid）。"""
    群号 = params.get("group_id") or 0
    fid = params.get("notice_id") or params.get("fid") or ""
    if not 群号 or not fid:
        return _错(1400, "缺 group_id / notice_id")
    try:
        数据 = _群网页(原, "del_feed", {"qid": 群号, "fid": fid}, _公告来源)
    except RuntimeError as e:
        return _错(1500, str(e))
    if (数据.get("ec") or 0) != 0:
        return _错(数据.get("ec") or 1, "删公告被拒：%s" % 数据.get("em"))
    return _好({"原始": 数据})


# ================================================================ 群扩展信息（0xef0_1）
def 群扩展信息(原, params):
    """oidb_fetch_group_ext_info —— 0xef0_1（uinForm → 保留位=1）。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    过滤 = 造.拼(造.变长(1, 1), 造.变长(2, 1))
    体 = 造.拼(造.变长(1, 群号), 造.字节段(2, 数据=过滤))
    包 = 造.构造Oidb(0xef0, 1, 体, 1)  # 保留位=1
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "群扩展信息被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    条目 = []
    for f in 根.全部字段():
        if f.get("字段号") != 1:
            continue
        条 = 造.解包(f.get("值") or "") if isinstance(f.get("值"), str) else None
        if 条 is None:
            continue
        扩展 = 条.取子(3)
        条目.append({
            "group_id": 条.取varint(1) or 0,
            "result_code": 条.取varint(2) or 0,
            "robot_member_switch": 扩展.取varint(1) or 0 if 扩展 else 0,
            "robot_member_examine": 扩展.取varint(2) or 0 if 扩展 else 0,
        })
    return _好(条目)


# ================================================================ 改群头像（highway 上传）
def 改群头像(原, params):
    """set_group_portrait —— highway 分块上传（命令号 3000）。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    路 = params.get("file") or params.get("path") or params.get("image") or ""
    if not 路:
        return _错(1400, "缺 file")
    import highway
    try:
        数据 = highway._readfile(路)
    except Exception as e:                                        # noqa: BLE001
        return _错(1404, "读不到图片：%s" % e)
    ok, 结果 = highway.分片上传(原, 数据, 3000)   # cmdId=3000 群头像
    if not ok:
        return _错(1500, "上传群头像失败：%s" % 结果)
    return _好({"uploaded": True, "群号": 群号, "字节": 结果.get("字节")})


# ================================================================ 群荣誉（网页 __INITIAL_STATE__）
def _regex提取(文, 起, 止):
    i = 文.find(起)
    if i < 0:
        return None
    i += len(起)
    j = 文.find(止, i)
    if j < 0:
        return None
    return 文[i:j]


def 取群荣誉(原, params):
    """get_group_honor_info —— qun.qq.com interactive/honorlist，正则掏 __INITIAL_STATE__。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    类型 = (params.get("type") or "all").strip().lower()
    想要 = {"talkative": [1], "performer": [2], "legend": [3], "emotion": [6]}.get(类型, [1, 2, 3, 6])
    罐, 串, 调试 = _换罐(原, "qun.qq.com")
    if not 罐:
        return _错(1403, "拿不到 qun.qq.com 的 cookie：%s" % 调试)
    头 = {"Cookie": 串, "User-Agent": _WEB_UA, "Referer": "https://qun.qq.com/"}

    def 拉(类型号):
        址 = "https://qun.qq.com/interactive/honorlist?gc=%s&type=%s" % (群号, 类型号)
        r = 原.调("取网页", {"址": 址, "头": 头, "超时": 15, "原文": True})
        文 = r.get("原文") or ""
        if not 文:
            return None, "HTTP 请求失败"
        js = _regex提取(文, "window.__INITIAL_STATE__=", ";")
        if js is None:
            return None, "页面里没找到 __INITIAL_STATE__（可能被风控）"
        try:
            raw = json.loads(js.strip())
        except Exception as e:  # noqa: BLE001
            return None, "__INITIAL_STATE__ 不是 JSON：%s" % e
        列 = raw.get("talkativeList") if 类型号 == 1 else raw.get("actorList")
        return (列 or []), ""

    结果 = {"group_id": 群号, "current_talkative": None,
            "talkative_list": [], "performer_list": [], "legend_list": [],
            "emotion_list": [], "strong_newbie_list": []}
    错们 = []
    for 号 in 想要:
        列, 错 = 拉(号)
        if 错:
            错们.append("type=%s: %s" % (号, 错))
            continue
        条们 = [{"user_id": i.get("uin") or 0, "nickname": i.get("name") or "",
                 "avatar": i.get("avatar") or "", "description": i.get("desc") or ""}
                for i in (列 or [])]
        if 号 == 1:
            if 条们:
                结果["current_talkative"] = 条们[0]
            结果["talkative_list"] = 条们
        elif 号 == 2:
            结果["performer_list"] = 条们
        elif 号 == 3:
            结果["legend_list"] = 条们
        elif 号 == 6:
            结果["emotion_list"] = 条们
    全空 = all(not 结果[k] for k in ("talkative_list", "performer_list", "legend_list", "emotion_list"))
    if 错们 and 全空:
        return _错(1500, "群荣誉全部拉取失败：%s" % "; ".join(错们))
    return _好(结果)


# ================================================================ 今日签到名单（网页 trpc）
def 群今日签到名单(原, params):
    """get_group_signed_list —— qun.qq.com v2/signin/trpc/GetDaySignedList。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    自己 = 原.调("取自己账号") or ""
    if not 自己:
        return _错(1400, "还不知道自己的账号")
    日 = (params.get("date") or "").strip()
    if not 日:
        日 = datetime.datetime.now().strftime("%Y%m%d")
    罐, 串, 调试 = _换罐(原, "qun.qq.com")
    if not 罐:
        return _错(1500, "拿不到 qun.qq.com 的 cookie（%s）" % 调试)
    gtk = 原.调("算令牌", {"skey": 罐.get("p_skey") or 罐.get("skey") or ""})
    头 = {"Cookie": 串, "Content-Type": "application/json", "User-Agent": _WEB_UA}
    载荷 = {"dayYmd": 日, "offset": 0, "limit": 100, "uid": 自己, "groupId": str(群号)}
    址 = "https://qun.qq.com/v2/signin/trpc/GetDaySignedList?g_tk=%s" % gtk
    r = 原.调("取网页", {"址": 址, "体": json.dumps(载荷, ensure_ascii=False), "头": 头, "超时": 15})
    if r.get("码") != 200:
        return _错(1500, "qun.qq.com 签到 HTTP %s：%s" % (r.get("码"), r.get("数据")))
    数据 = r.get("数据") or {}
    if not ((数据.get("response") or {}).get("page")):
        return _错(1500, "签到接口回包里没有 response.page（凭据失效？）", 数据)
    条们 = ((数据.get("response") or {}).get("data") or {}).get("infos") or []
    名单 = [{"user_id": 条.get("uin") or 0, "nick": 条.get("nick") or "",
             "time": 条.get("time") or 0, "rank": 条.get("rank") or 0} for 条 in 条们]
    r2 = _好(名单)
    r2["message"] = "共 %d 人签到" % len(名单)
    return r2


# ================================================================ 注册
动作表 = {
    "set_essence_msg": 设群精华,
    "delete_essence_msg": 撤群精华,
    "get_essence_msg_list": 群精华列表,
    "q_essence_list": 群精华列表,
    "send_group_sign": 群签到,
    "set_group_sign": 群签到,
    "oidb_send_group_sign": 群签到,
    "get_group_shut_list": 群禁言名单,
    "get_group_system_msg": 群申请列表,
    "set_group_add_request": 群申请处理,
    "get_group_notice": 取群公告,
    "send_group_notice": 发群公告,
    "delete_group_notice": 删群公告,
    "oidb_fetch_group_ext_info": 群扩展信息,
    "set_group_portrait": 改群头像,
    "get_group_honor_info": 取群荣誉,
    "oidb_get_group_honor_info": 取群荣誉,
    "get_group_signed_list": 群今日签到名单,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
