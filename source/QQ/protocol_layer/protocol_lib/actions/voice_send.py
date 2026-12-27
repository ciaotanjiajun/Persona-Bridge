#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QQ 语音发送：音源 → 腾讯 SILK → NTV2 上传 → commonElem。

协议依据：Lagrange.Core 的 RecordEntity / NTV2RichMediaUploadService。
仅编解码与编排，登录态和传输沿用已有原语；不启用任何主动行为。
"""

import base64
import binascii
import hashlib
import io
import os
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import wave

import make as 造
import fast_channel as 高速通道

音源上限 = 20 * 1024 * 1024
时长上限毫秒 = 300000
SILK头 = b"#!SILK_V3"


def 可编码语音():
    """框架的 WAV/MP3 两条合成路径所需的本机依赖是否齐全。"""
    import voice as 语音
    return callable(getattr(语音.pilk, "encode", None)) and bool(shutil.which("ffmpeg"))


def _读音源(源):
    if not isinstance(源, str) or not 源.strip():
        raise ValueError("record 段缺 file")
    源 = 源.strip()
    if 源.startswith("base64://"):
        码 = 源[len("base64://"):]
        if len(码) > ((音源上限 + 2) // 3) * 4:
            raise ValueError("语音文件超过 20 MiB")
        try:
            数据 = base64.b64decode(码, validate=True)
        except (ValueError, binascii.Error) as e:
            raise ValueError("语音 base64 格式不正确") from e
    elif 源.startswith(("http://", "https://")):
        with urllib.request.urlopen(源, timeout=20) as 回:
            数据 = 回.read(音源上限 + 1)
    else:
        if 源.startswith("file://"):
            址 = urllib.parse.urlsplit(源)
            if 址.netloc not in ("", "localhost") or 址.query or 址.fragment:
                raise ValueError("语音 file:// 必须指向本机文件")
            源 = urllib.request.url2pathname(址.path)
        elif "://" in 源:
            raise ValueError("语音只接受本地路径、file://、base64:// 或 http(s)")
        with open(源, "rb") as 档:
            数据 = 档.read(音源上限 + 1)
    if not 数据:
        raise ValueError("语音文件是空的")
    if len(数据) > 音源上限:
        raise ValueError("语音文件超过 20 MiB")
    return 数据


def _整理SILK(数据):
    """校验 QQ 的 20ms SILK 包，统一腾讯头；标准 SILK 的结束标记不上行。"""
    偏 = 1 if 数据.startswith(b"\x02" + SILK头) else 0
    if 数据[偏:偏 + 9] != SILK头:
        raise ValueError("不是 SILK_V3 音频")
    起 = 偏 + 9
    位 = 起
    帧数 = 0
    终 = len(数据)
    while 位 < len(数据):
        if 位 + 2 > len(数据):
            raise ValueError("SILK 帧长度被截断")
        长 = int.from_bytes(数据[位:位 + 2], "little", signed=False)
        if 长 == 0xFFFF:
            终 = 位
            break
        if 长 <= 0 or 位 + 2 + 长 > len(数据):
            raise ValueError("SILK 帧不完整或长度无效")
        位 += 2 + 长
        帧数 += 1
        if 帧数 * 20 > 时长上限毫秒:
            raise ValueError("语音超过本地 300 秒处理上限")
    if not 帧数:
        raise ValueError("SILK 没有音频帧")
    return b"\x02" + SILK头 + 数据[起:终], 帧数 * 20


def _转PCM(数据, 目录):
    """已有标准单声道 WAV 直接读；其他音频只让 ffmpeg 读临时本机输入。"""
    try:
        with wave.open(io.BytesIO(数据), "rb") as 音:
            if 音.getnchannels() == 1 and 音.getsampwidth() == 2 and 音.getframerate() == 24000:
                帧数 = 音.getnframes()
                if 帧数 * 1000 > 24000 * 时长上限毫秒:
                    raise ValueError("语音超过本地 300 秒处理上限")
                PCM = 音.readframes(帧数)
                if len(PCM) != 帧数 * 2:
                    raise ValueError("WAV 音频帧被截断")
                return PCM
    except (wave.Error, EOFError):
        pass
    程序 = shutil.which("ffmpeg")
    if not 程序:
        raise RuntimeError("缺 ffmpeg，无法把此音频转成单声道 PCM")
    # 不按扩展名猜格式，但拒绝播放列表等可引用外部资源的输入。
    是音频 = (数据[:4] in (b"RIFF", b"OggS", b"fLaC") or 数据.startswith((b"ID3", b"#!AMR"))
             or (len(数据) > 1 and 数据[0] == 255 and 数据[1] & 224 == 224))
    if not 是音频:
        raise ValueError("语音格式不支持（接受 WAV、MP3、OGG、FLAC、AMR 或 SILK）")
    输入 = os.path.join(目录, "input.audio")
    输出 = os.path.join(目录, "voice.pcm")
    with open(输入, "wb") as 档:
        档.write(数据)
    命令 = [程序, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-protocol_whitelist", "file,pipe", "-i", 输入, "-map", "0:a:0", "-vn",
            "-ac", "1", "-ar", "24000", "-t", "300.02", "-f", "s16le", 输出]
    try:
        回 = subprocess.run(命令, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("语音转码超过 30 秒，已停止") from e
    if 回.returncode:
        raise ValueError("语音转 PCM 失败：" + 回.stderr.decode("utf-8", "replace")[-300:])
    with open(输出, "rb") as 档:
        return 档.read(24000 * 2 * 301)


def 编码音源(源):
    数据 = _读音源(源)
    if 数据.startswith((SILK头, b"\x02" + SILK头)):
        return _整理SILK(数据)
    import voice as 语音
    if not callable(getattr(语音.pilk, "encode", None)):
        raise RuntimeError("pilk 语音编码库没加载")
    with tempfile.TemporaryDirectory(prefix="qq-record-") as 目录:
        PCM = _转PCM(数据, 目录)
        if not PCM or len(PCM) % 2:
            raise ValueError("语音没有完整的单声道 PCM 帧")
        if len(PCM) * 1000 > 24000 * 2 * 时长上限毫秒:
            raise ValueError("语音超过本地 300 秒处理上限")
        # 编码器只吃完整的 20ms 包，末尾不足一包补静音，不丢掉最后几个字。
        PCM += b"\x00" * (-len(PCM) % 960)
        输入 = os.path.join(目录, "voice.pcm")
        输出 = os.path.join(目录, "voice.silk")
        with open(输入, "wb") as 档:
            档.write(PCM)
        语音.pilk.encode(输入, 输出, pcm_rate=24000, tencent=True, packet_size=20)
        with open(输出, "rb") as 档:
            return _整理SILK(档.read(音源上限 + 1))


def 构造语音上传请求(数据, 毫秒, 群号, 对方uid, 随机):
    """NTV2 语音专用 ExtBizInfo；保持图片分支和通用上传实现原样。"""
    信息 = {"size": len(数据), "md5": hashlib.md5(数据).digest(),
            "sha1": hashlib.sha1(数据).digest(),
            "name": hashlib.md5(数据).hexdigest() + ".silk"}
    # Lagrange 的 PttExtBizInfo：群用 #12，私聊用 #11，generalFlags 各不相同。
    标记 = (bytes.fromhex("9a0107aa030408081200") if 群号
            else bytes.fromhex("9a010baa03080804120400000000"))
    语音块 = 造.字节段(12 if 群号 else 11, 数据=bytes.fromhex("08003800"))
    语音块 += 造.字节段(13, 数据=标记)
    扩展 = 造.含空字节(1, 数据=造.含空字节(2, 文本=""))
    扩展 += 造.含空字节(2, 数据=造.含空字节(3, 数据=b""))
    扩展 += 造.字节段(3, 数据=语音块)
    return 高速通道.构造图片上传请求(
        信息, 群号, 对方uid, 语音=True, 时长=毫秒 // 1000,
        客户端随机=随机, 业务扩展=扩展, 客户端序号=10)


def _解析语音回包(正文, 命令号):
    """严格检查 OIDB 与媒体两层业务码，不能把错误/空包当成秒传。"""
    from untree import 树, _解一层
    def 严解(数据):
        try:
            字段 = _解一层(数据)
        except ValueError as e:
            raise RuntimeError("语音上传回包不是完整 protobuf") from e
        if not 字段:
            raise RuntimeError("语音上传回包不是完整 protobuf")
        return 树(字段)

    def 必有子(父, 号):
        数据 = 父.取bytes_hex(号)
        if not 数据:
            raise RuntimeError("语音上传回包缺必要字段 #%s" % 号)
        return 严解(bytes.fromhex(数据))

    根 = 严解(正文)
    if 根.取varint(1) == 命令号 and 根.取varint(2) == 100:
        if 根.取varint(3):
            raise RuntimeError("语音申请被拒：%s %s" % (根.取varint(3), 根.取string(5) or ""))
        体 = 必有子(根, 4)
    else:
        体 = 根
    头 = 必有子(体, 1)
    if 头.取varint(2):
        raise RuntimeError("语音申请被拒：%s %s" % (头.取varint(2), 头.取string(3) or ""))
    上传 = 必有子(体, 2)
    信息 = 必有子(上传, 6)
    索引 = 必有子(必有子(信息, 1), 1)
    if not 索引.取string(2):
        raise RuntimeError("语音上传回包缺 MsgInfo 或 fileUuid")
    解析 = 高速通道.解析上传回包(正文)
    if not 解析["秒传命中"] and not 解析["上传主机"]:
        raise RuntimeError("语音上传回包缺上传主机")
    return 解析


def 语音元素(原, 段, 群号, 对方uid):
    """record 段 → 语音 commonElem；任一步失败都不发送 PbSendMsg。"""
    参数 = 段.get("data") or {}
    if not isinstance(参数, dict):
        raise ValueError("record 段 data 必须是对象")
    数据, 毫秒 = 编码音源(参数.get("file") or 参数.get("url"))
    import random
    命令号 = 0x126E if 群号 else 0x126D
    正文 = 构造语音上传请求(数据, 毫秒, 群号, 对方uid, random.randint(1, 0x7FFFFFFF))
    包 = 造.构造Oidb(命令号, 100, 正文, 1)
    回 = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 15.0, "裸": True})
    if 回.get("业务码"):
        raise RuntimeError("语音申请被拒：%s %s" % (回["业务码"], 回.get("文案") or ""))
    解析 = _解析语音回包(bytes.fromhex(回.get("正文_hex") or ""), 命令号)
    if not 解析["秒传命中"]:
        扩展 = 高速通道.构造图片上传扩展(
            解析["uKey"], 解析["上传主机"], 解析["msgInfoBody"],
            hashlib.sha1(数据).digest(), 解析["fileUuid"])
        好, 结果 = 高速通道.分片上传(
            原, 数据, 1008 if 群号 else 1007, 扩展=扩展, 分块大小=1024 * 1024)
        if not 好:
            raise RuntimeError("语音上传失败：%s" % 结果)
    内 = 造.拼(造.变长(1, 48), 造.字节段(2, 数据=解析["图元素"]),
                造.变长(3, 22 if 群号 else 12))
    return 造.字节段(53, 数据=内)
