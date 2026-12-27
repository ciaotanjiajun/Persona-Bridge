#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""voice.py —— QQ 语音域（Python 常变层，A1 彻底派）。

对照 Rust actions/query.rs 语音部分 + silk.rs。语音转码走 pilk（Python silk 库，
宿主层/依赖库/pilk），语音转文字走发包 pttTrans.Trans*。A1：pilk 调用进 Python。
"""

import os
import sys
import time

import make as 造

# pilk（Python silk 库）—— A1：语音编解码直接 Python 调它
# 依赖库在 QQ/宿主层/依赖库（A1 重构后搬进 源码/QQ/…；写死旧路径 连接/QQ/… 时
# import 永远失败 → pilk=None → 所有语音转码都回 1500「pilk 语音库没加载」）
_依赖库 = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..",
                                      "host_layer", "deps"))
if _依赖库 not in sys.path:
    sys.path.insert(0, _依赖库)
try:
    import pilk  # noqa: E402
except Exception:                                               # noqa: BLE001
    pilk = None


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def _本地音频路径(名):
    """从 file/md5 找本地语音（QQ 收下落盘的语音在 nt_data/Ptt/<月>/Ori/<md5>.amr）。"""
    名 = str(名 or "").strip()
    if not 名:
        return ""
    候选 = [名]
    基 = os.path.splitext(os.path.basename(名))[0].lower()
    if len(基) == 32 and all(c in "0123456789abcdef" for c in 基):
        import glob
        候选[:0] = sorted(glob.glob(os.path.expanduser(
            "~/.config/QQ/nt_qq_*/nt_data/Ptt/*/Ori/" + 基 + "*")))
    for 路 in 候选:
        if 路 and os.path.exists(路):
            return 路
    return ""


def 语音转码(原, params):
    """decode_voice —— SILK → WAV（pilk）。"""
    路 = (params.get("path") or "").strip()
    if not 路:
        名 = params.get("file") or params.get("md5") or ""
        路 = _本地音频路径(名) if 名 else ""
    if not 路 or not os.path.exists(路):
        return _错(1404, "本地找不到这个语音（QQ 要先收下并落盘）")
    if pilk is None:
        return _错(1500, "pilk 语音库没加载")
    出 = params.get("out") or os.path.splitext(路)[0] + ".wav"
    try:
        pilk.silk_to_wav(路, 出)
        秒 = pilk.get_duration(路) / 1000.0
    except Exception as e:                                       # noqa: BLE001
        return _错(1500, "转码失败：%s" % e)
    return _好({"path": 出, "url": "file://%s" % 出,
                "size": os.path.getsize(出), "seconds": 秒})


def _语音转文字(原, params):
    """fetch_ptt_text —— pttTrans.Trans*。"""
    mid = params.get("message_id") or params.get("msg_id")
    if not mid:
        return _错(1400, "fetch_ptt_text 要 message_id")
    # 从持久层查这条语音消息的段（fileId/md5/duration/…）
    消息 = 原.调("查消息", {"mid": mid}) or {}
    if not 消息:
        return _错(1404, "消息不存在或还没到（缓存里没 mid=%s）" % mid)
    内容 = 消息.get("内容") or ""
    段 = []
    if isinstance(内容, str) and 内容.startswith("{"):
        import json as _json
        try:
            段 = (_json.loads(内容).get("段") or [])
        except Exception:                                        # noqa: BLE001
            段 = []
    ptt = next((s for s in 段 if (s.get("类型") in ("语音", "record", "ptt")
                                  or s.get("type") in ("record", "ptt"))), None)
    if not ptt:
        return _错(1404, "这条消息里没有语音段")

    def 取数(k):
        v = ptt.get(k) or (ptt.get("data") or {}).get(k) or 0
        return int(v) if isinstance(v, (int, float)) else 0

    群号 = 消息.get("群号") or 0
    发送者 = 消息.get("发送者") or 0
    自号 = int(原.调("取自己账号") or 0)
    md5_hex = ptt.get("md5") or ""
    uuid = ptt.get("uuid") or ptt.get("fileUuid") or ""
    是群 = bool(群号)
    if 是群:
        item = 造.拼(造.含零变长(1, mid), 造.含零变长(2, 发送者), 造.含零变长(3, 群号),
                    造.含零变长(4, 取数("fileId")), 造.字节段(5, 文本=md5_hex),
                    造.含零变长(6, 取数("duration")), 造.含零变长(7, 取数("fileSize")),
                    造.含零变长(8, 取数("voiceFormat")), 造.字节段(9, 文本=uuid),
                    造.含零变长(10, 0))
        体 = 造.拼(造.含零变长(1, 1), 造.字节段(2, 数据=item))
    else:
        item = 造.拼(造.含零变长(1, mid), 造.含零变长(2, 发送者), 造.含零变长(3, 自号),
                    造.字节段(4, 文本=uuid), 造.含零变长(5, 取数("duration")),
                    造.含零变长(6, 取数("fileSize")), 造.含零变长(7, 取数("voiceFormat")),
                    造.含零变长(8, 0), 造.字节段(9, 文本=md5_hex))
        体 = 造.拼(造.含零变长(1, 2), 造.字节段(3, 数据=item))
    cmd = "pttTrans.TransGroupPttReq" if 是群 else "pttTrans.TransC2CPttReq"
    try:
        r = 原.调("发包", {"cmd": cmd, "body_hex": 体.hex(), "超时": 10.0, "裸": True})
    except RuntimeError as e:
        return _错(1500, "%s 无应答：%s" % (cmd, e))
    根 = 造.解包(r.get("正文_hex", ""))
    类型 = 根.取varint(1) or 0
    容号 = 2 if 类型 == 1 else 3
    容_hex = 根.取bytes_hex(容号)
    if not 容_hex:
        return _错(1500, "%s 回包没给结果体" % cmd)
    内 = 造.解包(容_hex)
    err = 内.取varint(2) or 0
    if err:
        # QQ 服务端拒了转写请求：把回包里能读出的错误字段带上，方便排查
        # （2026-12-19 起常见 4294966146 / 4294966162，即 -1150 / -1134）。
        细 = " ".join("%d=%s" % (k, 内.取varint(k))
                      for k in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)
                      if 内.取varint(k))
        return _错(err, "%s 被拒 errCode=%s（错误字段：%s）" % (cmd, err, 细 or "无"))
    文号 = 9 if 类型 == 1 else 8
    text = 内.取string(文号) or ""
    if not text:
        # 同步回包只说「收到」（真机实测 65 字节、没有正文），
        # 真正的文字走 MsgPush 0x210/61 推回来 → 在信箱等（协议端收包线程往那填）
        import relay_mailbox as 转写信箱
        text = 转写信箱.等(mid, 超时=float(params.get("超时") or 8.0))
    if not text:
        return _错(1501, "转写结果没推回来（服务端没给文字）", {"mid": mid})
    return _好({"text": text, "errCode": 0, "mid": mid, "是群": 是群})


def 取语音文件(原, params):
    """get_record_file —— 裸文件名（<md5>.amr）→ QQ 本机缓存里的 file:// 路径。

    收消息那一刻 `_本机缓存地址` 经常查不到：QQ 客户端把语音落盘比消息事件晚约 1 秒
    （实测 01:51:14 事件、01:51:15.07 才写出 a0303c….amr；20:32 那次也晚 0.9 秒），
    于是 CQ 里只剩裸文件名、机器端取不到语音还听不到时长。
    机器端 save_incoming_records 遇裸文件名回头调这个动作，这里短轮询等它落盘。
    """
    名 = str(params.get("file") or params.get("md5") or "").strip()
    if not 名:
        return _错(1400, "缺 file")
    等 = params.get("wait", 3.0)
    try:
        等 = max(0.0, min(5.0, float(等)))
    except (TypeError, ValueError):
        等 = 3.0
    截止 = time.time() + 等
    while True:
        路 = _本地音频路径(名)
        if 路 and os.path.isfile(路):
            真 = os.path.realpath(路)
            return _好({"file": os.path.basename(真), "path": 真, "url": "file://" + 真})
        if time.time() >= 截止:
            break
        time.sleep(0.25)
    return _错(1404, "本机缓存里找不到 %s" % 名)


# ================================================================ 注册
动作表 = {
    "decode_voice": 语音转码,
    "fetch_ptt_text": _语音转文字,
    "get_record_file": 取语音文件,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
