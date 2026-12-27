#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""media.py —— QQ 媒体动作（Python 常变层）。

图片信息（md5/sha1/宽高）和媒体请求体的**编解码都在 Python**（用户定：编解码放 Python，
字段号随手改）；只有发包传输走 Rust 原语。
"""

import os
import hashlib
import time

import make as 造


def _pic_format(后缀):
    return {"png": 1000, "jpg": 1001, "jpeg": 1001, "gif": 1002, "bmp": 1003}.get(
        (后缀 or "").lower(), 1000)


def _量尺寸(数据):
    """量图片宽高（png/gif 头部直读，其余认不出回 0）。"""
    if len(数据) > 24 and 数据[:8] == b"\x89PNG\r\n\x1a\n":
        return (int.from_bytes(数据[16:20], "big"), int.from_bytes(数据[20:24], "big"))
    if len(数据) > 10 and 数据[:6] in (b"GIF87a", b"GIF89a"):
        return (int.from_bytes(数据[6:8], "little"), int.from_bytes(数据[8:10], "little"))
    return (0, 0)


def 看图(路径):
    """读文件算 md5/sha1/宽高/格式。md5/sha1 是**字节数组**（构造时再转小写 hex 串）。"""
    with open(路径, "rb") as _f: 数据 = _f.read()
    宽, 高 = _量尺寸(数据)
    后缀 = os.path.splitext(路径)[1].lstrip(".")
    return {
        "path": os.path.realpath(路径),
        "size": len(数据),
        "md5": list(hashlib.md5(数据).digest()),
        "sha1": list(hashlib.sha1(数据).digest()),
        "name": os.path.basename(路径),
        "width": 宽,
        "height": 高,
        "pic_format": _pic_format(后缀),
    }


def _附加业务信息(群号, 语音):
    """NTV2ExtBizInfo：1 pic · 2 video · 3 ptt（申请上传用）"""
    if 语音:
        语音块 = 造.字节段(11, 数据=bytes([0x08, 0x00, 0x38, 0x00]))
        if 群号:
            语音块 += 造.字节段(13, 数据=bytes([0x9a, 0x01, 0x07, 0xaa, 0x03, 0x04, 0x08, 0x08, 0x12, 0x00]))
        图 = 造.字节段(2, 文本="语音")
        视频 = 造.字节段(1, 数据=b"")
        return 造.拼(造.字节段(1, 数据=图), 造.字节段(2, 数据=视频), 造.字节段(3, 数据=语音块))
    摘要 = "图片"
    图 = 造.变长(1, 0) + 造.字节段(2, 文本=摘要)
    扩展 = 造.变长(1, 0) + 造.字节段(9, 文本=摘要)
    if 群号:
        图 += 造.字节段(12, 数据=扩展)
    else:
        图 += 造.字节段(11, 数据=b"")
    视频 = 造.字节段(1, 数据=b"")
    语音 = 造.拼(造.字节段(1, 数据=b""), 造.字节段(2, 数据=b""), 造.字节段(3, 数据=b""))
    return 造.拼(造.字节段(1, 数据=图), 造.字节段(2, 数据=视频), 造.字节段(3, 数据=语音))


def 构造媒体请求(信息, 群号=0, 对方="", 秒传=True, 语音=False):
    """NTV2UploadRichMediaReq 正文。md5/sha1 必须是**小写 hex 字符串**（UTF-8 校验），
    传原始字节会被顶回。clientRandomId 是**一个 varint 数字**（不是 16 字节串）。
    common.command = 100（写成 1 服务端回 170019002）。
    """
    md5 = bytes(信息.get("md5") or [])
    sha1 = bytes(信息.get("sha1") or [])
    文件类型 = 造.拼(
        造.变长(1, 3 if 语音 else 1),
        造.变长(2, 0 if 语音 else int(信息.get("pic_format") or 0)),
        造.变长(3, 0),
        造.变长(4, 1 if 语音 else 0),
    )
    文件信息 = 造.拼(
        造.变长(1, int(信息.get("size") or 0)),
        造.字节段(2, 文本=md5.hex()),
        造.字节段(3, 文本=sha1.hex()),
        造.字节段(4, 文本=信息.get("name") or ""),
        造.字节段(5, 数据=文件类型),
        造.变长(6, 0 if 语音 else int(信息.get("width") or 0)),
        造.变长(7, 0 if 语音 else int(信息.get("height") or 0)),
        造.变长(8, int(信息.get("时长") or 0) if 语音 else 0),
        造.变长(9, 0 if 语音 else 1),
    )
    上传项 = 造.拼(造.字节段(1, 数据=文件信息), 造.变长(2, 0))
    场景 = 造.拼(
        造.变长(101, 2),
        造.变长(102, 3 if 语音 else 1),
        造.变长(200, 2 if 群号 else 1),
    )
    if 群号:
        场景 += 造.字节段(202, 数据=造.变长(1, int(群号)))
    else:
        c = 造.拼(造.变长(1, 2), 造.字节段(2, 文本=对方 or ""))
        场景 += 造.字节段(201, 数据=c)
    common = 造.拼(造.变长(1, 1), 造.变长(2, 100))
    agent = 造.变长(1, 2)
    头 = 造.拼(造.字节段(1, 数据=common), 造.字节段(2, 数据=场景), 造.字节段(3, 数据=agent))
    n = time.time_ns()
    客户端随机 = (n * 6364136223846793005 + 1442695040888963407) & 0x7FFFFFFFFFFFFFFF
    上传 = 造.拼(
        造.字节段(1, 数据=上传项),
        造.变长(2, 1 if 秒传 else 0),
        造.变长(3, 0),
        造.变长(4, 客户端随机),
        造.变长(5, 2 if 群号 else 1),
        造.字节段(6, 数据=_附加业务信息(群号, 语音)),
        造.变长(7, 0),
        造.变长(8, 0),
    )
    return 造.拼(造.字节段(1, 数据=头), 造.字节段(2, 数据=上传))


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def 图片申请上传(原, params):
    """upload_image：申请图片上传（返回可发的 image 段要素）。"""
    路 = params.get("path") or ""
    if not 路:
        return _错(1400, "缺 path")
    try:
        信息 = 看图(路)
    except (OSError, ValueError) as e:
        return _错(1404, "读图失败：%s" % e)
    群号 = params.get("group_id") or 0
    对方 = params.get("user_uid") or ""
    if not 群号 and not 对方:
        return _错(1400, "缺 group_id 或 user_uid")
    秒传 = bool(params.get("秒传") if params.get("秒传") is not None else True)
    体 = 构造媒体请求(信息, 群号, 对方, 秒传=秒传, 语音=False)
    命令号 = 0x11C4 if 群号 else 0x11C5
    包 = 造.构造Oidb(命令号, 100, 体, 保留=1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 10.0})
    if r.get("业务码", 0) != 0 and not r.get("正文_hex"):
        return _错(r.get("业务码") or 1500, "图片上传申请被拒")
    return _好({"信息": 信息, "回包_hex": r.get("正文_hex", ""), "命令号": 命令号})


def can_send_image(原, params):
    return _好({"yes": True})


def can_send_record(原, params):
    from voice_send import 可编码语音
    return _好({"yes": 可编码语音()})


# QQ NT 媒体缓存根目录（nt_qq_*/nt_data/{Pic,Video}/<YYYY-MM>/...）。
# 不能写死某个账号目录的 hash：重建 QQ 资料或换账号后 hash 会变化。
_QQ_NT_ROOT = os.path.expanduser("~/.config/QQ")


def _媒体根(种类):
    import glob
    return glob.glob(os.path.join(_QQ_NT_ROOT, "nt_qq_*", "nt_data", 种类))


def 取图片(原, params):
    """get_image —— 按 md5 文件名找 QQ 本机图片缓存，返回真实路径。

    机器人 消息通道.image_real_url 调这个把 CQ 里的 file=<md5>.png 变成能读的本地路径。
    搜 nt_data/Pic/*/Ori/<md5>* 和 Thumb/<md5>*。
    """
    名 = str(params.get("file") or params.get("md5") or "").strip()
    if not 名:
        return _错(1400, "缺 file")
    # 从文件名里抠出 md5（32 位 hex）
    基 = os.path.splitext(os.path.basename(名))[0].lower()
    md5 = 基.split("_")[0]          # Thumb 文件名是 <md5>_<尺寸>，取前段
    if len(md5) != 32 or any(c not in "0123456789abcdef" for c in md5):
        return _错(1400, "file 不是 md5 文件名：%s" % 名)
    for 根 in _媒体根("Pic"):
        for 子目录 in ("Ori", "Thumb", "OriTemp", "ThumbTemp"):
            候选根 = os.path.join(根, "*", 子目录)
            import glob
            for 路 in glob.glob(os.path.join(候选根, md5 + "*")):
                if os.path.isfile(路):
                    真 = os.path.realpath(路)
                    return _好({"file": os.path.basename(路), "path": 真,
                                "url": "file://%s" % 真})
    return _错(1404, "本机缓存里找不到 %s" % 名)


def 取视频文件(原, params):
    """get_video_file —— 裸视频文件名 → QQ 本机缓存里的 file:// 路径。"""
    名 = str(params.get("file") or params.get("md5") or "").strip()
    if not 名:
        return _错(1400, "缺 file")
    基 = os.path.splitext(os.path.basename(名))[0].lower()
    if len(基) != 32 or any(c not in "0123456789abcdef" for c in 基):
        return _错(1400, "file 不是 md5 文件名：%s" % 名)
    import glob
    后缀们 = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv", ".m4v")
    for 根 in _媒体根("Video"):
        for 月目录 in ("*",):
            for 子目录 in ("Ori", "Video", "Thumb", "OriTemp", "ThumbTemp"):
                for 路 in glob.glob(os.path.join(根, 月目录, 子目录, 基 + "*")):
                    if os.path.isfile(路) and os.path.splitext(路)[1].lower() in 后缀们:
                        真 = os.path.realpath(路)
                        return _好({"file": os.path.basename(路), "path": 真,
                                    "url": "file://%s" % 真})
    return _错(1404, "本机缓存里找不到 %s" % 名)


动作表 = {
    "upload_image": 图片申请上传,
    "can_send_image": can_send_image,
    "can_send_record": can_send_record,
    "get_image": 取图片,
    "get_video_file": 取视频文件,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
