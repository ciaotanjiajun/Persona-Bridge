#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""highway.py —— QQ highway 上传传输 + media 动作（Python 常变层，A1 彻底派）。

对照 Rust actions/media.rs。highway 是 QQ 的二进制上传协议：
  帧 = b'(' + 头长(4字节BE) + 体长(4字节BE) + 头(protobuf) + 体(裸字节) + b')'
  走 TCP + HTTP POST（htcmd=0x6FF0087），上传主机从 高速会话(HttpConn.0x6ff_501) 拿。

A1：highway 帧协议全在 Python（组头/打包帧/发一帧/解帧），不走编译物。
"""

import hashlib
import socket
import time

import 造
from 解树 import 树


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


高速命令名 = "HttpConn.0x6ff_501"
高速App号 = 1600001604


def 算md5(数据):
    return hashlib.md5(数据).digest()


def 小端点分(值):
    v = 值 & 0xFFFFFFFF
    return "%d.%d.%d.%d" % (v & 255, (v >> 8) & 255, (v >> 16) & 255, (v >> 24) & 255)


# ================================================================ highway 帧协议（A1 全 Python）
def 组头(uin, 命令号, 总长, 偏移, 块长, 块md5, 文件md5, sig, 扩展, 序号):
    """highway 上传帧头（protobuf）。"""
    基 = [造.变长(1, 1), 造.字节段(2, 文本=str(uin)), 造.字节段(3, 文本="PicUp.DataUp")]
    if 序号:
        基.append(造.变长(4, 序号))
    基 += [造.变长(5, 0), 造.变长(6, 高速App号), 造.变长(7, 16), 造.变长(8, 命令号)]
    段 = [造.变长(1, 0), 造.含零变长(2, 总长), 造.含零变长(3, 偏移), 造.变长(4, 块长),
          造.变长(5, 0), 造.字节段(6, 数据=bytes(sig)), 造.变长(7, 0),
          造.字节段(8, 数据=bytes(块md5)), 造.字节段(9, 数据=bytes(文件md5)),
          造.变长(10, 0), 造.变长(13, 0)]
    登录 = 造.拼(造.变长(1, 8), 造.变长(3, 高速App号))
    出 = [造.字节段(1, 数据=造.拼(*基)), 造.字节段(2, 数据=造.拼(*段)),
          造.字节段(3, 数据=bytes(扩展)), 造.字节段(5, 数据=登录)]
    return 造.拼(*出)


def 打包帧(头, 体):
    """highway 帧：'(' + 头长BE + 体长BE + 头 + 体 + ')'。"""
    return (b"(" + len(头).to_bytes(4, "big") + len(体).to_bytes(4, "big")
            + 头 + 体 + b")")


def 解帧(数据):
    """highway 回包帧 → (头, 体) 或 None。"""
    if len(数据) < 10 or 数据[0:1] != b"(":
        return None
    头长 = int.from_bytes(数据[1:5], "big")
    体长 = int.from_bytes(数据[5:9], "big")
    if len(数据) < 9 + 头长 + 体长:
        return None
    return 数据[9:9 + 头长], 数据[9 + 头长:9 + 头长 + 体长]


def 发一帧(ip, 口, uin, 帧, 超时秒=40):
    """TCP + HTTP POST 发一个 highway 帧，回体段。"""
    址 = (str(ip), int(口))
    套 = socket.create_connection(址, timeout=超时秒)
    try:
        套.settimeout(超时秒)
        头文 = ("POST /cgi-bin/httpconn?htcmd=0x6FF0087&uin=%s HTTP/1.1\r\n"
                "Host: %s\r\nConnection: keep-alive\r\nAccept-Encoding: identity\r\n"
                "User-Agent: Mozilla/5.0 (compatible; MSIE 10.0; Windows NT 6.2)\r\n"
                "Content-Type: application/octet-stream\r\nContent-Length: %d\r\n\r\n"
                % (uin, ip, len(帧)))
        套.sendall(头文.encode() + 帧)
        收 = b""
        while True:
            块 = 套.recv(65536)
            if not 块:
                break
            收 += 块
            pos = 收.find(b"\r\n\r\n")
            if pos >= 0 and len(收) > pos + 4:
                break
        pos = 收.find(b"\r\n\r\n")
        if pos < 0:
            raise RuntimeError("highway 回包没有 \\r\\n\\r\\n")
        头段 = 收[:pos].decode("utf-8", "replace")
        体段 = 收[pos + 4:]
        长短 = 0
        for 行 in 头段.split("\n"):
            if 行.lower().startswith("content-length:"):
                try:
                    长短 = int(行.split(":", 1)[1].strip())
                except ValueError:
                    长短 = 0
        while len(体段) < 长短:
            块 = 套.recv(65536)
            if not 块:
                break
            体段 += 块
        return 体段
    finally:
        套.close()


# ================================================================ 高速会话 + 上传动作
def 组会话请求():
    连 = [造.变长(3, 16), 造.变长(4, 1), 造.变长(6, 3)]
    for x in (1, 5, 10, 21):
        连.append(造.变长(7, x))
    连 += [造.变长(9, 2), 造.变长(10, 9), 造.变长(11, 8), 造.字节段(15, 文本="1.0.1")]
    return 造.字节段(1281, 数据=造.拼(*连))


def 高速会话(原, _params=None):
    """q_highway_session —— HttpConn.0x6ff_501 拿 sigSession + 上传服务器。"""
    外壳 = 组会话请求()
    r = 原.调("发包", {"cmd": 高速命令名, "body_hex": 外壳.hex(), "超时": 10.0, "裸": True})
    根 = 造.解包(r.get("正文_hex", ""))
    内_bytes = next((f.get("值") for f in 根.全部字段() if f.get("字段号") == 1281), None)
    if not 内_bytes:
        return _错(1500, "高速会话没给 #1281")
    内 = 造.解包(内_bytes)
    sig = bytes.fromhex(内.取bytes_hex(1) or "")
    if not sig:
        return _错(1500, "高速会话没给 sigSession")
    服务器 = []
    for f in 内.全部字段():
        if f.get("字段号") != 3:
            continue
        种 = 造.解包(f.get("值") or "")
        if not 种 or (种.取varint(1) or 0) != 1:   # 只认 PicUp serviceType=1
            continue
        for g in 种.全部字段():
            if g.get("字段号") != 2:
                continue
            址 = 造.解包(g.get("值") or "")
            if not 址:
                continue
            f2 = 址.取字段(2)
            ip = 小端点分(f2.get("值") or 0) if f2 else ""
            口 = 址.取varint(3) or 0
            if 0 < 口 <= 65535:
                服务器.append({"ip": ip, "port": 口})
    if not 服务器:
        return _错(1500, "高速会话没给服务器")
    return _好({
        "sigSession": list(sig),
        "sessionKey": list(bytes.fromhex(内.取bytes_hex(2) or "")),
        "servers": 服务器,
    })


def _readfile(路径):
    with open(路径, "rb") as fh:
        数据 = fh.read()
    if not 数据:
        raise RuntimeError("文件是空的")
    return 数据


def 试传一帧(原, params):
    """q_highway_try —— 试传一帧（cmdId=90 头像）。"""
    路 = params.get("file") or params.get("path") or ""
    if not 路:
        return _错(1400, "缺 file")
    try:
        数据 = _readfile(路)
    except Exception as e:                                        # noqa: BLE001
        return _错(1404, "读不到文件：%s" % e)
    会话 = 高速会话(原)
    if 会话.get("status") != "ok":
        return 会话
    d = 会话["data"]
    sig = bytes(d.get("sigSession") or [])
    服务器 = d.get("servers") or []
    uin = int(原.调("取自己账号") or 0)
    cmd_id = params.get("cmdId") or 90
    文件md5 = 算md5(数据)
    头 = 组头(uin, cmd_id, len(数据), 0, len(数据), 文件md5, 文件md5, sig, b"", 0)
    帧 = 打包帧(头, 数据)
    错们 = []
    for s in 服务器:
        try:
            体段 = 发一帧(s["ip"], s["port"], uin, 帧, 40)
            回头, _ = 解帧(体段) or (None, None)
            if 回头 is None:
                错们.append("%s:%s 回包不是 highway 帧" % (s["ip"], s["port"]))
                continue
            根 = 造.解包(回头.hex())
            错误码 = 根.取varint(3) or 0
            if 错误码 == 0:
                return _好({"ip": s["ip"], "port": s["port"], "字节": len(数据)})
            错们.append("%s:%s errorCode=%s" % (s["ip"], s["port"], 错误码))
        except Exception as e:                                    # noqa: BLE001
            错们.append("%s:%s %s" % (s["ip"], s["port"], e))
    return _错(1500, "试传失败：%s" % " | ".join(错们))


def 分片上传(原, 数据, cmd_id, sig=b"", 扩展=b"", 分块大小=1024 * 512):
    """highway 通用分片上传：文件切块循环发一帧到传完。返回 (ok, 错误/结果)。

    复用 高速会话/组头/打包帧/发一帧/解帧。小文件单帧、大文件多帧。
    """
    会话 = 高速会话(原)
    if 会话.get("status") != "ok":
        return False, 会话.get("message") or "高速会话失败"
    d = 会话["data"]
    sig = sig or bytes(d.get("sigSession") or [])
    服务器 = d.get("servers") or []
    if not 服务器:
        return False, "高速会话没给服务器"
    uin = int(原.调("取自己账号") or 0)
    文件md5 = 算md5(数据)
    总长 = len(数据)
    错们 = []
    for s in 服务器:
        try:
            偏移 = 0
            序号 = 0
            while 偏移 < 总长:
                块 = 数据[偏移:偏移 + 分块大小]
                块md5 = 算md5(块)
                头 = 组头(uin, cmd_id, 总长, 偏移, len(块), 块md5, 文件md5, sig, 扩展, 序号)
                帧 = 打包帧(头, 块)
                体段 = 发一帧(s["ip"], s["port"], uin, 帧, 40)
                回头, _ = 解帧(体段) or (None, None)
                if 回头 is None:
                    return False, "%s:%s 回包不是 highway 帧" % (s["ip"], s["port"])
                根 = 造.解包(回头.hex())
                错误码 = 根.取varint(3) or 0
                if 错误码 != 0:
                    错们.append("%s:%s errorCode=%s" % (s["ip"], s["port"], 错误码))
                    break
                偏移 += len(块)
                序号 += 1
            else:
                return True, {"ip": s["ip"], "port": s["port"], "字节": 总长, "块数": 序号}
        except Exception as e:                                    # noqa: BLE001
            错们.append("%s:%s %s" % (s["ip"], s["port"], e))
    return False, "分片上传失败：%s" % " | ".join(错们)


def _pic_format(后缀):
    return {"png": 1000, "jpg": 1001, "jpeg": 1001, "gif": 1002, "bmp": 1003}.get(后缀.lower(), 1000)


def _量尺寸(数据):
    """png/gif 头部直读宽高，其余回 (0,0)。"""
    import struct
    if len(数据) > 24 and 数据[:8] == b"\x89PNG\r\n\x1a\n":
        宽 = struct.unpack(">I", 数据[16:20])[0]
        高 = struct.unpack(">I", 数据[20:24])[0]
        return 宽, 高
    if len(数据) > 10 and 数据[:6] in (b"GIF87a", b"GIF89a"):
        宽 = struct.unpack("<H", 数据[6:8])[0]
        高 = struct.unpack("<H", 数据[8:10])[0]
        return 宽, 高
    return 0, 0


def 看图(路径):
    """读图片文件 → {size,md5,sha1,name,width,height,pic_format}。"""
    import hashlib, os
    with open(路径, "rb") as _f: 数据 = _f.read()
    if not 数据:
        raise RuntimeError("文件是空的")
    宽, 高 = _量尺寸(数据)
    后缀 = os.path.splitext(路径)[1].lstrip(".")
    return {
        "path": os.path.abspath(路径), "size": len(数据),
        "md5": hashlib.md5(数据).digest(), "sha1": hashlib.sha1(数据).digest(),
        "name": os.path.basename(路径), "width": 宽, "height": 高,
        "pic_format": _pic_format(后缀),
    }


def _附加业务信息(群号, 语音=False):
    """NTV2ExtBizInfo：1 pic · 2 video · 3 ptt。"""
    if 语音:
        语音块 = 造.字节段(11, 数据=bytes([0x08, 0x00, 0x38, 0x00]))
        if 群号:
            语音块 += 造.字节段(13, 数据=bytes([0x9a, 0x01, 0x07, 0xaa, 0x03, 0x04, 0x08, 0x08, 0x12, 0x00]))
        图 = 造.字节段(2, 文本="语音")
        视频 = 造.字节段(1, 数据=b"")
        return 造.字节段(1, 数据=图) + 造.字节段(2, 数据=视频) + 造.字节段(3, 数据=语音块)
    摘要 = b"\xe5\x9b\xbe\xe7\x89\x87"   # "图片"
    图 = 造.变长(1, 0) + 造.字节段(2, 数据=摘要)
    扩展 = 造.变长(1, 0) + 造.字节段(9, 数据=摘要)
    if 群号:
        图 += 造.字节段(12, 数据=扩展)
    else:
        图 += 造.字节段(11, 数据=b"")
    视频 = 造.字节段(1, 数据=b"")
    语音 = 造.字节段(1, 数据=b"") + 造.字节段(2, 数据=b"") + 造.字节段(3, 数据=b"")
    return 造.字节段(1, 数据=图) + 造.字节段(2, 数据=视频) + 造.字节段(3, 数据=语音)


def 构造图片上传请求(图, 群号, 对方uid, 语音=False, 时长=0, 秒传=True, 客户端随机=0):
    """NTV2UploadRichMediaReq 正文（照 media.rs 构造请求 117-205）。"""
    文件类型 = 造.变长(1, 3 if 语音 else 1) + 造.变长(2, 0 if 语音 else 图["pic_format"]) + 造.变长(3, 0) + 造.变长(4, 1 if 语音 else 0)
    文件信息 = (造.变长(1, 图["size"])
                + 造.字节段(2, 文本=图["md5"].hex())
                + 造.字节段(3, 文本=图["sha1"].hex())
                + 造.字节段(4, 文本=图["name"])
                + 造.字节段(5, 数据=文件类型)
                + 造.变长(6, 0 if 语音 else 图["width"])
                + 造.变长(7, 0 if 语音 else 图["height"])
                + 造.变长(8, 时长 if 语音 else 0)
                + 造.变长(9, 0 if 语音 else 1))
    上传项 = 造.字节段(1, 数据=文件信息) + 造.变长(2, 0)
    场景 = 造.变长(101, 2) + 造.变长(102, 3 if 语音 else 1) + 造.变长(200, 2 if 群号 else 1)
    if 群号:
        g = 造.变长(1, 群号)
        场景 += 造.字节段(202, 数据=g)
    else:
        c = 造.变长(1, 2) + 造.字节段(2, 文本=对方uid or "")
        场景 += 造.字节段(201, 数据=c)
    common = 造.变长(1, 1) + 造.变长(2, 100)   # common.command=100
    头 = 造.字节段(1, 数据=common) + 造.字节段(2, 数据=场景) + 造.字节段(3, 数据=造.变长(1, 2))
    上传 = (造.字节段(1, 数据=上传项) + 造.变长(2, 1 if 秒传 else 0) + 造.变长(3, 0)
            + 造.变长(4, 客户端随机) + 造.变长(5, 2 if 群号 else 1)
            + 造.字节段(6, 数据=_附加业务信息(群号, 语音)) + 造.变长(7, 0) + 造.变长(8, 0))
    return 造.字节段(1, 数据=头) + 造.字节段(2, 数据=上传)


def 解析上传回包(正文):
    """解 NTV2 上传回包（OidbBase 包装）：秒传命中 / uKey / 上传主机 / 图片元素。

    真机实测回包结构（2026-12-13 对包）：
        根.1=cmd 4549 · 根.2=subcmd 100 · 根.4 = 正文
        正文.1 = 结果块（.1.1.3="success"）
        正文.2 = 上传详情：
            .2.2 图大小 · .2.3 服务器(repeated) · .2.4 凭证(repeated)
            .2.6 = 图片元素块（.2.6.1 = customFace 主体，塞进消息的就是 .2.6 字节）
            .2.8 = 上传凭证（.2.8.29.30 = &rkey= 下载凭证）
        旧实现找 根.2 / .8，字段号层级偏了 → 解不出图元素（2026-12-13 修）。
    """
    根 = 造.解包(正文.hex() if isinstance(正文, (bytes, bytearray)) else 正文 or "")
    # 先剥 OidbBase：正文在 根.字段4（.4），拿不到就当根已是正文
    正文树 = None
    for f in 根.全部字段():
        if f.get("字段号") == 4 and f.get("类型") in ("bytes", "msg"):
            正文树 = 造.解包(f.get("值") or "")
            break
    if 正文树 is None:
        正文树 = 根
    # 上传详情在 正文.字段2
    上传 = None
    for f in 正文树.全部字段():
        if f.get("字段号") == 2 and f.get("类型") in ("bytes", "msg"):
            上传 = 造.解包(f.get("值") or "")
            break
    秒传命中 = False
    uKey = ""
    主机们 = []
    图元素 = ""
    rkey = ""
    if 上传:
        for f in 上传.全部字段():
            号 = f.get("字段号")
            if 号 == 3:                      # 服务器列表（repeated）
                h = 造.解包(f.get("值") or "")
                if h:
                    址 = h.取string(1) or ""
                    口 = h.取varint(2) or 0
                    if 址:
                        主机们.append({"址": 址, "port": 口})
            elif 号 == 4:                    # 上传凭证（repeated），.4.1 里含 uKey
                h = 造.解包(f.get("值") or "")
                if h:
                    uKey = uKey or (h.取bytes_hex(1) or "")
            elif 号 == 6:                    # 图片元素块（塞进消息的就是这个的字节）
                图元素 = f.get("值") or ""
                秒传命中 = True              # 服务端给了图元素 = 图已就绪（秒传/已传）
            elif 号 == 8:                    # 上传凭证块，.8.29.30 = rkey
                h = 造.解包(f.get("值") or "")
                if h:
                    rkey = h.取string(30) or rkey
    return {"秒传命中": 秒传命中, "uKey": uKey, "上传主机": 主机们, "图元素": 图元素}


def 图片申请上传(原, params):
    """q_raw_image_apply —— 群 0x11c4_100 / 私聊 0x11c5_100 申请上传（返回可发的 image 段）。"""
    路 = params.get("path") or params.get("file") or ""
    if not 路:
        return _错(1400, "缺 path")
    try:
        图 = 看图(路)
    except Exception as e:                                        # noqa: BLE001
        return _错(1404, "读不到图片：%s" % e)
    群号 = params.get("group_id") or 0
    对方uid = params.get("user_uid") or ""
    语音 = bool(params.get("voice"))
    秒传 = bool(params.get("try_fast", True))
    import random
    随机 = random.randint(1, 0x7FFFFFFF)
    正文 = 构造图片上传请求(图, 群号, 对方uid, 语音, params.get("duration") or 0, 秒传, 随机)
    命令号 = 0x11c4 if 群号 else 0x11c5
    _包 = 造.构造Oidb(命令号, 100, 正文, 1)     # 保留位=1（uinForm）
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 12.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "图片申请上传被拒：%s" % r.get("文案"))
    解析 = 解析上传回包(bytes.fromhex(r.get("正文_hex", "") or ""))
    return _好({"图片": {k: 图[k] for k in ("size", "name", "width", "height", "pic_format")},
               "秒传命中": 解析["秒传命中"], "uKey": 解析["uKey"],
               "上传主机": 解析["上传主机"], "图元素_hex": 解析["图元素"]})


def 私聊文件直链(原, params):
    """get_private_file_url / oidb_get_private_file_url —— 0xe37_1200 私聊文件直链。"""
    文件id = (params.get("file_id") or params.get("file") or "").strip()
    哈希 = (params.get("file_hash") or params.get("hash") or "").strip()
    if not 文件id:
        return _错(1400, "缺 file_id（私聊文件消息里的 fileUuid）")
    自号 = int(原.调("取自己账号") or 0)
    自己 = 原.调("取uid", {"uin": 自号}) or ""
    if not 自己:
        return _错(1404, "还不知道自己的 uid")
    内 = (造.字节段(10, 文本=自己) + 造.字节段(20, 文本=文件id) + 造.变长(30, 2))
    if 哈希:
        内 += 造.字节段(60, 文本=哈希)
    内 += 造.变长(601, 0)
    体 = (造.变长(1, 1200) + 造.变长(2, 1) + 造.字节段(14, 数据=内)
          + 造.变长(101, 3) + 造.变长(102, 103) + 造.变长(200, 1)
          + 造.字节段(99999, 数据=bytes([0, 0, 0, 0])))
    _包 = 造.构造Oidb(3639, 1200, 体, 0)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "私聊直链被拒（业务码=%s）" % r.get("业务码"))
    根 = 造.解包(r.get("正文_hex", ""))
    服务端, 端口, 路径 = "", 0, ""
    for f in 根.全部字段():
        if f.get("字段号") != 14 or f.get("类型") not in ("bytes", "msg"):
            continue
        里 = 造.解包(f.get("值") or "")
        for g in (里.全部字段() if 里 else []):
            if g.get("字段号") != 30:
                continue
            结果 = 造.解包(g.get("值") or "")
            if 结果:
                服务端 = 结果.取string(20) or ""
                端口 = 结果.取varint(40) or 0
                路径 = 结果.取string(50) or ""
    if not 服务端 or not 端口 or not 路径:
        return _错(1500, "回包缺 server/port/url")
    return _好({"url": "http://%s:%s%s&isthumb=0" % (服务端, 端口, 路径)})


def 图片OCR(原, params):
    """oidb_image_ocr —— 0xe07_0（服务端自己拉图识别）。"""
    址 = (params.get("url") or params.get("image_url") or params.get("file") or "").strip()
    if not 址.startswith("http"):
        return _错(1400, "缺 url（要服务端能下载的图片直链 http(s)://）")
    内 = (造.字节段(1, 文本=址) + 造.字节段(10, 数据=b"") + 造.字节段(11, 数据=b"")
          + 造.字节段(12, 数据=b"") + 造.字节段(13, 数据=b"") + 造.字节段(14, 数据=b"") + 造.变长(15, 0))
    体 = 造.变长(1, 1) + 造.变长(2, 0) + 造.变长(3, 1) + 造.字节段(10, 数据=内)
    _包 = 造.构造Oidb(3591, 0, 体, 0)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 20.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "OCR 被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    业务码, 说明, 正文2 = 0, "", b""
    for f in 根.全部字段():
        if f.get("字段号") == 1 and f.get("类型") in ("varint",):
            业务码 = int(f.get("值") or 0)
        elif f.get("字段号") == 2:
            说明 = str(f.get("值") or "")
        elif f.get("字段号") == 10 and f.get("类型") in ("bytes", "msg"):
            正文2 = bytes.fromhex(f.get("值") or "") if f.get("类型") == "bytes" else b""
    if 业务码:
        return _错(业务码, "OCR 被拒：%s" % 说明)
    结果 = 造.解包(正文2.hex() if 正文2 else "")
    条们, 语言 = [], ""
    for f in (结果.全部字段() if 结果 else []):
        if f.get("字段号") == 2:
            语言 = str(f.get("值") or "")
        if f.get("字段号") == 1 and f.get("类型") in ("bytes", "msg"):
            条 = 造.解包(f.get("值") or "")
            if not 条:
                continue
            文本 = 条.取string(1) or ""
            置信 = 条.取varint(2) or 0
            点们 = []
            for g in 条.全部字段():
                if g.get("字段号") == 3 and g.get("类型") in ("bytes", "msg"):
                    多 = 造.解包(g.get("值") or "")
                    for h in (多.全部字段() if 多 else []):
                        if h.get("字段号") == 1 and h.get("类型") in ("bytes", "msg"):
                            点 = 造.解包(h.get("值") or "")
                            if 点:
                                点们.append({"x": 点.取varint(1) or 0, "y": 点.取varint(2) or 0})
            条们.append({"text": 文本, "confidence": 置信, "coordinates": 点们})
    return _好({"条目": 条们, "语言": 语言})


私聊文件头限 = 10002432   # md510MCheckSum 算的是前 0x98A000 字节的 md5，不是 10^7（NRM #157 实测）


def _私聊上传主机(上):
    """私聊文件上传主机（照 NRM uploadPrivate 的选主机链，逐字段对齐）。

    新服务器只填 rtpMediaPlatformUploadAddress(#210 首条)：取它的 inIP/inPort(#3/#4)
    —— 内网地址，highway PUT 实际要连的就是它；IP 是小端打包 32 位（小端点分）。
    旧服务器回退字符串字段：uploadIp(#60) → uploadDomain(#70) → uploadIpList(#130 首条)
    → uploadHttpsDomain(#150，配 uploadHttpsPort #140) → uploadDns(#160)，端口 uploadPort(#80)。
    """
    条们 = 上.重复(210) or []
    if 条们 and isinstance(条们[0], 树):
        里 = 条们[0]
        ip = 里.取varint(3) or 0
        if ip:
            return 小端点分(ip), (里.取varint(4) or 0)
    主机 = 上.取string(60) or 上.取string(70) or ""
    if not 主机:
        for f in 上.全部字段():
            if f.get("字段号") == 130 and f.get("类型") in ("bytes", "msg"):
                try:
                    主机 = bytes.fromhex(f.get("值") or "").decode("utf-8", "ignore")
                except Exception:                                # noqa: BLE001
                    主机 = ""
                if 主机:
                    break
    if not 主机:
        域 = 上.取string(150) or ""
        if 域:
            return 域, (上.取varint(140) or 0)
        主机 = 上.取string(160) or ""
    return 主机, (上.取varint(80) or 0)


def 上传私聊文件(原, params):
    """upload_private_file —— 私聊传文件四步（照 NRM group-file.ts uploadPrivate + message.ts sendC2cFile）：

    1. 0xE37_1700 申请（拿 uuid / uploadKey / 上传主机 / 秒传标记）
    2. highway commandId=95 分片传字节（秒传命中则跳过）
    3. 0xE37_800 收尾（拿下载路由 metadata，进消息的 FileExtra.field6）
    4. PbSendMsg(trans0x211 + msgContent FileExtra) 把文件发成私聊消息

    与群文件上传（上传群文件）的关键差别：highway 命令号 95（群是 71）、
    扩展里 busiBuff 不带 busId、收尾在 0xE37_800（群是 0x6d9_4）、
    文件消息走 trans0x211 路由（群文件走 0x6d9_4 publish，不走 PbSendMsg）。
    """
    路 = params.get("file") or params.get("path") or ""
    用户号 = params.get("user_id")
    if not 路 or 用户号 is None:
        return _错(1400, "缺 user_id / file")
    try:
        数据 = _readfile(路)
    except Exception as e:                                        # noqa: BLE001
        return _错(1404, "本地找不到这个文件：%s" % e)
    if not 数据:
        return _错(1400, "文件是空的")
    md5 = 算md5(数据)
    sha1 = hashlib.sha1(数据).digest()
    头md5 = 算md5(数据[:私聊文件头限])
    名字 = params.get("name") or 路.replace("\\", "/").rsplit("/", 1)[-1]
    大小 = len(数据)

    自号 = int(原.调("取自己账号") or 0)
    自己uid = 原.调("取uid", {"uin": 自号}) or ""
    对方uid = 原.调("取uid", {"uin": 用户号}) or ""
    if not 自己uid:
        return _错(1500, "还不知道自己的 uid")
    if not 对方uid:
        return _错(1404, "还不知道对方 uid（先让 TA 发条消息）")

    # ---- 第 1 步：0xE37_1700 申请 ----
    包 = 造.构造私聊文件上传申请(自己uid, 对方uid, 名字, 大小, sha1, md5, 头md5)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 15.0, "裸": False})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "私聊文件申请被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    上 = 根.取子(19)
    if not 上:
        return _错(1500, "私聊文件申请回包没有 upload 块")
    申请码 = 上.取varint(10) or 0
    if 申请码:
        return _错(申请码, "私聊文件申请被拒：%s" % (上.取string(20) or ""))
    文件id = 上.取string(90) or ""
    if not 文件id:
        return _错(1500, "私聊文件申请回包没有 uuid")
    文件hash = 上.取string(200) or ""
    已存在 = (上.取varint(110) or 0) != 0
    upload_key = bytes.fromhex(上.取bytes_hex(220) or 上.取bytes_hex(100) or "")
    主机, 端口 = _私聊上传主机(上)

    # ---- 第 2 步：highway commandId=95 传字节（秒传命中则跳过）----
    if not 已存在:
        if not 主机 or not 端口:
            return _错(1500, "私聊文件申请回包没有上传主机")
        扩展 = 造.组私聊文件扩展(名字, 大小, md5, sha1, 文件id, upload_key, 自号, 主机, 端口)
        ok, 结果 = 分片上传(原, 数据, 95, 扩展=扩展, 分块大小=1024 * 1024)
        if not ok:
            return _错(1500, "传私聊文件字节失败：%s" % 结果)

    # ---- 第 3 步：0xE37_800 收尾（metadata 进 FileExtra.field6）----
    包 = 造.构造私聊文件收尾(自己uid, 对方uid, 文件id, 文件hash)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 15.0, "裸": False})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "私聊文件收尾被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    里 = 根.取子(10)
    元 = 里.取子(30) if 里 else None
    if not 元:
        return _错(1500, "私聊文件收尾回包没有 metadata")
    元数据 = {"field3": 元.取varint(3) or 0,
              "field100": bytes.fromhex(元.取bytes_hex(100) or ""),
              "field101": bytes.fromhex(元.取bytes_hex(101) or ""),
              "field110": 元.取varint(110) or 0,
              "timestamp1": 元.取varint(130) or 0}

    # ---- 第 4 步：PbSendMsg(trans0x211 + msgContent FileExtra) 发文件消息 ----
    import random
    now = int(time.time())
    包 = 造.构造私聊文件消息(对方uid, 文件id, 名字, 大小, md5, 文件hash, 元数据, 自己uid,
                        random.randint(1, 0x7FFFFFFF), random.randint(1, 0x7FFFFFFF), now)
    # PbSendMsg 回包是 SendMessageResponse，不是 OidbBase —— 裸收整包自己解 result。
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 15.0, "裸": True})
    回执 = 造.解发送回包(bytes.fromhex(r.get("正文_hex", "") or ""))
    if 回执.get("result", 0) != 0:
        return _错(1500, "文件消息发送失败 result=%s %s" % (回执.get("result"), 回执.get("errMsg") or ""))
    序号 = 回执.get("私聊序号") or 0
    return _好({"file_id": 文件id, "file_hash": 文件hash,
               "message_id": str(序号), "time": 回执.get("时间") or now,
               "已存在": 已存在, "大小": 大小})


def 闪传发文件(原, params):
    """send_group_flash / q_flash_group —— 闪传发文件（highway）。"""
    # TODO 翻译缺口：闪传文件 highway 上传编排
    return _错(1500, "未实现：闪传发文件")


def 裸发包(原, params):
    """q_raw_send —— 调试用裸发包：透传 cmd/body_hex 拿原始响应 hex。

    供协议字段纯试错调参（BDH/闪传等冷门协议），不猜字段号、拿真机回包反推。
    """
    cmd = params.get("cmd") or ""
    body_hex = params.get("body_hex") or params.get("body") or ""
    if not cmd:
        return _错(1400, "缺 cmd")
    r = 原.调("发包", {"cmd": cmd, "body_hex": body_hex,
                       "超时": float(params.get("超时") or 12.0),
                       "裸": bool(params.get("裸", True))})
    return _好({"正文_hex": r.get("正文_hex", ""), "业务码": r.get("业务码", 0),
                "文案": r.get("文案", "")})


def 裸解包(原, params):
    """q_raw_parse —— 调试用解包：hex → 逐字段树（含嵌套），供看真机回包结构。"""
    hx = params.get("正文_hex") or params.get("hex") or ""
    if not hx:
        return _错(1400, "缺 正文_hex")
    根 = 造.解包(hx)
    出 = []

    def _walk(树, d):
        for x in (树.全部字段() if 树 else []):
            out = {"号": x.get("字段号"), "类型": x.get("类型"), "值": x.get("值")}
            出.append((d, out))
            if x.get("类型") in ("bytes", "msg") and x.get("值"):
                try:
                    _walk(造.解包(x.get("值") or ""), d + 1)
                except Exception:                                # noqa: BLE001
                    pass

    _walk(根, 0)
    return _好({"字段": [{"深": d, **o} for d, o in 出]})


# ================================================================ 注册
动作表 = {
    "q_raw_send": 裸发包,
    "q_raw_parse": 裸解包,
    "q_highway_session": 高速会话,
    "q_highway_try": 试传一帧,
    "q_raw_image_apply": 图片申请上传,
    "oidb_image_ocr": 图片OCR,
    "get_private_file_url": 私聊文件直链,
    "oidb_get_private_file_url": 私聊文件直链,
    "upload_private_file": 上传私聊文件,
    "send_group_flash": 闪传发文件,
    "q_flash_group": 闪传发文件,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
