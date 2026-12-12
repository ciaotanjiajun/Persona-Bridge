#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解树.py —— 在「解包」原语回的 protobuf JSON 树上按字段号取值。

Rust 的「解包」原语把 protobuf 字节解成：
    {"字段们":[{"字段号":N,"类型":"varint|fixed32|fixed64|string|bytes|msg","值":...}, ...]}
    · varint/fixed → 数字
    · string       → 文本
    · bytes        → hex 字符串（没当嵌套解成功时）
    · msg          → 嵌套的同一棵树（解包已递归解一层）

本文件提供 线消息 那套便捷取法（取字段/取varint/取bytes/取string）的 Python 版，
让动作层在 Python 里逐字段抠数据（用户定：解析留 Python）。
"""

import binascii


def _读varint(buf, i):
    出 = 0
    移 = 0
    while i < len(buf):
        b = buf[i]
        i += 1
        出 |= (b & 0x7F) << 移
        if b & 0x80 == 0:
            return 出, i
        移 += 7
        if 移 >= 64:
            break
    raise ValueError("varint 截断")


def _解一层(buf):
    """解一层 protobuf → {"字段们":[...]}；不合法回 None（调用方退 hex/None）。

    嵌套的 length-delimited **不再递归**（只一层），里头保持 bytes(hex)，
    谁要再深就再 取子 一次（惰性）。跟 Rust 线消息到json 的一层语义一致。
    """
    项们 = []
    i = 0
    while i < len(buf):
        try:
            键, i = _读varint(buf, i)
        except Exception:                                    # noqa: BLE001
            return None
        号 = 键 >> 3
        型 = 键 & 7
        if 号 == 0:
            return None
        if 型 == 0:
            v, i = _读varint(buf, i)
            项们.append({"字段号": 号, "类型": "varint", "值": v})
        elif 型 == 1:
            if i + 8 > len(buf):
                return None
            v = int.from_bytes(buf[i:i + 8], "little")
            i += 8
            项们.append({"字段号": 号, "类型": "fixed64", "值": v})
        elif 型 == 5:
            if i + 4 > len(buf):
                return None
            v = int.from_bytes(buf[i:i + 4], "little")
            i += 4
            项们.append({"字段号": 号, "类型": "fixed32", "值": v})
        elif 型 == 2:
            长, i = _读varint(buf, i)
            if i + 长 > len(buf):
                return None
            b = buf[i:i + 长]
            i += 长
            项们.append({"字段号": 号, "类型": "bytes", "值": b.hex()})
        else:
            return None
    return {"字段们": 项们} if 项们 else None


def _成子(f):
    """字段 dict → 子树；msg 直接包，bytes 试解一层，其它/解不开回 None。"""
    if not f:
        return None
    t = f.get("类型")
    if t == "msg":
        return 树(f.get("值"))
    if t == "bytes":
        try:
            内 = _解一层(binascii.unhexlify(f.get("值") or ""))
        except Exception:                                    # noqa: BLE001
            内 = None
        return 树(内) if 内 else None
    return None


class 树:
    """一个 protobuf 消息的 JSON 树视图。"""

    def __init__(self, 数据):
        self.字段们 = (数据 or {}).get("字段们") or []

    def 取字段(self, 号):
        for f in self.字段们:
            if f.get("字段号") == 号:
                return f
        return None

    def 全部字段(self):
        return self.字段们

    def 取varint(self, 号):
        f = self.取字段(号)
        if f and f.get("类型") in ("varint", "fixed32", "fixed64"):
            return int(f.get("值") or 0)
        return None

    def 取string(self, 号):
        f = self.取字段(号)
        if not f:
            return None
        if f.get("类型") == "string":
            return f.get("值")
        if f.get("类型") == "bytes":
            try:
                return binascii.unhexlify(f.get("值") or "").decode("utf-8", "replace")
            except Exception:                                    # noqa: BLE001
                return None
        return None

    def 取bytes_hex(self, 号):
        """取 bytes 字段的 hex（没被当嵌套解时）。"""
        f = self.取字段(号)
        if f and f.get("类型") == "bytes":
            return f.get("值") or ""
        return None

    def 取子(self, 号):
        """取嵌套消息字段 → 新的 树。

        两种来源都认：解包给 "msg"（已解好的字段们），
        或 造.解树 给 "bytes"（hex）——后者这里惰性解一层，别让调用方分家。
        """
        f = self.取字段(号)
        return _成子(f)

    def 重复(self, 号):
        """取 repeated 字段的所有出现（同字段号多条）→ [树 或 值]。"""
        出 = []
        for f in self.字段们:
            if f.get("字段号") == 号:
                x = _成子(f)
                if x is not None:
                    出.append(x)
                elif f.get("类型") not in ("msg", "bytes"):
                    出.append(f.get("值"))
                else:
                    出.append(f.get("值"))  # bytes 解不开就退 hex 串
        return 出


def 解(hex_或_树):
    """从 hex 串（解包原语的 正文_hex）或已是树的 dict 建 视图。"""
    if isinstance(hex_或_树, dict):
        return 树(hex_或_树)
    return 树({"字段们": []})  # 兜底：真要解 hex 得先走「解包」原语


# ---------------------------------------------------------------- 消息解析
# 从 Rust msgparse.rs 翻来（用户定：解析留 Python）。字段号注释是真机实测对出来的，别乱动。
# 本层只吃「解包」原语回的 JSON 树（字段们/字段号/类型/值），不碰 protobuf 编码。

def _无符(m, 号):
    return m.取varint(号) or 0


def _字节(m, 号):
    f = m.取字段(号)
    if not f:
        return None
    t = f.get("类型")
    if t == "bytes":
        return binascii.unhexlify(f.get("值") or "")
    if t == "string":
        return (f.get("值") or "").encode("utf-8", "replace")
    return None


def _串(m, 号):
    b = _字节(m, 号)
    return b.decode("utf-8", "replace") if b is not None else None


def _子(m, 号):
    """按字段号取嵌套消息 → 树；不是消息或解不开就 None。"""
    return m.取子(号)


def _走(m, 号列):
    cur = m
    for 号 in 号列:
        cur = _子(cur, 号)
        if cur is None:
            return None
    return cur


def _路串(m, 号列):
    if not 号列:
        return None
    父 = _走(m, 号列[:-1]) if len(号列) > 1 else m
    return _串(父, 号列[-1]) if 父 is not None else None


def _路数(m, 号列):
    if not 号列:
        return 0
    父 = _走(m, 号列[:-1]) if len(号列) > 1 else m
    return _无符(父, 号列[-1]) if 父 is not None else 0


class rkey缓存:
    """图片 CDN 直链要 &rkey=，缺了就打不开。换到的 rkey 存这里兜底。"""

    _表 = {}

    @classmethod
    def 设(cls, 表):
        cls._表 = {}
        for k, v in (表 or {}).items():
            if v:
                cls._表[int(k)] = str(v)

    @classmethod
    def 取(cls):
        for 键 in (20, 10, 2):
            v = cls._表.get(键)
            if v:
                return v
        return ""


def 解图片(体树):
    """图片元素 → {类型:图片, url, ...}。域名/路径都解不出就 None，不硬拼打不开的链接。"""
    m = 体树 if isinstance(体树, 树) else 树(体树)
    域名 = _路串(m, [2, 1, 2, 3])
    路径 = _路串(m, [2, 1, 2, 1])
    if not 域名 or not 路径 or not 路径.startswith("/download"):
        return None
    rkey = _路串(m, [2, 2, 1, 11, 30]) or rkey缓存.取()
    子类 = _路数(m, [2, 2, 1, 1])
    摘要 = _路串(m, [2, 2, 1, 2]) or ("[动画表情]" if 子类 == 1 else "[图片]")
    return {
        "类型": "图片",
        "url": ("https://%s%s&spec=0%s" % (域名, 路径, rkey)) if rkey else "",
        "文件名": _路串(m, [2, 1, 1, 1, 4]) or "",
        "宽": _路数(m, [2, 1, 1, 1, 6]),
        "高": _路数(m, [2, 1, 1, 1, 7]),
        "大小": _路数(m, [2, 1, 1, 1, 1]),
        "子类": 子类,
        "摘要": 摘要,
    }


def 解ptt(体):
    """RichText.ptt → 语音段 {类型:record, ...}。

    Ptt 字段号（NRM message.ts）：1 fileType · 2 fileId · 3 fileUuid · 4 fileMd5
    5 fileName · 6 fileSize · 10 groupFileKey · 19 time(秒) · 29 format。
    md5 是 16 字节二进制 → hex；fileUuid 当 utf8 解。
    """
    out = {"类型": "record"}
    for f in 体.全部字段():
        号 = f.get("字段号")
        if 号 == 1:
            out["fileType"] = _无符(体, 1)
        elif 号 == 2:
            out["fileId"] = _无符(体, 2)
        elif 号 == 3:
            out["fileUuid"] = _串(体, 3) or ""
        elif 号 == 4:
            b = _字节(体, 4)
            if b is not None:
                out["md5"] = binascii.hexlify(b).decode()
        elif 号 == 5:
            out["fileName"] = _串(体, 5) or ""
        elif 号 == 6:
            out["fileSize"] = _无符(体, 6)
        elif 号 == 10:
            out["groupFileKey"] = _串(体, 10) or ""
        elif 号 == 19:
            out["duration"] = _无符(体, 19)
        elif 号 == 29:
            out["voiceFormat"] = _无符(体, 29)
    if not out.get("md5") and not out.get("fileUuid"):
        return None
    return out


def 成树(数据):
    """字节 / hex 串 / 树 / {"字段们"} → 树（跟 Rust 解一个元素(&[u8]) 同款入口）。"""
    if isinstance(数据, 树):
        return 数据
    if isinstance(数据, dict):
        return 树(数据)
    if isinstance(数据, (bytes, bytearray)):
        return 树(_解一层(bytes(数据)) or {"字段们": []})
    if isinstance(数据, str):
        try:
            b = binascii.unhexlify(数据 or "")
        except Exception:                                    # noqa: BLE001
            b = (数据 or "").encode("utf-8", "replace")
        return 树(_解一层(b) or {"字段们": []})
    return 树({"字段们": []})


def 解一个元素(元素树):
    """Elem → 片段 dict 或 None（该丢的）。"""
    m = 成树(元素树)
    for f in m.全部字段():
        号 = f.get("字段号")
        if f.get("类型") in ("msg", "bytes"):
            内 = _子(m, 号)          # 惰性解一层：msg/bytes 两种契约都认
        elif f.get("类型") == "string":
            内 = None
        else:
            continue
        if 号 == 1:
            # Text{ 1: str, 12: { 3: atType, 4: uin, 9: uid } }
            文 = (_串(内, 1) if 内 else None) or ""
            if not 文 and not 内 and f.get("类型") in ("bytes", "string"):
                b = f.get("值") or ""
                try:
                    文 = binascii.unhexlify(b).decode("utf-8", "replace") if f.get("类型") == "bytes" else str(b)
                except Exception:                                # noqa: BLE001
                    文 = ""
            if 内:
                m12 = _子(内, 12)
                if m12 is not None and _无符(m12, 3) == 2 and _无符(m12, 4) != 0:
                    return {"类型": "at", "qq": _无符(m12, 4),
                            "uid": _串(m12, 9) or "", "名字": 文}
            return {"类型": "文本", "文本": 文}
        if 内 is None:
            continue
        if 号 == 53:
            # commonElem：f1=48=图片
            if _无符(内, 1) == 48:
                图 = 解图片(内)
                if 图:
                    return 图
                f2 = _子(内, 2)
                if f2 is not None:
                    图 = 解图片(f2)
                    if 图:
                        return 图
                return {"类型": "图片", "url": ""}
        elif 号 == 2:
            return {"类型": "表情", "id": _无符(内, 1)}
        elif 号 == 8:
            # customFace（收藏表情）
            b = _字节(内, 13)
            md5 = binascii.hexlify(b).decode() if b is not None else ""
            return {"类型": "自定义表情", "md5": md5,
                    "url": _串(内, 15) or _串(内, 14) or "",
                    "width": _无符(内, 22), "height": _无符(内, 23), "size": _无符(内, 25)}
        elif 号 == 16:
            # 发送者卡片块（每条消息都带，不是 @）→ 丢
            return None
        elif 号 == 45:
            摘 = _走(内, [5, 1])
            return {"类型": "引用", "seq": _无符(内, 1),
                    "摘要": (_串(摘, 1) if 摘 else "") or ""}
        elif 号 == 13:
            # 群文件气泡（GroupFileElem）
            名 = _串(内, 1) or ""
            号3 = _串(内, 3) or ""
            if 名 or 号3:
                return {"类型": "文件", "文件名": 名 or "file", "大小": _无符(内, 2),
                        "md5": "", "fileUuid": 号3, "batch": _串(内, 4) or "", "hash": ""}
    return None


def 解消息包(消息树):
    """PushMsgBody → 中间 dict；结构不对返回 None。"""
    消息 = 成树(消息树)
    头 = _子(消息, 1)
    if 头 is None:
        return None
    元 = _子(消息, 2)
    内容 = _子(消息, 3)

    发送者 = _无符(头, 1)
    发送者uid = _串(头, 2) or ""
    peer = _无符(头, 5)
    聊天类型 = _无符(头, 3)
    群信息 = _子(头, 8)
    群号 = _无符(群信息, 1) if 群信息 else 0
    # 真机实测 头.8 结构（PushMsgBody 群信息）：f1=群号, f3=群人数, **f7=群名**
    # （只在实时消息推送里有，历史/漫游消息不带）。
    群名 = _串(群信息, 7) if 群信息 else None
    群人数 = _无符(群信息, 3) if 群信息 else 0

    if 元:
        类型号, 子类型号 = _无符(元, 1), _无符(元, 2)
        时间, msg_id, seq, chat_type = _无符(元, 6), _无符(元, 4), _无符(元, 5), _无符(元, 9)
    else:
        类型号 = 子类型号 = 时间 = msg_id = seq = chat_type = 0

    片段 = []
    if 内容:
        内 = _子(内容, 1)
        if 内 is not None:
            # RichText{ 1 样式, 2 elems(重复), 3 notOnlineFile, 4 ptt }
            for f in 内.重复(2):
                if isinstance(f, 树):
                    x = 解一个元素(f)
                    if x:
                        片段.append(x)
            ptt体 = _子(内, 4)
            if ptt体 is not None:
                x = 解ptt(ptt体)
                if x:
                    片段.append(x)

    if not 片段 and not 是聊天消息(类型号):
        return None
    return {
        "群号": 群号, "群名": 群名, "群人数": 群人数,
        "发送者": 发送者, "发送者uid": 发送者uid, "peer": peer,
        "聊天类型": 聊天类型, "chatType": chat_type,
        "类型号": 类型号, "子类型号": 子类型号, "时间": 时间,
        "msgId": msg_id, "seq": seq, "片段": 片段,
    }


def 是聊天消息(类):
    return 类 in (82, 166, 141, 208, 529, 9)


def 片段转文本(p):
    """片段 → CQ 文本。"""
    类 = p.get("类型") or ""
    if 类 == "文本":
        return p.get("文本") or ""
    if 类 == "at":
        return "[CQ:at,qq=%s]" % (p.get("qq") or 0)
    if 类 == "表情":
        return "[CQ:face,id=%s]" % (p.get("id") or 0)
    if 类 == "引用":
        return "[CQ:reply,seq=%s]" % (p.get("seq") or 0)
    if 类 == "图片":
        前缀 = "[CQ:image,file=%s" % (p.get("文件名") or "image.jpg")
        if p.get("子类"):
            前缀 += ",sub_type=%s" % p["子类"]
        return "%s,url=%s]" % (前缀, p.get("url") or "")
    if 类 == "文件":
        尾 = ""
        if p.get("fileUuid"):
            尾 += ",file_id=%s" % p["fileUuid"]
        if p.get("hash"):
            尾 += ",file_hash=%s" % p["hash"]
        return "[CQ:file,file=%s,size=%s,md5=%s%s]" % (
            p.get("文件名") or "file", p.get("大小") or 0, p.get("md5") or "", 尾)
    if 类 == "转发":
        return "[CQ:forward,id=%s]" % (p.get("resid") or "")
    if 类 == "record":
        尾 = ""
        for 键, cq in (("md5", "md5"), ("fileUuid", "file_id"),
                       ("duration", "duration"), ("fileSize", "size")):
            if p.get(键) is not None:
                尾 += ",%s=%s" % (cq, p[键])
        return "[CQ:record,file=%s%s]" % (p.get("fileName") or "voice.silk", 尾)
    return ""


def 包成事件(d, 自号):
    """一条解好的消息 → OneBot 事件（MsgPush 和拉历史共用）。"""
    类 = d.get("类型号") or 0
    if not 是聊天消息(类):
        return None
    段们 = d.get("片段") or []
    文本 = "".join(片段转文本(p) for p in 段们)
    是群 = (类 == 82) or (d.get("群号") is not None)
    发送者 = d.get("发送者") or 0
    peer = d.get("peer") or 0
    ev = {
        "post_type": "message",
        "message_type": "group" if 是群 else "private",
        "time": d.get("时间") or 0,
        "self_id": 自号,
        "message_id": d.get("msgId") or 0,
        "message_seq": d.get("seq") or 0,
        "raw_message": 文本,
        "message": 文本,
        "user_id": 发送者 if 发送者 else peer,
        "sender": {"user_id": 发送者, "uid": d.get("发送者uid") or ""},
    }
    if 是群:
        ev["group_id"] = d.get("群号") or 0
        if d.get("群名"):
            ev["group_name"] = d["群名"]
        if (d.get("群人数") or 0) > 0:
            ev["group_member_count"] = d["群人数"]
    # 只挂 record 段元数据，_记消息 会存进 SQLite，fetch_ptt_text 按 message_id 取。
    # 图片段带原始字节，别挂（会炸 JSON 序列化）。
    语音们 = [p for p in 段们 if p.get("类型") == "record"]
    if 语音们:
        ev["_段"] = 语音们
    return ev


def 包转事件(根树, 自号):
    """MsgPush 包体 → OneBot 事件列表（外层 #1 是消息包）。"""
    根 = 成树(根树)
    事件 = []
    for f in 根.重复(1):
        if isinstance(f, 树):
            d = 解消息包(f)
            if d:
                ev = 包成事件(d, 自号)
                if ev:
                    事件.append(ev)
    return 事件


def 历史转事件(根树, 自号):
    """SsoGetGroupMsg 应答 → OneBot 事件列表。

    应答：外层 #3 { 3: 群号, 4: startSeq, 5: endSeq, 6: 消息(重复) }
    """
    根 = 成树(根树)
    内 = 根 if any(f.get("字段号") == 1 for f in 根.全部字段()) else (_子(根, 3) or 根)
    事件 = []
    for f in 内.重复(6):
        if isinstance(f, 树):
            d = 解消息包(f)
            if d:
                ev = 包成事件(d, 自号)
                if ev:
                    事件.append(ev)
    事件.sort(key=lambda e: e.get("message_seq") or 0)
    return 事件


def 私聊历史转事件(根树, 自号):
    """SsoGetRoamMsg 应答 → (事件列表, 游标)。"""
    根 = 成树(根树)
    结果, 说明, 完了 = 0, "", False
    游标时 = 游标随 = 0
    for f in 根.全部字段():
        号 = f.get("字段号")
        if 号 == 1:
            结果 = _无符(根, 1)
        elif 号 == 2:
            说明 = _串(根, 2) or ""
        elif 号 == 4:
            完了 = _无符(根, 4) != 0
        elif 号 == 5:
            游标时 = _无符(根, 5)
        elif 号 == 6:
            游标随 = _无符(根, 6)
    事件 = []
    for f in 根.重复(7):
        if isinstance(f, 树):
            d = 解消息包(f)
            if d:
                ev = 包成事件(d, 自号)
                if ev:
                    事件.append(ev)
    事件.sort(key=lambda e: e.get("time") or 0)
    游标 = {"result": 结果, "说明": 说明, "is_complete": 完了,
            "下一页": {"time": 游标时, "random": 游标随}}
    return 事件, 游标


def 解群成员列表(根树, 自号=0):
    """FetchGroupMembersResponse → [成员 dict]。

    member { 1: {2: uid, 4: uin}, 10: 昵称, 11: {2: 群名片}, 12: {2: 等级},
             17: 专属头衔, 100: 入群时间, 101: 最后发言, 102: 禁言到期, 107: 权限 }
    条目在 repeated #2；外层可能套一层 #4。
    """
    根 = 成树(根树)
    表 = 根 if any(f.get("字段号") == 2 for f in 根.全部字段()) else (_子(根, 4) or 根)
    出 = []
    for f in 表.重复(2):
        if not isinstance(f, 树):
            continue
        标 = _子(f, 1)
        if 标 is None:
            标 = 树({"字段们": []})
        uin = _无符(标, 4)
        uid = _串(标, 2) or ""
        卡 = _子(f, 11)
        级 = _子(f, 12)
        权 = _无符(f, 107)
        出.append({
            "user_id": uin,
            "uid": uid,
            "nickname": _串(f, 10) or "",
            "card": (_串(卡, 2) if 卡 else "") or "",
            "level": str(_无符(级, 2) if 级 else 0),
            "title": _串(f, 17) or "",
            "join_time": _无符(f, 100),
            "last_sent_time": _无符(f, 101),
            "shut_up_timestamp": _无符(f, 102),
            "role": {1: "owner", 2: "admin"}.get(权, "member"),
            "sex": "unknown",
            "age": 0,
        })
    return 出
