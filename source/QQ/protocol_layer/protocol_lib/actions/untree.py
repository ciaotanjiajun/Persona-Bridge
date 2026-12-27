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
import glob
import os


# QQ 语音/视频在本机缓存里的落盘位置（nt_qq_*/nt_data/Ptt、nt_data/Video）。
# 2026-12-16 查到的坑：语音在这套元素里也是 commonElem(48) 的「图片」形状，
# 文件名是 <md5>.amr；不进这里找就只能当图片去 get_image（必失败）。
_QQ缓存 = os.path.expanduser("~/.config/QQ/nt_qq_*/nt_data")

音频后缀 = (".amr", ".silk", ".slk")
视频后缀 = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv", ".m4v")


def _本机缓存地址(子目录, 名, 后缀们):
    """按 md5 文件名去 QQ 本机缓存找语音/视频，找到了回 file:// 绝对路径，找不到回空串。"""
    基 = os.path.splitext(os.path.basename(str(名 or "")))[0].lower()
    if len(基) != 32 or any(c not in "0123456789abcdef" for c in 基):
        return ""
    for 路 in glob.glob(os.path.join(_QQ缓存, 子目录, "*", "*", 基 + "*")):
        if os.path.isfile(路) and os.path.splitext(路)[1].lower() in 后缀们:
            return "file://" + os.path.realpath(路)
    return ""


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


def 解(树或空):
    """建 树 视图；只接受已解包的树。"""
    if not isinstance(树或空, dict):
        raise TypeError("解() 只接受已解包的树")
    return 树(树或空)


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
    """图片 CDN 直链要 &rkey=，缺了就打不开。刷新时按场景存 rkey。"""

    _表 = {}

    @classmethod
    def 设(cls, 表):
        cls._表 = {}
        for k, v in (表 or {}).items():
            if v:
                cls._表[int(k)] = str(v)

    @classmethod
    def 取(cls, 场景):
        """按图片场景取 rkey：10=私聊图，20=群聊图。

        必须给场景；缺这个场景就返回空串，不拿另一个场景的 rkey 凑
        （0x9067_202 的 10/20 不能混用，用错 CDN 会 400）。
        """
        场景 = int(场景 or 0)
        if 场景 not in (10, 20):
            raise ValueError("不认识的图片场景：%r" % (场景,))
        return cls._表.get(场景, "")


def 解图片(体树, 场景=0):
    """图片元素 → {类型:图片, url, 文件名, ...}。

    场景（10=私聊/20=群聊）由消息头决定；只取该场景的缓存 rkey。
    URL 拼不出来但 MD5 文件名还在时照样返回，让 get_image 去 QQ 本机缓存捞原图。
    什么都解不出才返回 None。
    """
    m = 体树 if isinstance(体树, 树) else 树(体树)
    域名 = _路串(m, [2, 1, 2, 3])
    路径 = _路串(m, [2, 1, 2, 1])
    文件名 = _路串(m, [2, 1, 1, 1, 4]) or ""
    能拼链 = bool(域名 and 路径 and 路径.startswith("/download"))
    if not 能拼链 and not 文件名:
        return None
    缓存键 = rkey缓存.取(场景) if 场景 else ""
    rkey = 缓存键 or _路串(m, [2, 2, 1, 11, 30])
    子类 = _路数(m, [2, 2, 1, 1])
    摘要 = _路串(m, [2, 2, 1, 2]) or ("[动画表情]" if 子类 == 1 else "[图片]")
    # 语音/视频在这套元素里也是 commonElem(48)+MsgInfo，只是后缀不同：
    #   <md5>.amr → 语音（去 get_image 查图片缓存必失败，还刷「取图片失败」日志）
    #   <md5>.mp4 → 视频
    # 按后缀分开交出去；本机缓存有文件就把 file:// 路径带上（机器端直接读）。
    后缀 = os.path.splitext(os.path.basename(文件名))[1].lower()
    if 后缀 in 音频后缀:
        # 语音段还带 pttTrans 要的四件：fileUuid(IndexNode.2)、duration(FileInfo.8)、
        # voiceFormat(FileType.5.4)、fileId(IndexNode.storeId.3)。以前只交文件名/大小，
        # fetch_ptt_text 拿不到这些 → 只能干说「收到 N 秒语音」（2026-12-17 补）。
        文名 = os.path.splitext(os.path.basename(文件名))[0].lower()
        哈希 = _路串(m, [2, 1, 1, 1, 2]) or ""
        语音格式 = _路数(m, [2, 1, 1, 1, 5, 4]) or 0
        return {"类型": "record", "fileName": 文件名,
                "md5": 哈希 if (len(哈希) == 32 and all(c in "0123456789abcdef" for c in 哈希.lower()))
                       else 文名,
                "fileSize": _路数(m, [2, 1, 1, 1, 1]),
                "fileUuid": _路串(m, [2, 1, 1, 2]) or "",
                "fileId": _路数(m, [2, 1, 1, 3]) or 0,
                "duration": _路数(m, [2, 1, 1, 1, 8]) or 0,
                "voiceFormat": 语音格式,
                "url": _本机缓存地址("Ptt", 文件名, 音频后缀)}
    if 后缀 in 视频后缀:
        return {"类型": "video", "fileName": 文件名,
                "md5": os.path.splitext(os.path.basename(文件名))[0].lower(),
                "url": _本机缓存地址("Video", 文件名, 视频后缀)}
    return {
        "类型": "图片",
        "url": ("https://%s%s&spec=0%s" % (域名, 路径, rkey)) if (能拼链 and rkey) else "",
        "文件名": 文件名,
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


def 解私聊文件(体):
    """NotOnlineFile（RichText.notOnlineFile #3 主槽 / FileExtra.file #1 备用槽）→ 文件段。

    字段号（NRM proto-defs/message.ts NotOnlineFile，收发同构）：
      1 fileType · 3 fileUuid · 4 fileMd5 · 5 fileName · 6 fileSize · 9 subcmd
      12 downloadFlag · 50 dangerEvel · 55 expireTime · 57 fileHash。
    文件名/大小/md5/fileUuid/hash 键跟 群文件(elem13) 一致，片段转文本 渲染成 [CQ:file,...]。

    下载回执不是新文件消息，跳过（照 NRM isOfflineFileReceiptMetadata）：
      downloadFlag==2（对方已下载）或 (fileType==1 且 subcmd==2)。
    """
    if 体 is None:
        return None
    # 回执过滤（NRM isOfflineFileReceiptMetadata）
    if _无符(体, 12) == 2:
        return None
    if _无符(体, 1) == 1 and _无符(体, 9) == 2:
        return None
    文件名 = _串(体, 5) or ""
    uuid = _串(体, 3) or ""
    md5b = _字节(体, 4)
    md5 = binascii.hexlify(md5b).decode() if md5b else ""
    if not 文件名 and not uuid and not md5:
        return None
    return {"类型": "文件", "文件名": 文件名 or "file",
            "大小": _无符(体, 6) or 0, "md5": md5,
            "fileUuid": uuid, "hash": _串(体, 57) or ""}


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


def 解一个元素(元素树, 图片场景=0):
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
                图 = 解图片(内, 图片场景)
                if 图:
                    return 图
                f2 = _子(内, 2)
                if f2 is not None:
                    图 = 解图片(f2, 图片场景)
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
        elif 号 == 51:
            # commonElem：f1=48=图片 / f1=其它（含 ark 卡片）
            # NRM parseGroupInviteCard：JSON 元素里 app=com.tencent.qun.invite，
            # meta.news.jumpUrl = mqqapi://group/invite_join?groupcode=X&msgseq=Y
            # → {群号, seq}（seq 是真实审批 msgseq，处理群邀请要带回去）
            内1 = _无符(内, 1)
            if 内1 == 48:
                图 = 解图片(内, 图片场景)
                if 图:
                    return 图
            # 试解卡片（ark）：字段号 1 是卡片载荷（真机为 0x01 + deflate(JSON)）
            卡 = None
            for 号 in (1, 2, 3, 4):
                裸 = None
                h = 内.取bytes_hex(号)
                if h:
                    try:
                        裸 = bytes.fromhex(h)
                    except Exception:
                        裸 = None
                if 裸:
                    卡 = _解析邀请卡片(裸)
                    if not 卡:
                        try:
                            卡 = _解析邀请卡片(裸.decode("utf-8", "replace"))
                        except Exception:
                            卡 = None
                if 卡:
                    return 卡
    return None


def _解析邀请卡片(文):
    """邀请卡片 → {类型:邀请卡片, 群号, seq} 或 None（照 NRM parseGroupInviteCard）。

    真机（commonElem 字段号 1）里是 **deflate 压缩的 JSON**：首字节 0x01 + raw deflate 流。
    先按明文试，失败再去 0x01 前缀 raw-inflate（wbits=-15）后重试。
    """
    import json as _json
    import re

    def _试(t):
        if not isinstance(t, str):
            return None
        try:
            card = _json.loads(t)
        except Exception:
            return None
        if not isinstance(card, dict):
            return None
        app = card.get("app") or ""
        if app not in ("com.tencent.qun.invite", "com.tencent.tuwen.lua"):
            return None
        news = (card.get("meta") or {}).get("news") or {}
        jump = news.get("jumpUrl") or ""
        if not isinstance(jump, str) or "mqqapi://group/invite_join" not in jump:
            return None
        m = re.search(r"groupcode=(\d+)", jump)
        s = re.search(r"msgseq=(\d+)", jump)
        if not m or not s:
            return None
        群号 = int(m.group(1))
        seq = int(s.group(1))
        if 群号 <= 0 or seq <= 0:
            return None
        return {"类型": "邀请卡片", "群号": 群号, "seq": seq}

    # 1) 明文 JSON
    卡 = _试(文)
    if 卡:
        return 卡

    # 2) 去掉 0x01 前缀 + raw deflate 解压后再试（真机格式）
    if isinstance(文, (bytes, bytearray)):
        裸 = bytes(文)
        for 体 in (裸[1:], 裸) if 裸[:1] == b"\x01" else (裸,):
            for wbits in (-15, 15):
                try:
                    import zlib
                    解 = zlib.decompress(体, wbits)
                except Exception:
                    continue
                卡 = _试(解.decode("utf-8", "replace"))
                if 卡:
                    return 卡
    return None


def 解消息包(消息树):
    """PushMsgBody → 中间 dict；结构不对返回 None。

    pkgType 87/525/84 是独立 protobuf（GroupInvitation/GroupInvite/GroupJoin），
    不是 PushMsgBody → 单独解码（照 NRM decodeGroupInvitation/decodeGroupInvite/decodeGroupJoinRequest）。
    """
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
    # 真机实测 头.8 结构（PushMsgBody 群信息）：f1=群号, **f7=群名**
    # （只在实时消息推送里有，历史/漫游消息不带）。
    # 注意：f3 曾当成「群人数」，2026-12-16 核对是错的——
    # 922305427 f3=3878 而 get_group_info 是 303；1047671116 f3=6473~6476（缓慢递增）而真实 375。
    # 它语义未定，别再当人数往外报；要人数走 get_group_info（OIDB 0xfe7）。
    群名 = _串(群信息, 7) if 群信息 else None

    if 元:
        类型号, 子类型号 = _无符(元, 1), _无符(元, 2)
        时间, msg_id, seq, chat_type = _无符(元, 6), _无符(元, 4), _无符(元, 5), _无符(元, 9)
    else:
        类型号 = 子类型号 = 时间 = msg_id = seq = chat_type = 0

    # 语音转写回执（pkgType 0x210 / subType 61）：不是聊天消息，是 pttTrans 的结果推送。
    # 2026-12-17 真机抓包实证：内容.2.2 = {1 msgId, 2 状态, 3 错误码, 8 文本,
    # 9 发送者, 10 群号, 11 格式, 12 md5}。
    if 类型号 == 528 and 子类型号 == 61:
        return 解语音转写(消息)

    # pkgType 87/525/84：独立 protobuf（GroupInvitation/GroupInvite/GroupJoin）
    # NRM 确认：msgContent = PushMsgBody.body.msgContent（字段号 3.2，bytes）= 独立 protobuf
    if 类型号 in (87, 525, 84):
        内 = _子(内容, 2) if 内容 else None   # 内容.2 = msgContent（独立 protobuf）
        解87 = _解群邀请87(内, 类型号, 自号=None) if 内 else None
        if 解87:
            解87["seq"] = seq
            解87["msgId"] = msg_id
            解87["时间"] = 解87.get("时间") or 时间
            解87["peer"] = peer
            解87["发送者"] = 解87.get("发送者") or 发送者
            解87["发送者uid"] = 解87.get("发送者uid") or 发送者uid
            解87["raw_fields"] = 消息.全部字段()
            return 解87

    # 图片 rkey 要分场景：群图 20 / 私聊图 10（0x9067_202 两种不通用）
    图片场景 = 20 if ((群号 or 0) > 0 or 类型号 == 82) else 10
    片段 = []
    if 内容:
        内 = _子(内容, 1)
        if 内 is not None:
            # RichText{ 1 样式, 2 elems(重复), 3 notOnlineFile, 4 ptt }
            for f in 内.重复(2):
                if isinstance(f, 树):
                    x = 解一个元素(f, 图片场景)
                    if x:
                        片段.append(x)
            ptt体 = _子(内, 4)
            if ptt体 is not None:
                x = 解ptt(ptt体)
                if x:
                    片段.append(x)
        # 私聊文件（照 NRM rich-body-decoder.decodeRichBody）：
        #   主槽 RichText.notOnlineFile(#3)，备用槽 body.msgContent(#2)=FileExtra{file:NotOnlineFile}。
        #   回执（downloadFlag=2 等）在 解私聊文件 里滤掉，不当新文件消息。
        文件段 = 解私聊文件(_子(内, 3)) if 内 is not None else None
        if 文件段 is None:
            mc = _字节(内容, 2)          # MessageBody.msgContent = FileExtra 字节
            if mc:
                文件段 = 解私聊文件(_子(成树(mc), 1))   # FileExtra.file(#1) = NotOnlineFile
        if 文件段:
            片段.append(文件段)

    if not 片段 and not 是聊天消息(类型号) and not 是系统通知(类型号):
        return None
    return {
        "群号": 群号, "群名": 群名,
        "发送者": 发送者, "发送者uid": 发送者uid, "peer": peer,
        "聊天类型": 聊天类型, "chatType": chat_type,
        "类型号": 类型号, "子类型号": 子类型号, "时间": 时间,
        "msgId": msg_id, "seq": seq, "片段": 片段,
    }


def 解语音转写(消息树):
    """0x210/61 语音转写回执 → 中间 dict（只喂转写信箱，不当聊天消息）。

    真机实测结构（2026-12-17，请求 mid=1709492975 的回执）：
      外层 = PushMsgBody{ 1 头, 2 元, 3 内容 }
      内容.2   = { 1: 1, 2: 结果 }
      结果     = { 1 msgId, 2 状态(1), 3 错误码(0), 4 文本字节数, 5 ?, 6 ?,
                   7 文本字节数, 8 文本(utf8), 9 发送者 uin, 10 群号,
                   11 格式, 12 md5(大写) }
    群聊走这条；私聊回执同形状，群号解出 0。
    """
    消息 = 成树(消息树)
    if 消息 is None:
        return None
    元 = _子(消息, 2)
    内容 = _子(消息, 3)
    结果 = _子(_子(内容, 2), 2) if 内容 else None
    if 结果 is None:
        return None
    文本 = _串(结果, 8) or ""
    return {
        "群号": _无符(结果, 10) or 0,
        "群名": None,
        "发送者": _无符(结果, 9) or 0,
        "发送者uid": "",
        "peer": 0, "聊天类型": 0, "chatType": 0,
        "类型号": 528, "子类型号": 61,
        "时间": _无符(元, 6) if 元 else 0,
        "msgId": _无符(结果, 1) or 0,
        "seq": _无符(元, 5) if 元 else 0,
        "片段": [],
        "转写": {
            "msgId": _无符(结果, 1) or 0,
            "状态": _无符(结果, 2) or 0,
            "错误码": _无符(结果, 3) or 0,
            "文本": 文本,
            "格式": _无符(结果, 11) or 0,
            "md5": (_串(结果, 12) or "").lower(),
        },
    }


def _解群邀请87(消息树, pkgType=None, 自号=None):
    """pkgType 87/525/84 独立 protobuf → 中间 dict。照 NRM decodeGroupInvitation/decodeGroupInvite/decodeGroupJoinRequest。

    NRM 结构（group-invite-tracker.ts + group-join-request.ts）：
      87 (GroupInvitation)：
        外层 #2 { cmd:1=87, #3 info{ #1 inner{ #1 groupUin, #2 invitorUid, #3 targetUid } } }
      525 (GroupInvite)：
        外层 #1 groupUin, #2 invitorUid, #3 targetUid
      84 (GroupJoin)：
        外层 #1 groupUin, #2 targetUid

    pkgType 不传时自动识别（87=外层 #2 cmd=87 / 525=#1+#2+#3 / 84=#1+#2）。
    返回 dict（与 PushMsgBody dict 同构，供 _系统通知事件 用）。
    """
    消息 = 成树(消息树)
    if 消息 is None:
        return None

    # 自动识别 pkgType（不传时）
    # 注意：不能用 _串(消息, N) 自动识别——PushMsgBody 的 #2/#3 也是 bytes，会被误判成 525/84
    # 必须显式传 pkgType（来自 PushMsgBody.元.1）；不传时只认 87（外层 #2 cmd=87）
    if pkgType is None:
        # 87: 外层 #2 {cmd:1=87, #3 info}
        外 = _子(消息, 2)
        if 外 and _无符(外, 1) == 87:
            pkgType = 87
        else:
            # 非 87 独立 protobuf → 交给 PushMsgBody 路径
            return None

    # 87: GroupInvitation —— 外层 #2 { cmd:1, #3 info{ #1 inner{...} } }
    # NRM 真实结构（InvitationInner）：
    #   groupUin: 1, targetUid: 5, invitorUid: 6
    # 真机实测：
    #   · invitorUid 在 inner.5（targetUid），不是 inner.6（空嵌套 msg）
    #   · targetUid 在 头.6（toUid = 机器人 UID），不是 inner
    #   · 头.1/头.2 是群号（1047671116），不是邀请人
    if pkgType == 87:
        外 = _子(消息, 2) or 消息          # {cmd:1=87, #3 info}
        # 外.2 = GroupInvitation（独立 protobuf）
        体 = _子(外, 2) or 外
        info = _子(体, 2) or 体            # info（NRM: GroupInvitation.info = 字段号 2）
        inner = _子(info, 1) or info       # info.inner（NRM: InvitationInfo.inner = 字段号 1）
        群号 = _无符(inner, 1) or 0        # inner.groupUin
        invitorUid = _串(inner, 5) or ""   # inner.5（真机实测：invitorUid，不是 targetUid）
        targetUid = ""                    # targetUid 在 头.6（toUid），不在 inner
        invitorUin = 0                    # invitorUin 在 头.1（fromUin = 群号），不在 inner
        targetUin = 0                     # targetUin 在 头.5（toUin = 机器人），不在 inner
    # 525: GroupInvite —— NRM 真实结构：
    #   groupUin: 1, invitorUid: 5, hashes: 6
    elif pkgType == 525:
        群号 = _无符(消息, 1) or 0
        invitorUid = _串(消息, 5) or ""   # NRM: invitorUid = 字段号 5
        targetUid = ""                    # GroupInvite 无 targetUid
        invitorUin = _无符(消息, 4) or 0
        targetUin = 0
    # 84: GroupJoin —— NRM 真实结构：
    #   groupUin: 1, targetUid: 3
    else:  # pkgType == 84
        群号 = _无符(消息, 1) or 0
        invitorUid = ""                   # GroupJoin 无 invitorUid
        targetUid = _串(消息, 3) or ""    # NRM: targetUid = 字段号 3
        invitorUin = 0
        targetUin = _无符(消息, 4) or 0

    return {
        "群号": 群号,
        "群名": None,
        "发送者": invitorUin or 0,
        "发送者uid": invitorUid,
        "peer": targetUin or 0,
        "聊天类型": 0, "chatType": 0,
        "类型号": pkgType, "子类型号": 0,
        "时间": 0, "msgId": 0, "seq": 0, "片段": [],
        # 87/525/84 独立 protobuf 字段（NRM decodeGroupInvitation/decodeGroupInvite/decodeGroupJoinRequest）
        "invitorUid": invitorUid,
        "invitorUin": invitorUin,
        "targetUid": targetUid,
        "targetUin": targetUin,
    }


def 是聊天消息(类):
    return 类 in (82, 166, 141, 208, 9)


def 是系统通知(类):
    """群申请/邀请通知 —— 只认 84/87/525。

    照 NRM msg-push/enums.ts PkgType：
      84  = GroupRequestJoinNotice   （别人申请进群）
      87  = GroupInviteNotice        （邀请我进群，实时推送）
      525 = GroupRequestInvitationNotice（邀请者拉人，含邀请我）
    529 是群系统通知（被踢/管理员变更等），不是审批请求，不在这里转成 request。
    """
    return 类 in (87, 525, 84)


def _系统通知事件(d, 自号):
    """群申请/邀请通知 → 事件。照 NRM msg-push/decoders/group-join-request.ts。

    NRM 区分（pkgType → sub_type）：
      84  → add   （别人申请进群）—— decodeGroupJoinRequest（GroupJoin）
      87  → invite（邀请我进群，实时推送）—— decodeGroupInvitation（GroupInvitation）
      525 → invite（邀请者拉人，含邀请我）—— decodeGroupInvite（GroupInvite）

    NRM 关键（照 decodeGroupInvitation/decodeGroupInvite）：
      · 87/525 是独立 protobuf（GroupInvitation/GroupInvite），不是 PushMsgBody
        → 群号由 _解群邀请87 解到 群号（嵌套 msg），不取 PushMsgBody.头.8.1
      · 邀请人 = invitorUid / invitorUin
      · 被邀请人 = targetUid / targetUin
      · flag = `invite:{groupUin}:{invitorUid}` / `add:{groupUin}:{targetUid}`
    """
    类 = d.get("类型号") or 0
    子 = d.get("子类型号") or 0
    if 类 == 84:
        sub_type = "add"          # 别人申请进群
    elif 类 in (87, 525):
        sub_type = "invite"       # 邀请我进群
    else:
        return None
    event_type = 2 if sub_type == "invite" else 1

    群号 = int(d.get("群号") or 0)
    if not 群号:
        return None
    邀请人uid = str(d.get("invitorUid") or "")
    邀请人 = int(d.get("invitorUin") or 0)
    被邀uid = str(d.get("targetUid") or "")
    被邀uin = int(d.get("targetUin") or 0)

    # user_id = 邀请人 UIN（NRM: fromUin = resolveUidToUin(invitorUid)）
    # invitorUin 可能为 0（NRM 只给 invitorUid），用 查uin 反查
    if not 邀请人 and 邀请人uid:
        try:
            import register as 动作库
            r = 动作库.处理动作("查uin", {"uid": 邀请人uid})
            if r and r.get("status") == "ok":
                邀请人 = int((r.get("data") or {}).get("uin") or 0)
        except Exception:
            pass

    # 当前事件自带的 flag：`invite:群号:邀请人uid` / `add:群号:被邀人uid`
    if sub_type == "invite":
        flag = "invite:%d:%s" % (群号, 邀请人uid)
    else:
        flag = "add:%d:%s" % (群号, 被邀uid)

    return {
        "post_type": "request",
        "request_type": "group",
        "sub_type": sub_type,
        "event_type": event_type,
        "time": d.get("时间") or 0,
        "self_id": 自号,
        "group_id": 群号,
        "user_id": 邀请人,
        "uid": 邀请人uid,
        "invited_user_id": 被邀uin,
        "invited_uid": 被邀uid,
        "flag": flag,
        "comment": "",
        "_子类型号": 子,
        "_类型号": 类,
    }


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
        # 本机缓存里找得到就带上 file:// 路径（机器端 collect_records 直接读它）
        if p.get("url"):
            尾 += ",url=%s" % p["url"]
        return "[CQ:record,file=%s%s]" % (p.get("fileName") or "voice.silk", 尾)
    if 类 == "video":
        return "[CQ:video,file=%s%s]" % (p.get("fileName") or "video.mp4",
                                        (",url=%s" % p["url"]) if p.get("url") else "")
    return ""


def 包成事件(d, 自号):
    """一条解好的消息 → OneBot 事件（MsgPush 和拉历史共用）。"""
    类 = d.get("类型号") or 0
    段们 = d.get("片段") or []
    # 语音转写回执（0x210/61）：不是聊天消息，走 notice；协议端只拿去填信箱，不入消息历史
    if 类 == 528 and (d.get("子类型号") or 0) == 61:
        return _语音转写事件(d, 自号)
    # 文件消息（私聊 offline file / 群文件）：解出真实文件段就当聊天消息走，msgType 无关。
    # 真系统通知/控制推送/下载回执没有文件段，仍照旧被挡（照 NRM classifyMessageSurvival：有内容留）。
    有文件 = any((p.get("类型") == "文件") for p in 段们)
    if not 有文件:
        if 是系统通知(类):
            return _系统通知事件(d, 自号)
        if not 是聊天消息(类):
            return None
    文本 = "".join(片段转文本(p) for p in 段们)
    # 判群看「类型号 82」或「真群号>0」。私聊（166/141/208/9）群号会被解成 0 而非 None，
    # 旧写法 `(群号 is not None)` 会把私聊误判成 group:0（2026-12-13 修复）。
    是群 = (类 == 82) or ((d.get("群号") or 0) > 0)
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
        # 不再挂 group_member_count：PushMsgBody 头.8 f3 不是群人数（2026-12-16 核对）
    # 只挂 record 段元数据，_记消息 会存进 SQLite，fetch_ptt_text 按 message_id 取。
    # 图片段带原始字节，别挂（会炸 JSON 序列化）。
    语音们 = [p for p in 段们 if p.get("类型") == "record"]
    if 语音们:
        ev["_段"] = 语音们
    # 私聊邀请卡片（com.tencent.qun.invite）→ 群邀请事件（带真实审批 msgseq，照 NRM）
    卡片 = next((p for p in 段们 if p.get("类型") == "邀请卡片"), None)
    if 卡片 and not 是群:
        ev["邀请卡片"] = {"群号": 卡片.get("群号") or 0, "seq": 卡片.get("seq") or 0}
    return ev


def _语音转写事件(d, 自号):
    """语音转写回执 → notice/ptt_trans。

    只给协议端填转写信箱用：它没有消息 id 之外的聊天语义，别当消息投递，
    更不能进消息历史（会按 mid 覆盖掉原语音那条的 _段，fetch_ptt_text 就再也取不到了）。
    """
    转 = d.get("转写") or {}
    return {
        "post_type": "notice",
        "notice_type": "ptt_trans",
        "time": d.get("时间") or 0,
        "self_id": 自号,
        "message_id": 转.get("msgId") or d.get("msgId") or 0,
        "text": 转.get("文本") or "",
        "user_id": d.get("发送者") or 0,
        "group_id": d.get("群号") or 0,
    }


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
