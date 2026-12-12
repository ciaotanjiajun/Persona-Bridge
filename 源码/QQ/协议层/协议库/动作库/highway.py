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


def 图片申请上传(原, params):
    """q_raw_image_apply —— NTV2UploadRichMediaReq 申请上传（返回可发的 image 段）。"""
    # TODO 翻译缺口：NTV2 图片上传申请（media.构造请求/解析上传回包）—— 细节见 media.rs 117-244
    return _错(1500, "未实现：图片申请上传（NTV2 上传编排）")


def 私聊文件直链(原, params):
    """get_private_file_url / oidb_get_private_file_url —— 私聊文件直链。"""
    # TODO 翻译缺口：私聊文件直链（media.rs 274-344）
    return _错(1500, "未实现：私聊文件直链")


def 图片OCR(原, params):
    """oidb_image_ocr —— 图片 OCR。"""
    # TODO 翻译缺口：图片 OCR（media.rs 344-441）
    return _错(1500, "未实现：图片OCR")


def 上传私聊文件(原, params):
    """upload_private_file —— 私聊传文件（highway 71）。"""
    # TODO 翻译缺口：私聊文件 highway 71 上传编排
    return _错(1500, "未实现：上传私聊文件")


def 闪传发文件(原, params):
    """send_group_flash / q_flash_group —— 闪传发文件（highway）。"""
    # TODO 翻译缺口：闪传文件 highway 上传编排
    return _错(1500, "未实现：闪传发文件")


# ================================================================ 注册
动作表 = {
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
