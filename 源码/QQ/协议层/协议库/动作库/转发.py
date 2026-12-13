#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""forward.py —— QQ 合并转发 + 卡片(Python 常变层)。

对照 Rust actions/forward.rs。发合并转发(长消息上传 + richMsg XML 卡)、
LightApp 卡片(deflate)、图文 ark(0xdc2_34)、ark 推荐卡(0x8b7_5 / 0x12b6_0)。
A1 彻底派：gzip/zlib/deflate 全用 Python 标准库,不走编译物。
"""

import gzip
import time
import uuid
import zlib

import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def _deflate(data):
    o = zlib.compressobj(6, zlib.DEFLATED, -15)
    return o.compress(data) + o.flush()


def _gzip(data):
    return gzip.compress(data)


def _zlib(data):
    return zlib.compress(data)


def _随机号():
    纳 = int(time.time() * 1e9)
    return (纳 ^ (纳 << 13)) & 0x7FFFFFFF


def _uuid():
    return str(uuid.uuid4())


def _xml转义(s):
    s = str(s)
    return (s.replace("&", "&").replace("<", "<")
            .replace(">", ">").replace(chr(34), chr(38)+"quot;")
            .replace(chr(39), chr(38)+"apos;"))


def _节点元素(内容):
    """内容(文本/段数组) -> (元素们, 丢数, 预览们)。"""
    段们, 丢, 预览 = [], 0, []
    if isinstance(内容, str):
        if 内容:
            段们.append(造.文本元素(内容))
            预览.append(内容)
        return 段们, 丢, 预览
    if isinstance(内容, list):
        for 段 in 内容:
            if isinstance(段, str):
                if 段:
                    段们.append(造.文本元素(段))
                    预览.append(段)
                continue
            类 = (段 or {}).get("type") or ""
            数据 = (段 or {}).get("data") or {}
            if 类 == "text":
                文 = 数据.get("text") or ""
                if 文:
                    段们.append(造.文本元素(文))
                    预览.append(文)
            else:
                丢 += 1
    return 段们, 丢, 预览


def _构造节点体(昵称, uin, uid, 自己uid, 元素们):
    """转发节点体三层：#1 头 / #2 内容头(msgType=9) / #3 消息体。"""
    头 = 造.拼(造.变长(1, uin))
    if uid:
        头 = 造.拼(头, 造.字节段(2, 文本=uid))
    if 自己uid:
        头 = 造.拼(头, 造.字节段(6, 文本=自己uid))
    名 = 造.字节段(6, 文本=昵称)
    头 = 造.拼(头, 造.字节段(7, 数据=名))
    时间 = int(time.time())
    内容头 = 造.拼(造.变长(1, 9), 造.变长(2, 4), 造.变长(4, _随机号()),
                   造.变长(5, _随机号() % 9000000 + 1000000), 造.变长(6, 时间))
    元素区 = b"".join(造.字节段(2, 数据=e) for e in 元素们)
    富文本 = 造.字节段(1, 数据=元素区)
    消息体 = 造.字节段(1, 数据=富文本)
    return 造.拼(造.字节段(1, 数据=头), 造.字节段(2, 数据=内容头), 造.字节段(3, 数据=消息体))


def _上传长消息(原, 体们, 群号, 对方uid, 自己uid):
    """SsoSendLongMsg 上传节点拿 resId。载荷 #2{1 MultiMsg, 2{节点}} -> gzip -> info。"""
    节点集 = b"".join(造.字节段(1, 数据=n) for n in 体们)
    载荷内 = 造.拼(造.字节段(1, 文本="MultiMsg"), 造.字节段(2, 数据=节点集))
    载荷 = 造.字节段(2, 数据=载荷内)
    压 = _gzip(载荷)
    if 群号:
        uid段 = 造.字节段(2, 文本=自己uid)
        info = 造.拼(造.变长(1, 3), 造.字节段(2, 数据=uid段), 造.变长(3, 群号), 造.字节段(4, 数据=压))
    else:
        uid段 = 造.字节段(2, 文本=对方uid)
        info = 造.拼(造.变长(1, 1), 造.字节段(2, 数据=uid段), 造.字节段(4, 数据=压))
    设置 = 造.拼(造.含零变长(1, 4), 造.含零变长(2, 1), 造.含零变长(3, 7), 造.含零变长(4, 0))
    体 = 造.拼(造.字节段(2, 数据=info), 造.字节段(15, 数据=设置))
    r = 原.调("发包", {"cmd": 造.命令名_发长消息, "body_hex": 体.hex(), "超时": 15.0, "裸": True})
    根 = 造.解包(r.get("正文_hex", ""))
    内 = 造.解包(next((f.get("值") for f in 根.全部字段() if f.get("字段号") == 2), "") or "")
    if not 内:
        raise RuntimeError("SsoSendLongMsg 回包解析失败")
    res = 内.取bytes_hex(3) or ""
    if not res:
        raise RuntimeError("SsoSendLongMsg 没给 resId")
    return bytes.fromhex(res).decode("utf-8", "replace") if res else ""


def _构造转发元素(res_id, 段数, 预览们):
    """richMsg(serviceID=35) XML 卡片。"""
    命名 = _uuid()
    源 = _xml转义("聊天记录")
    摘 = _xml转义("查看%s条转发消息" % 段数)
    条们 = "".join('<title color="#777777" size="26">%s</title>' % _xml转义(x) for x in 预览们)
    提示 = _xml转义("[聊天记录]")
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<msg serviceID="35" templateID="1" action="viewMultiMsg" brief="%s" '
           'm_fileName="%s" m_resid="%s" tSum="%s" flag="3"><item layout="1">'
           '<title color="#000000" size="34">%s</title>%s<hr></hr>'
           '<summary color="#808080">%s</summary></item><source name="%s"></source></msg>'
           % (提示, 命名, res_id, 段数, 源, 条们, 摘, 源))
    压 = _zlib(xml.encode())
    数据 = b"\x01" + 压
    rich = 造.拼(造.字节段(1, 数据=数据), 造.变长(2, 35))
    return 造.字节段(12, 数据=rich)


def _构造卡片元素(载荷):
    """LightApp 卡片：#51{ #1: 0x01 + deflate(json) }。"""
    data = b"\x01" + _deflate(载荷.encode())
    lightapp = 造.字节段(1, 数据=data)
    return 造.字节段(51, 数据=lightapp)


def _发消息收尾(原, cmd, body, 超时=12.0):
    """发包 -> 等应答 -> 解回执。"""
    r = 原.调("发包", {"cmd": cmd, "body_hex": body.hex() if isinstance(body, (bytes, bytearray)) else body, "超时": 超时, "裸": True})
    应答 = bytes.fromhex(r.get("正文_hex", ""))
    回执 = 造.解发送回包(应答)
    result = (回执.get("result") or 0)
    if result != 0:
        return _错(result, "被拒(result=%s)" % result)
    序号 = 回执.get("群序号") or 回执.get("私聊序号") or 0
    return _好({"message_id": 序号, "message_seq": 序号})


def 发合并转发(原, params):
    """send_forward_msg —— 两段式：上传节点拿 resId -> 发 richMsg XML 卡。"""
    群号 = params.get("group_id") or 0
    用户号 = params.get("user_id") or 0
    if not 群号 and not 用户号:
        return _错(1400, "缺 group_id 或 user_id")
    节点们 = params.get("messages") or params.get("nodes") or []
    自己号 = int(原.调("取自己账号") or 0)
    自己uid = 原.调("取uid", {"uin": 自己号}) or ""
    对方uid = (原.调("取uid", {"uin": 用户号}) or "") if 用户号 else ""
    体们, 预览们, 丢总数 = [], [], 0
    for 条 in 节点们:
        数据 = (条.get("data") if (条.get("type") == "node") else 条) or {}
        uin = 数据.get("user_id") or 数据.get("uin") or 0
        昵称 = 数据.get("nickname") or 数据.get("name") or str(uin)
        uid = 数据.get("uid") or 数据.get("user_uid") or ""
        内容 = 数据.get("content") or 数据.get("message")
        元素们, 本丢, 本预览 = _节点元素(内容)
        丢总数 += 本丢
        体们.append(_构造节点体(昵称, uin, uid, 自己uid, 元素们))
        预览们.append("".join(本预览)[:60])
    if not 体们:
        return _错(1400, "没有可发的节点")
    try:
        res_id = _上传长消息(原, 体们, 群号, 对方uid, 自己uid)
    except RuntimeError as e:
        return _错(1500, str(e))
    转发元素 = _构造转发元素(res_id, len(体们), 预览们)
    随机 = int(time.time() * 1e9) & 0x7FFFFFFF
    请求 = 造.构造请求多段([转发元素], 群号 or None, 用户号 or None, 对方uid, 随机, 1, 0)
    回执 = _发消息收尾(原, 造.命令名, 请求)
    if 回执.get("status") != "ok":
        return 回执
    data = 回执.get("data") or {}
    序号 = data.get("message_id") or data.get("message_seq") or 0
    提示 = "(跳过 %s 段暂不支持的类型)" % 丢总数 if 丢总数 else ""
    r = _好({"res_id": res_id, "message_id": 序号, "message_seq": 序号,
             "节点数": len(体们), "跳过的段": 丢总数})
    r["message"] = "已发合并转发 %s 条%s" % (len(体们), 提示)
    return r


def 发LightApp卡片(原, params):
    """send_json_card —— LightApp 卡片。"""
    群号 = params.get("group_id") or 0
    用户号 = params.get("user_id") or 0
    if not 群号 and not 用户号:
        return _错(1400, "缺 group_id 或 user_id")
    载荷 = params.get("json") or params.get("data") or params.get("content") or ""
    if not 载荷:
        return _错(1400, "缺 json")
    对方uid = (原.调("取uid", {"uin": 用户号}) or "") if 用户号 else ""
    if 用户号 and not 对方uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 用户号)
    元素 = _构造卡片元素(载荷)
    随机 = int(time.time() * 1e9) & 0x7FFFFFFF
    请求 = 造.构造请求多段([元素], 群号 or None, 用户号 or None, 对方uid, 随机, 1, 0)
    return _发消息收尾(原, 造.命令名, 请求)


def _图文ark封包(目标, 私聊, 标题, 描述, 摘要, 跳转, 预览):
    内容 = 造.拼(造.变长(1, 1), 造.字节段(10, 文本=标题), 造.字节段(11, 文本=描述),
                 造.字节段(12, 文本=摘要), 造.字节段(13, 文本=跳转), 造.字节段(14, 文本=预览))
    卡 = 造.拼(造.变长(1, 100446242), 造.变长(2, 1), 造.变长(3, 0),
               造.字节段(5, 数据=造.变长(1, 1)), 造.变长(11, 目标), 造.字节段(12, 数据=内容))
    元 = 造.字节段(1, 数据=卡)
    meta = 造.拼(造.变长(1, 0 if 私聊 else 1), 造.变长(2, 目标))
    元 = 造.拼(元, 造.字节段(2, 数据=meta))
    return 造.构造Oidb(0xdc2, 34, 元, 0)


def 发图文ark(原, params):
    """send_tuwen_ark —— 0xdc2_34。"""
    群号 = params.get("group_id") or 0
    用户号 = params.get("user_id") or 0
    if not 群号 and not 用户号:
        return _错(1400, "缺 group_id 或 user_id")
    标题 = params.get("title") or ""
    跳转 = params.get("jump_url") or ""
    if not 标题:
        return _错(1400, "缺 title")
    if not 跳转:
        return _错(1400, "缺 jump_url")
    描述 = params.get("desc") or ""
    摘要 = params.get("summary") or "[分享]"
    预览 = params.get("preview_url") or ("https://tangram-1251316161.file.myqcloud.com/files/"
                                         "20210721/e50a8e37e08f29bf1ffc7466e1950690.png")
    目标 = 群号 or 用户号
    私聊 = not 群号
    cmd, 外壳 = _图文ark封包(目标, 私聊, 标题, 描述, 摘要, 跳转, 预览)
    try:
        r = 原.调("发包", {"cmd": cmd, "body_hex": 外壳.hex() if isinstance(外壳, (bytes, bytearray)) else 外壳, "超时": 12.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, str(e))
    根 = 造.解包(r.get("正文_hex", ""))
    业务码, 正文 = 0, b""
    for f in 根.全部字段():
        if f.get("字段号") == 3 and f.get("类型") == "varint":
            业务码 = f.get("值") or 0
        elif f.get("字段号") == 4 and f.get("类型") == "bytes":
            正文 = bytes.fromhex(f.get("值") or "")
    if 业务码:
        return _错(业务码, "0xdc2_34 被拒(业务码=%s)" % 业务码)
    结果树 = 造.解包(正文.hex())
    错们 = []
    for f in (结果树.全部字段() if 结果树 else []):
        if f.get("字段号") == 1:
            条 = 造.解包(f.get("值") or "")
            码 = (条.取varint(4) if 条 else 0) or 0
            文 = (条.取string(5) if 条 else "") or ""
            if 码:
                错们.append({"errorCode": 码, "errorMessage": 文})
    if 错们:
        return _错(1500, "图文卡片被拒：%s" % 错们, {"results": 错们})
    r2 = _好(None)
    r2["message"] = "已发图文 ark 卡片"
    return r2


def 取ark推荐卡(原, params):
    """send_ark_share / send_group_ark_share / share_group_ex —— 0x8b7_5 群 / 0x12b6_0 私聊。"""
    群号 = params.get("group_id") or 0
    用户号 = params.get("user_id") or 0
    if not 群号 and not 用户号:
        return _错(1400, "缺 group_id 或 user_id")
    if 群号:
        体 = 造.拼(造.变长(1, 1), 造.变长(2, 群号), 造.变长(5, 1))
        _包 = 造.构造Oidb(0x8b7, 5, 体, 0)
        目标字段 = 5
    else:
        phone = params.get("phone_number") or ""
        jump = params.get("jump_url") or ""
        体 = 造.拼(造.变长(1, 用户号), 造.字节段(2, 文本=phone), 造.字节段(3, 文本=jump))
        _包 = 造.构造Oidb(0x12b6, 0, 体, 0)
        目标字段 = 1
    try:
        r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 12.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, str(e))
    根 = 造.解包(r.get("正文_hex", ""))
    业务码, 正文 = 0, b""
    for f in 根.全部字段():
        if f.get("字段号") == 3 and f.get("类型") == "varint":
            业务码 = f.get("值") or 0
        elif f.get("字段号") == 4 and f.get("类型") == "bytes":
            正文 = bytes.fromhex(f.get("值") or "")
    if 业务码:
        return _错(业务码, "取 ark 被拒(业务码=%s)" % 业务码)
    内 = 造.解包(正文.hex())
    json串 = ""
    for f in (内.全部字段() if 内 else []):
        if f.get("字段号") == 目标字段 and f.get("类型") == "bytes":
            json串 = bytes.fromhex(f.get("值") or "").decode("utf-8", "replace")
            break
    r2 = _好({"arkMsg": json串})
    r2["message"] = "已生成 ark payload(不发送)"
    return r2


# ================================================================ 注册(OneBot 标准名 + 别名)
动作表 = {
    "send_forward_msg": 发合并转发,
    "send_json_card": 发LightApp卡片,
    "send_tuwen_ark": 发图文ark,
    "send_ark_share": 取ark推荐卡,
    "send_group_ark_share": 取ark推荐卡,
    "share_group_ex": 取ark推荐卡,
    # 保留旧 forward.py 的两个(闪传列表在 flash.py,这里不重复)
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
