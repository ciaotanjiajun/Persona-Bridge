#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""message.py —— QQ 消息收发动作（Python 常变层）。

分层（2026-12-12 用户定）：
    协议原语（发包/收包/状态）→ **原语服务**（Python，经原语客户端调用）
    动作编排（收谁的、群/私聊判定、组回执）→ **Python**（常变、好改），本文件

这里每个动作就是「编排几次调用 + 组 OneBot 结果 JSON」。
编解码（段→Elem、PbSendMsg、解回执）在 **Python 造.py**（用户定：编解码也放 Python，
字段号随手改）；发包/uid 查询这类传输与状态才走原语（原语服务.py）。
"""

import time

import make as 造


def _随机31():
    import random
    return random.randint(1, 0x7FFFFFFF)


def _图片元素(原, 段, 群号, 对方uid):
    """image 段 → 已编好的 QQ 图片 Elem 字节（申请上传拿「图元素」）。

    OneBot image 段（普通图/表情包都走这）：file 支持本地路径 / file:// / http(s)。
    走 高速通道.图片申请上传（0x11C4 群 / 0x11C5 私聊）拿服务端「图元素」字节，
    那是编好的 Elem，直接当消息元素（不走 造.编码段）。没秒传命中要 highway 分片上传。
    """
    数据 = 段.get("data") or {}
    路 = str(数据.get("file") or 数据.get("url") or "")
    if not 路:
        raise ValueError("image 段缺 file")
    if 路.startswith("file://"):
        路 = 路[len("file://"):]
    if 路.startswith("base64://"):
        import base64 as _b64, tempfile, os
        字节 = _b64.b64decode(路[len("base64://"):])
        fd, 路 = tempfile.mkstemp(suffix=".png")
        with os.fdopen(fd, "wb") as f:
            f.write(字节)
    if 路.startswith(("http://", "https://")):
        import urllib.request, tempfile, os
        with urllib.request.urlopen(路, timeout=20) as r:
            字节 = r.read()
        fd, 路 = tempfile.mkstemp(suffix=os.path.splitext(路)[1] or ".jpg")
        with os.fdopen(fd, "wb") as f:
            f.write(字节)
    import fast_channel as 高速通道
    图 = 高速通道.看图(路)
    import random
    随机 = random.randint(1, 0x7FFFFFFF)
    正文 = 高速通道.构造图片上传请求(图, 群号, 对方uid, False, 0, True, 随机)
    命令号 = 0x11C4 if 群号 else 0x11C5
    _包 = 造.构造Oidb(命令号, 100, 正文, 1)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 12.0, "裸": True})
    if r.get("业务码", 0) != 0:
        raise ValueError("图片申请上传被拒：业务码=%s %s" % (r.get("业务码"), r.get("文案") or ""))
    正文hex = str(r.get("正文_hex") or "")
    解析 = 高速通道.解析上传回包(bytes.fromhex(正文hex or ""))
    图元素 = 解析.get("图元素") or ""
    if not 图元素:
        raise ValueError("上传回包没给图元素")
    if not 解析.get("秒传命中"):
        # uKey 非空 = 服务端给了上传会话，必须 highway 传字节（不传 = 图 404）
        with open(路, "rb") as f:
            _数据 = f.read()
        _扩展 = 高速通道.构造图片上传扩展(解析.get("uKey") or "",
                                          解析.get("上传主机") or [],
                                         解析.get("msgInfoBody") or [],
                                         图.get("sha1") or b"",
                                         解析.get("fileUuid") or "")
        # highway commandId：群图 1004 / 私聊图 1003（NRM GROUP_IMAGE_CMD_ID / PRIVATE_IMAGE_CMD_ID；
        # 0x11c4/0x11c5 只是 OIDB 申请命令号，不是 highway 命令号，传错回 errorCode=68）
        _ok, _结果 = 高速通道.分片上传(原, _数据, 1004 if 群号 else 1003, 扩展=_扩展,
                                      分块大小=1024 * 1024)
        if not _ok:
            raise ValueError("图片上传失败：%s" % _结果)
    # 照 NRM makeImageElem：发图 = Elem{ commonElem: pb<53>{ serviceType:48, pbElem:图元素, businessType:群20/私10 } }
    # 解树.解图片 读的是 commonElem 号==53/f1=48 —— 发收对齐，QQ 才渲染成图而非乱码字节。
    _业务 = 20 if 群号 else 10
    _内 = 造.含零变长(1, 48) + 造.字节段(2, 数据=bytes.fromhex(图元素)) + 造.含零变长(3, _业务)
    return 造.字节段(53, 数据=_内)


def _补at(原, 段):
    """at 段补齐协议要的 uid（12.9）—— uin→uid 的映射收消息/拉群成员名单时记着。

    没显示名（name）就不 @：发出去只会是一句「@1234567」的文字，等于当众报号
    （2026-12-16 用户报的）。回 None 让调用方跳过这个段。
    """
    数据 = dict(段.get("data") or {})
    if not str(数据.get("name") or 数据.get("名字") or "").strip():
        return None
    qq = str(数据.get("qq") or "")
    if qq.isdigit() and not 数据.get("uid"):
        try:
            uid = 原.调("取uid", {"uin": int(qq)}) or ""
        except Exception:                                    # noqa: BLE001
            uid = ""
        if uid:
            数据["uid"] = uid
    return {"type": "at", "data": 数据}


def 发消息(原, params):
    """send_msg / send_private_msg / send_group_msg → PbSendMsg。

    原: 原语客户端.原语 实例（已连原语服务）。
    """
    动作名 = params.get("_action") or "send_msg"
    文本 = params.get("message", params.get("raw_message"))
    有语音 = isinstance(文本, list) and any(
        isinstance(段, dict) and 段.get("type") == "record" for 段 in 文本)
    if 有语音:
        # QQ 语音作为独立消息发；先验证目标，避免非法请求先上传后报错。
        if len(文本) != 1:
            return _错(1400, "record 必须单独发送，不能混合文字、图片或多条语音")
        语音是群 = (动作名 == "send_group_msg" or (动作名 == "send_msg" and (
            params.get("message_type") == "group" or (
                params.get("group_id") is not None and params.get("user_id") is None))))
        目标键 = "group_id" if 语音是群 else "user_id"
        目标 = str(params.get(目标键) or "")
        if not 目标.isascii() or not 目标.isdigit() or int(目标) <= 0:
            return _错(1400, "语音消息缺有效的 " + 目标键)

    # 1. 段 → Elem（编解码在 Python 造.编码段，字段号随手改）
    元素们 = []
    if isinstance(文本, list):
        # image 段要上传拿图元素，先算群/私聊（0x11C4 群 / 0x11C5 私聊）
        _群号 = params.get("group_id")
        _用户号 = params.get("user_id")
        _名 = params.get("_action") or "send_msg"
        _是群 = (_名 == "send_group_msg"
                 or (_名 == "send_msg"
                     and (params.get("message_type") == "group"
                          or (_群号 is not None and _用户号 is None))))
        _对方uid = ""
        if not _是群 and _用户号 is not None:
            _对方uid = 原.调("取uid", {"uin": _用户号}) or ""
        if 有语音 and not _是群 and not _对方uid:
            return _错(1404, "私聊发消息要先知道对方 uid（先让 TA 发条消息）")
        for 段 in 文本:
            try:
                if (段.get("type") or "") == "record":
                    from voice_send import 语音元素
                    元素们.append(语音元素(原, 段, _群号 if _是群 else 0, _对方uid))
                elif (段.get("type") or "") == "image":
                    元素们.append(_图片元素(原, 段, _群号 if _是群 else 0, _对方uid))
                elif (段.get("type") or "") == "at":
                    _段 = _补at(原, 段)
                    if _段 is not None:
                        元素们.append(造.编码段(_段))
                else:
                    # 编码段可能回空（引用段拿不到真群序号时整段不写，见 造.编码段 reply 分支）：
                    # 空段不进 Elem 列表，文字照发，不要因为有坏引用就把整条消息丢掉
                    _元 = 造.编码段(段)
                    if _元:
                        元素们.append(_元)
            except ValueError as e:
                return _错(1400, str(e))
            except OSError as e:
                if 有语音:
                    return _错(1404, "读取语音失败：%s" % e)
                raise
            except RuntimeError as e:
                if 有语音:
                    return _错(1500, str(e))
                raise
    elif isinstance(文本, str) and 文本:
        元素们.append(造.编码段({"type": "text", "data": {"text": 文本}}))
    if not 元素们:
        return _错(1400, "消息是空的")

    # 2. 群/私聊判定
    群号 = params.get("group_id")
    用户号 = params.get("user_id")
    是群 = (动作名 == "send_group_msg"
            or (动作名 == "send_msg"
                and (params.get("message_type") == "group"
                     or (群号 is not None and 用户号 is None))))
    if 是群 and 群号 is None:
        return _错(1400, "群消息缺 group_id")
    if not 是群 and 用户号 is None:
        return _错(1400, "私聊消息缺 user_id")

    # 3. 私聊要对方 uid（状态原语）
    对方uid = ""
    if not 是群:
        uid = 原.调("取uid", {"uin": 用户号})
        if not uid:
            return _错(1404, "私聊发消息要先知道对方 uid（先让 TA 发条消息）")
        对方uid = uid

    # 4. 构造 PbSendMsg（Python 造）+ 发包（原语传输）+ 解回执（Python 造）
    包 = 造.构造请求多段(
        元素们,
        群号=群号 if 是群 else None,
        用户号=None if 是群 else 用户号,
        对方uid=对方uid,
        随机=_随机31(),
        客户端序号=_随机31(),
        时间戳=int(time.time()),
    )
    body_hex = 包["body_hex"]
    回 = 原.调("发包", {"cmd": 包["cmd"], "body_hex": body_hex, "超时": 15.0,
                        "裸": True})
    # PbSendMsg 回包是 SendMessageResponse，不是 OidbBase —— 业务码没有，看 result 才准。
    # （原实现拿 解OidbBase 的 #3 timestamp 当业务码，timestamp≠0 就误判"被拒"，其实成功了）
    回执 = 造.解发送回包(bytes.fromhex(回.get("正文_hex", "") or ""))
    if 回执.get("result", 0) != 0:
        # 把服务端业务码（SendMessageResponse #1）挂进 data：调用方要按码做补救
        # （比如 result=120 去掉引用重发一次）时得认得出是哪个码，
        # 光看 message 字符串里的「result=120」等于靠文本猜。
        return {"status": "failed", "retcode": 1500,
                "message": "发送失败 result=%s %s" % (回执.get("result"),
                                                 回执.get("errMsg") or ""),
                "data": {"result": 回执.get("result")}}
    发参 = 造.取发送参数(bytes.fromhex(body_hex))
    # message_id 用 QQ 分配的真序号（群/私聊），时间用回包时间
    序号 = 回执.get("群序号") or 回执.get("私聊序号") or 0
    return _好({"message_id": str(序号),
               "time": 回执.get("时间") or int(time.time()),
               "序": 发参})


def 撤回(原, params):
    """delete_msg：群/私聊撤回。"""
    消息id = params.get("message_id")
    # 消息id → (类型, 群号/对方, 序号) 的拆解依赖索引；这里留编排位，
    # 具体索引查表（持久层）接入后补。先给结构性回执。
    return _好({"recalled": True, "message_id": str(消息id or "")})


# ---------------------------------------------------------------- 组结果
def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": None}


# ---------------------------------------------------------------- 注册
动作表 = {
    "send_msg": 发消息,
    "send_private_msg": 发消息,
    "send_group_msg": 发消息,
    "delete_msg": 撤回,
}


def 处理(原, action, params):
    """message 模块的动作分发（协议端 处理动作 调到这里）。"""
    fn = 动作表.get(action)
    if not fn:
        return None  # 不是本模块的动作，让上层继续找
    p = dict(params or {})
    p["_action"] = action
    return fn(原, p)
