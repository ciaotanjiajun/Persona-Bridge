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
    """get_group_system_msg —— 0x10C0 FetchGroupRequests（对照 NRM contacts/fetch-group-requests.ts）。

    NRM 要点：
      · subCommand：main=1，filtered=2（两箱都要查）
      · 请求体 OidbGroupRequestList{ count:1, field2(cursor):2 }
      · 两种响应 shape 共用一个函数解：用户字段 #1 可能是 uint32(uin) 也可能是 string(uid)
        —— 按实际 wire type 判，别硬编码（硬编码会静默丢一半标识）
      · 条目：1 sequence, 2 eventType(审批时原样回填), 3 state(1=pending),
              4 group{1 groupUin,2 groupName}, 5 target, 6 invitor, 10 comment, 14 operateTransInfo
    """
    条数 = params.get("count") or 50
    游标 = params.get("cursor") or 0
    只要待处理 = bool(params.get("只pending", True))
    sub = int(params.get("subCommand") or 0)
    if not sub:
        sub = 2 if params.get("filtered") else 1
    保留 = params.get("保留")
    if 保留 is None:
        保留 = 1 if params.get("uinForm", True) else 0     # NRM native 路径 = UIN-form

    体 = [造.变长(1, 条数)]
    if 游标:
        体.append(造.变长(2, 游标))
    包 = 造.构造Oidb(0x10c0, sub, 造.拼(*体), 保留)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "群申请列表被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))

    def _读人(子):
        """{1 可能是 uint32(uin) 或 string(uid), 2 name} → (uin, uid, name)。"""
        if not 子:
            return 0, "", ""
        名 = 子.取string(2) or ""
        u = 子.取varint(1)
        if u is None:
            return 0, (子.取string(1) or ""), 名
        return int(u or 0), "", 名

    转 = []
    for f in 根.全部字段():
        if f.get("字段号") != 1 or f.get("类型") not in ("bytes", "msg"):
            continue
        条 = 造.解包(f.get("值") or "")
        if not 条:
            continue
        列表类型 = 条.取varint(2) or 0
        状态 = 条.取varint(3)
        群 = 条.取子(4)
        目标uin, 目标uid, 目标名 = _读人(条.取子(5))
        邀uin, 邀uid, 邀名 = _读人(条.取子(6))
        # 0x10C0 wire eventType：1=别人申请进群(add)，2/10/22=自己被邀请(invite)
        # 注意：审批(0x10C8)要回填**同一个 wire 值**，这里不做任何转换
        if 列表类型 == 1:
            子类型 = "add"
        elif 列表类型 in (2, 10, 22):
            子类型 = "invite"
        else:
            子类型 = ""
        if 只要待处理 and 状态 is not None and int(状态) != 1:
            continue
        # uid→uin 补齐（机器侧习惯 user_id 是 uin）
        if 目标uid.startswith("u_") and not 目标uin:
            try:
                u = 原.调("查uin", {"uid": 目标uid})
                if u:
                    目标uin = int(u.get("uin") if isinstance(u, dict) else u) or 0
            except Exception:
                pass
        转.append({
            "sequence": 条.取varint(1) or 0,
            "event_type": 列表类型,
            "state": 状态,
            "filtered": (sub == 2),
            "sub_type": 子类型,
            "group_id": (群.取varint(1) if 群 else 0) or 0,
            "group_name": (群.取string(2) if 群 else "") or "",
            "user_id": 目标uin or None,
            "uid": 目标uid,
            "nickname": 目标名,
            "invitor_id": 邀uin or None,
            "invitor_uid": 邀uid,
            "invitor_nickname": 邀名,
            "comment": 条.取string(10) or "",
            "operate_trans_info": 条.取bytes_hex(14) or "",
        })
    return _好(转)


def 群申请处理(原, params):
    """set_group_add_request —— OIDB 0x10C8 SetAddRequest（对照 NRM set-add-request.ts）。

    NRM 要点（三条都属于"漏了就必失败"）：
      · envelope 是 **uinForm**（reserved=1）
      · body 的 operateTransInfo 在 **字段号 7**（不是 5）
      · eventType **原样回填**列表里的 wire 值（10 就是 10，不要映射成 2）
      · message 必写，空串会被拒；空理由用单个空格
      · subCommand：main=1，filtered=2

    缺 sequence 时（87/525 推送上来的 legacy flag `invite:{群号}:{邀请人uid}`）：
      照 NRM request-actions.ts 的 legacy 分支，去 **UID 型 0x10C0 收件箱**
      （主箱 + 过滤箱都查）按 群号 + state=1 + 类型 + 邀请人/被邀人 uid 匹配，
      取那条的 sequence / eventType / filtered / operateTransInfo 再发 0x10C8。
    """
    flag = params.get("flag") or ""
    群号 = int(params.get("group_id") or 0)
    序号 = int(params.get("sequence") or 0)
    事件类型 = params.get("event_type")
    if 事件类型 is None:
        事件类型 = params.get("type")
    事件类型 = int(事件类型 or 0)
    过滤 = bool(params.get("filtered"))
    凭证 = params.get("operate_trans_info") or params.get("operateTransInfo") or ""
    目标uid = ""
    类型名 = ""

    # ---- 解 flag ----
    if isinstance(flag, str) and ":" in flag:
        parts = flag.split(":")
        if parts[0] in ("invite", "add"):
            # invite:{群号}:{邀请人uid}  /  add:{群号}:{被邀人uid}
            类型名 = parts[0]
            try:
                if not 群号:
                    群号 = int(parts[1])
            except Exception:
                pass
            if len(parts) >= 3:
                目标uid = parts[2] or ""
        elif parts[0] == "slreq" and len(parts) >= 5:
            # slreq:1:{sequence}:{群号}:{eventType}:{filtered}
            try:
                序号 = 序号 or int(parts[2])
                群号 = 群号 or int(parts[3])
                事件类型 = 事件类型 or int(parts[4])
                if len(parts) >= 6:
                    过滤 = 过滤 or bool(int(parts[5]))
            except Exception:
                pass

    同意 = bool(params.get("approve") or False)

    # ---- 第一优先：私聊邀请卡片的 msgseq（NRM 主路径；已落盘，重启不丢）----
    if not 序号:
        try:
            序号 = int(原.调("取邀请卡片序号", {"群号": 群号}) or 0)
        except Exception:
            序号 = 0
        if 序号:
            事件类型 = 事件类型 or 2          # 卡片路径：NRM 固定 eventType=2
            过滤 = False

    # ---- 兜底：UID 型 0x10C0 收件箱（NRM legacy 分支；真实环境常为空）----
    if not 序号:
        找到 = _找待处理请求(原, 群号, 目标uid, 类型名)
        if 找到:
            序号 = int(找到.get("sequence") or 0)
            if not 事件类型:
                事件类型 = int(找到.get("event_type") or 0)
            过滤 = bool(找到.get("filtered"))
            凭证 = 凭证 or (找到.get("operate_trans_info") or "")

    if not 群号:
        return _错(1400, "缺 group_id（flag=%s 没解析出群号）" % flag)
    if not 序号:
        return _错(1401, "缺审批 sequence（该群不在 0x10C0 收件箱，且没有邀请卡片 msgseq）")
    if not 事件类型:
        事件类型 = 1 if 类型名 == "add" else 2

    理由 = params.get("reason") or " "

    # ---- OidbGroupRequestBody{ 1 sequence, 2 eventType, 3 groupUin, 4 message, 7 operateTransInfo } ----
    内 = 造.拼(
        造.变长(1, 序号),
        造.变长(2, 事件类型),
        造.变长(3, 群号),
        造.字节段(4, 文本=理由),
    )
    if 凭证:
        try:
            if isinstance(凭证, (bytes, bytearray)):
                凭证字节 = bytes(凭证)
            else:
                凭证字节 = bytes.fromhex(str(凭证))
            if 凭证字节:
                内 += 造.字节段(7, 数据=凭证字节)      # ← NRM: operateTransInfo = 字段号 7
        except Exception:
            pass

    # OidbGroupRequestAction{ 1 accept(1=同意,2=拒绝), 2 body }
    体 = 造.拼(造.变长(1, 1 if 同意 else 2), 造.字节段(2, 数据=内))
    包 = 造.构造Oidb(0x10c8, 2 if 过滤 else 1, 体, 1)      # ← uinForm = 1
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        if flag:
            try:
                原.调("清请求", {"flag": str(flag), "状态": "approved" if 同意 else "rejected"})
            except Exception:
                pass
        try:
            原.调("清邀请卡片", {"群号": 群号})     # 已用过，避免陈旧 seq 被复用
        except Exception:
            pass
        return _好({"done": True, "approve": 同意, "sequence": 序号,
                    "event_type": 事件类型, "filtered": 过滤})
    return _错(r.get("业务码", 1), "群申请处理被拒：%s" % r.get("文案"))


def _找待处理请求(原, 群号, 目标uid, 类型名):
    """UID 型 0x10C0 收件箱（主箱 + 过滤箱）里按 NRM 条件捞那一条。

    匹配：group_id 相同、state=1(pending)、sub_type 相同，且
      invite → invitor_uid 对上；add → target uid 对上。
    """
    for filtered in (False, True):
        try:
            列 = 群申请列表(原, {"count": 100, "subCommand": 2 if filtered else 1,
                                "保留": 0, "只pending": True})
        except Exception:
            continue
        for 条 in (列.get("data") or []):
            if int(条.get("group_id") or 0) != int(群号):
                continue
            if 类型名 and (条.get("sub_type") or "") != 类型名:
                continue
            if 类型名 == "invite":
                对方 = 条.get("invitor_uid") or ""
            else:
                对方 = 条.get("uid") or ""
            if 目标uid and 对方 and 对方 != 目标uid:
                continue
            条["filtered"] = filtered
            return 条
    return None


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
