#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qzone.py —— QQ 空间域（Python 常变层）。

对照 Rust actions/qzone.rs + qzone_ext.rs。全走 h5.qzone 的 HTTP CGI（不走 trpc），
只认 p_skey + g_tk（bkn = djb2(p_skey)）。经 取网页 原语传输。
"""

import base64 as _base64
import json as _json
import os as _os
import re as _re
import struct as _struct
import urllib.parse
import urllib.request as _urlreq
import uuid as _uuid



def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


_WEB_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

发布口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_publish_v6"
上传口 = "https://up.qzone.qq.com/cgi-bin/upload/cgi_upload_image"
删除口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_delete_v6"
点赞口 = "https://h5.qzone.qq.com/proxy/domain/w.qzone.qq.com/cgi-bin/likes"
评论口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_re_feeds"
回复口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_addreply_ugc"
详情口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qq.com/cgi-bin/emotion_cgi_msgdetail_v6"
改口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_update"
列表口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_msglist_v6"
列表口备 = "https://h5.qzone.qq.com/proxy/domain/taotao.qq.com/cgi-bin/emotion_cgi_msglist_v6"
好友动态口 = "https://h5.qzone.qq.com/proxy/domain/ic2.qzone.qq.com/cgi-bin/feeds/feeds3_html_more"
权限值 = [1, 4, 16, 64, 128]


def _urlenc(s):
    return urllib.parse.quote(str(s), safe="")


def _凭据(原):
    """拿 qzone p_skey + bkn + **正确 cookie 串**。

    铁证（手动 curl 实测）：emotion_cgi 系接口要的 cookie 是
    `p_skey=<p_skey>; uin=o<uin>; p_uin=o<uin>`（uin/p_uin 带 `o` 前缀，**不要**假的同值 skey）。
    写成 `p_skey; skey=p_skey; uin=<uin>`（无 o）会被判 `-3000 请先登录空间 subcode=-4001`！
    p_skey 来自 `域密钥(0x102A_0)` 就够（不需要 /jump 三件套）。
    """
    g = 原.调("换cookie罐", {"域名": "qzone.qq.com"}) or {}
    罐 = g.get("罐") or {}
    p_skey = 罐.get("p_skey") or 罐.get("skey") or ""
    if not p_skey:
        raise RuntimeError("拿不到 qzone.qq.com 的 p_skey")
    bkn = 原.调("算令牌", {"skey": p_skey})
    uin = str(原.调("取自己账号") or "")
    # 正确 cookie：p_skey + uin=o / p_uin=o（o 前缀是登录态被认的关键）
    串 = "p_skey=%s; uin=o%s; p_uin=o%s" % (p_skey, uin, uin)
    return {"p_skey": p_skey, "bkn": bkn, "uin": uin, "域": "qzone.qq.com", "串": 串, "罐": 罐}


def _urlenc_join(参):
    return "&".join("%s=%s" % (_urlenc(k), _urlenc(v)) for k, v in (参 or {}).items())


def _解析qzone(回, 文本=""):
    """解 Qzone CGI 回包：纯 JSON / JSONP / format=fs 的 HTML 回调（照 NRM parseQzoneJson 三步）。

    真机回包（2026-12-16 任务100 抓的 emotion_cgi_addreply_ugc format=fs）长这样：
      <html><body><script> var cb;try{document.domain="h5.qzone.qq.com";
      cb=frameElement.callback;}catch(e){...} frameElement.callback({"code":0,...}); </script></body></html>
    HTML 里的 try{} 会让「第一个 { 到最后一个 }」切出 JS 而不是 JSON，所以按 NRM 三步来：
      1) 第一个 { 到最后一个 }（纯 JSON / JSONP）
      2) `back({` 到最后的 `})`（回调套壳）
      3) 最后一个 `back(` 到它后面的 `);`，再取里面第一个 { 到最后一个 }
    三步都不成才当空（HTML 报错页）。
    """
    if isinstance(回, dict) and 回:
        return 回
    t = (文本 or "").strip()
    if not t:
        return {}
    头, 尾 = t.find("{"), t.rfind("}")
    if 头 >= 0 and 尾 > 头:
        try:
            return _json.loads(t[头:尾 + 1])
        except Exception:                                        # noqa: BLE001
            pass
    起, 止 = t.find("back({"), t.rfind("})")
    if 起 >= 0 and 止 > 起:
        try:
            return _json.loads(t[起 + 5:止 + 1])
        except Exception:                                        # noqa: BLE001
            pass
    起 = t.rfind("back(")
    if 起 >= 0:
        止 = t.find(");", 起)
        if 止 > 起:
            内 = t[起 + 5:止].strip()
            头, 尾 = 内.find("{"), 内.rfind("}")
            if 头 >= 0 and 尾 > 头:
                try:
                    return _json.loads(内[头:尾 + 1])
                except Exception:                                # noqa: BLE001
                    pass
    return {}


def _请求头(凭据, uin=None, 来源=None):
    uin = uin or 凭据.get("uin")
    # cookie 必须 p_skey + uin=o/p_uin=o（o 前缀是登录态被认的关键，别用假同值 skey）
    串 = 凭据.get("串") or ("p_skey=%s; uin=o%s; p_uin=o%s"
                          % (凭据.get("p_skey"), uin, uin))
    头 = {
        "Cookie": 串,
        "User-Agent": _WEB_UA,
        "Referer": 来源 or ("https://user.qzone.qq.com/%s" % uin),
    }
    return 头


def _带令牌(口, bkn):
    return "%s?g_tk=%s" % (口, bkn)


def _表单(体):
    return "&".join("%s=%s" % (_urlenc(k), _urlenc(v)) for k, v in 体.items())


def _点名转义(名):
    """楼中楼点名转义（照 NRM qzone.ts replyQzoneComment：web 编辑器的点名编码，
    不是 HTML/URL 编码——`%`→`%25`、`,`→`C`、`}`→`%7D`，顺序不能换）。"""
    return str(名).replace("%", "%25").replace(",", "C").replace("}", "%7D")


def _量图(数据):
    """直读图片头拿 (宽, 高)，认 PNG / GIF / JPEG / WebP。认不出回 (0, 0)。

    richval 里的宽高决定说说里那张图的显示比例，拿不到就别瞎填 0 —— 调用方会退化成原图比例。
    """
    b = 数据 or b""
    if len(b) > 24 and b[:8] == b"\x89PNG\r\n\x1a\n":
        return _struct.unpack(">I", b[16:20])[0], _struct.unpack(">I", b[20:24])[0]
    if len(b) > 10 and b[:6] in (b"GIF87a", b"GIF89a"):
        return _struct.unpack("<H", b[6:8])[0], _struct.unpack("<H", b[8:10])[0]
    if len(b) >= 30 and b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        种 = b[12:16]
        if 种 == b"VP8X":
            return (int.from_bytes(b[24:27], "little") + 1,
                    int.from_bytes(b[27:30], "little") + 1)
        if 种 == b"VP8 ":
            return (int.from_bytes(b[26:28], "little") & 0x3FFF,
                    int.from_bytes(b[28:30], "little") & 0x3FFF)
    if len(b) > 4 and b[:2] == b"\xff\xd8":
        i, n = 2, len(b)
        while i + 9 < n:
            if b[i] != 0xFF:
                i += 1
                continue
            标 = b[i + 1]
            if 标 in (0xD8, 0xD9) or 0xD0 <= 标 <= 0xD7:
                i += 2
                continue
            段长 = _struct.unpack(">H", b[i + 2:i + 4])[0]
            if 标 in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                高, 宽 = _struct.unpack(">HH", b[i + 5:i + 9])
                return 宽, 高
            if 段长 <= 0:
                break
            i += 2 + 段长
    return 0, 0


def _读图源(源):
    """把各种图片来源读成 (字节, 文件名, MIME, 宽, 高)：本地路径 / file:// / http(s) / base64:// / data:。

    只用标准库：这是载荷常变层，不能假设宿主 python 装了 Pillow。
    """
    源 = str(源 or "").strip()
    if not 源:
        raise RuntimeError("图源是空的")
    数据, 名 = b"", "image"
    if 源.startswith("base64://"):
        数据, 名 = _base64.b64decode(源[9:]), "image.b64"
    elif 源.startswith("data:"):
        头, _, 体 = 源.partition(",")
        数据, 名 = _base64.b64decode(体 or ""), "image.b64"
    elif 源.startswith("http://") or 源.startswith("https://"):
        with _urlreq.urlopen(源, timeout=20) as r:
            数据 = r.read()
        名 = _os.path.basename(urllib.parse.urlparse(源).path) or "image"
    else:
        路 = 源[7:] if 源.startswith("file://") else 源
        with open(路, "rb") as f:
            数据 = f.read()
        名 = _os.path.basename(路)
    if not 数据:
        raise RuntimeError("图里没有字节：%s" % 源[:80])
    if len(数据) > 20 * 1024 * 1024:
        raise RuntimeError("图太大（%.1f MB），空间上传口不收" % (len(数据) / 1048576.0))
    宽, 高 = _量图(数据)
    if 数据[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif 数据[:2] == b"\xff\xd8":
        mime = "image/jpeg"
    elif 数据[:6] in (b"GIF87a", b"GIF89a"):
        mime = "image/gif"
    elif 数据[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        mime = "image/jpeg"
    # multipart 头里只放 ASCII 文件名（中文名服务端不一定接），扩展名按真实类型补
    壳 = _os.path.splitext(名)[1].lower() or ""
    干净 = _re.sub(r"[^A-Za-z0-9._-]", "_", _os.path.splitext(名)[0]) or "image"
    if 壳 not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"):
        壳 = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
              "image/webp": ".webp"}.get(mime, ".jpg")
    return 数据, 干净 + 壳, mime, 宽, 高


def _多段(字段, 文件们):
    """组 multipart/form-data：字段 [(名, 值)]，文件们 [(名, 文件名, MIME, 字节)]。"""
    边 = "----QzoneUpload%s" % _uuid.uuid4().hex
    块 = []
    for 名, 值 in 字段:
        块.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                   % (边, 名, 值)).encode("utf-8"))
    for 名, 文件名, mime, 数据 in 文件们:
        块.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                   "Content-Type: %s\r\n\r\n" % (边, 名, 文件名, mime)).encode("utf-8"))
        块.append(数据)
        块.append(b"\r\n")
    块.append(("--%s--\r\n" % 边).encode("utf-8"))
    return 边, b"".join(块)


def 上传空间图片(原, params):
    """upload_qzone_image —— 把一张图传到空间（说说配图用），拿 album/lloc/sloc/宽高。

    真机口径（2026-12-19 任务141）：走 up.qzone.qq.com 的 cgi_upload_image，
    **必须 multipart**（纯 form 不认图），字段名照网页版：filename/uploadtype/albumtype/
    skey/uin/p_uin/p_skey/Referer/picfile/output_type=jsonhtml/callback=shine0_Callback。
    回包是 `shine0_Callback({...})` 套壳 —— 所以取 原文 再走 _解析qzone，别直接 json.loads。
    """
    源 = params.get("file") or params.get("path") or params.get("image") or params.get("图片") or ""
    try:
        数据, 文件名, mime, 宽, 高 = _读图源(源)
    except Exception as e:                                        # noqa: BLE001
        return _错(1400, "读图失败：%s" % e)
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    址 = "https://user.qzone.qq.com/%s" % uin
    字段 = [("uploadtype", "1"), ("albumtype", "1"),
            ("skey", 凭据["p_skey"]), ("uin", uin), ("p_uin", uin),
            ("p_skey", 凭据["p_skey"]), ("Referer", 址),
            ("output_type", "jsonhtml"), ("charset", "utf-8"),
            ("callback", "shine0_Callback")]
    # 真机铁证（任务141）：`filename` 必须是**文件段**，不能是普通文本字段 ——
    # 只发 filename 文本 + picfile 文件时，服务端一律回 `ret=-432 空间相册仅支持JPG、
    # GIF、PNG、BMP等格式的图片`（图放进去了也不认）；把同一张图也在 `filename` 段里
    # 再发一份，立刻成功。这是 php-qzone 里两个 CURLFile 的等价写法，别"优化"掉。
    件们 = [("filename", 文件名, mime, 数据), ("picfile", 文件名, mime, 数据)]
    边, 体 = _多段(字段, 件们)
    头 = _请求头(凭据, uin, 址)
    头["Content-Type"] = "multipart/form-data; boundary=%s" % 边
    r = 原.调("取网页", {"址": _带令牌(上传口, bkn), "体": 体, "头": 头,
                         "超时": 60, "原文": True})
    if r.get("码") != 200:
        原样 = (r.get("数据") or {}).get("_原文") or ""
        return _错(1500, "上传被拒：HTTP %s %s" % (r.get("码"), str(原样)[:120]))
    回 = _解析qzone({}, r.get("原文") or "")
    if not 回:
        return _错(1500, "上传回包不是 JSON：%s" % (r.get("原文") or "")[:160])
    内 = 回.get("data")
    if not isinstance(内, dict):
        内 = {}
    码们 = [回.get("ret"), 回.get("code"), 回.get("retcode"), 内.get("ret"), 内.get("code")]
    ret = 0
    for 值 in 码们:
        if 值 is None:
            continue
        try:
            ret = int(值)
        except (TypeError, ValueError):
            ret = -1
        break
    if ret != 0:
        return _错(1500, "上传被拒：ret=%s %s"
                   % (ret, 回.get("msg") or 回.get("message")
                      or 内.get("msg") or 内.get("message") or ""))
    album = str(内.get("albumid") or 内.get("album") or 回.get("albumid") or "")
    lloc = str(内.get("lloc") or 回.get("lloc") or "")
    sloc = str(内.get("sloc") or 内.get("lloc") or 回.get("sloc") or lloc)
    if not album or not lloc:
        return _错(1500, "上传回包缺 albumid/lloc：%s" % str(回)[:200])
    try:
        # 回包自带宽高优先（服务端可能转码），没有再退回本地量的
        宽 = int(内.get("width") or 宽 or 0)
        高 = int(内.get("height") or 高 or 0)
    except (TypeError, ValueError):
        宽, 高 = 0, 0
    址图 = str(内.get("url") or "")
    m = _re.search(r"[?&]bo=([^&#]+)", 址图)
    return _好({"album": album, "lloc": lloc, "sloc": sloc,
                "width": 宽, "height": 高, "url": 址图,
                "bo": urllib.parse.unquote(m.group(1)) if m else "",
                "name": 文件名, "bytes": len(数据)})


def 发说说(原, params):
    """send_qzone_msg —— 发布口 emotion_cgi_publish_v6（支持 images 配图）。"""
    内容 = (params.get("content") or params.get("text") or "").strip()
    if not 内容:
        return _错(1400, "说说内容不能为空")
    权限 = params.get("ugc_right") or 1
    if 权限 not in 权限值:
        return _错(1400, "ugc_right 只能是 1/4/16/64/128")
    target = params.get("target_uins") or []
    if 权限 in (16, 128) and not target:
        return _错(1400, "ugc_right=16/128 时必须给 target_uins")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin = 凭据["uin"]
    bkn = 凭据["bkn"]
    体 = {
        "con": 内容, "ugc_right": 权限, "hostuin": uin,
        "code_version": "1", "format": "json",
        "qzreferrer": "https://user.qzone.qq.com/%s" % uin,
    }
    if target:
        体["special_uin"] = ",".join(str(x) for x in target)
    图源们 = params.get("images") or params.get("image") or []
    if isinstance(图源们, str):
        图源们 = [x for x in 图源们.split("|") if x.strip()] if "|" in 图源们 else [图源们]
    图源们 = [x for x in 图源们 if str(x or "").strip()]
    图们 = []
    for 号, 源 in enumerate(图源们):
        r = 上传空间图片(原, {"file": 源})
        if r.get("status") != "ok":
            return _错(1500, "配图第 %d 张没传上去：%s"
                       % (号 + 1, r.get("message") or "上传没回话"),
                       {"images": len(图源们), "images_in_post": 0})
        图们.append(r.get("data") or {})
    if 图们:
        值们 = []
        for g in 图们:
            值们.append(",%s,%s,%s,22,%s,%s,,0,0" % (
                g.get("album"), g.get("lloc"), g.get("sloc"),
                int(g.get("height") or 0), int(g.get("width") or 0)))
        体["richtype"] = "1"
        体["richval"] = "\t".join(值们)
        体["pic_template"] = ""
        体["subrichtype"] = "1"
    r = 原.调("取网页", {"址": _带令牌(发布口, bkn), "体": _表单(体),
                         "头": _请求头(凭据, uin, "https://user.qzone.qq.com/%s" % uin), "超时": 20})
    if r.get("码") != 200:
        return _错(1500, "发布被拒：HTTP %s" % r.get("码"))
    回 = r.get("数据") or {}
    if 回.get("code"):
        return _错(回.get("code"), "发布被拒：code=%s %s" % (回.get("code"), 回.get("message")))
    tid = 回.get("t1_tid") or ""
    if not tid:
        return _错(1500, "发布失败：响应里没有 t1_tid，多半是被内容审核挡了")
    图数 = -1
    if 图们:
        # 回 t1_tid 只证明文字发出去了，图带没带上要回读详情才算数（任务140 的教训：
        # 以前这里直接返回 ok，机器端就按本地画了几张写「配图 N 张」，日志全是假的）
        try:
            图数 = len(_详情图们(_原始详情(原, 凭据, tid) or {}))
        except RuntimeError:
            图数 = -1
    return _好({"tid": tid, "content": 内容,
                "images": len(图们), "images_in_post": 图数,
                "image_urls": [g.get("url") or "" for g in 图们]})


def 删说说(原, params):
    """delete_qzone_msg —— 删除口 emotion_cgi_delete_v6。"""
    tid = (params.get("tid") or "").strip()
    if not tid:
        return _错(1400, "tid 不能为空")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    表单 = "hostuin=%s&tid=%s&t1_source=1&code_version=1&format=fs&qzreferrer=%s" % (
        uin, tid, _urlenc("https://user.qzone.qq.com/%s" % uin))
    r = 原.调("取网页", {"址": _带令牌(删除口, bkn), "体": 表单, "头": _请求头(凭据), "超时": 20})
    if r.get("码") != 200:
        return _错(1500, "删除被拒：HTTP %s" % r.get("码"))
    回 = r.get("数据") or {}
    if 回.get("code"):
        return _错(回.get("code"), "删除被拒：code=%s %s" % (回.get("code"), 回.get("message")))
    return _好({"tid": tid, "code": 回.get("code") or 0})


def 赞说说(原, params):
    """like_qzone / unlike_qzone —— 点赞口 likes。"""
    目标 = (params.get("user_id") or params.get("target_uin") or "").strip()
    tid = (params.get("tid") or params.get("id") or "").strip()
    if not 目标 or not tid:
        return _错(1400, "赞说说要 user_id（说说主人）和 tid")
    开 = (params.get("_action") or "like_qzone") != "unlike_qzone"
    动作 = "like" if 开 else "unlike"
    发布时间 = params.get("abstime") or params.get("created_time") or 0
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    bkn = 凭据["bkn"]
    表单 = "uin=%s&tid=%s&opuin=%s&abstime=%s&format=fs&code_version=1&qzreferrer=%s" % (
        目标, tid, 凭据["uin"], 发布时间, _urlenc("https://user.qzone.qq.com/%s" % 目标))
    址 = "%s/%s?g_tk=%s" % (点赞口, 动作, bkn)
    r = 原.调("取网页", {"址": 址, "体": 表单, "头": _请求头(凭据, 目标), "超时": 20})
    if r.get("码") != 200:
        return _错(1500, "点赞被拒：HTTP %s" % r.get("码"))
    回 = r.get("数据") or {}
    if 回.get("code"):
        return _错(回.get("code"), "点赞被拒：code=%s %s" % (回.get("code"), 回.get("message")))
    if 回.get("subcode"):
        return _错(回.get("subcode"), "点赞被拒：subcode=%s %s" % (回.get("subcode"), 回.get("message")))
    return _好({"tid": tid, "op": 动作, "code": 0})


def 评说说(原, params):
    """comment_qzone —— 评论口 emotion_cgi_re_feeds（照 NRM qzone.ts commentQzoneMsg）。

    topicId = `<说说主人uin>_<tid>__1`，uin=评论者（自己）、hostUin=说说主人（NRM 在 3 个
    社区实现上核对过，没写反）。成功判据 code 与 subcode 都是 0；回包不给 comment id
    不算失败（字段名在 commentid / commentId 之间摇摆）。

    **楼中楼回复**：同时给 `comment_id` + `comment_uin`（一级父评论的 id 与作者）就走
    `emotion_cgi_addreply_ugc`（NRM replyQzoneComment，照 qzone 网页评论模块
    viewModel_3.0_common.js ReplyViewModel.post）：
      topicId=`<主人>_<tid>`（**不带** `__1`）· commentId/commentUin=父评论 · uin=自己 ·
      hostuin=自己 · hostUin=说说主人 · format=fs
    再给 `reply_uin` + `reply_name` 就在正文前带网页编辑器的点名串
    `@{uin:X,nick:N,auto:1} `（点名对象是楼中楼里某位评论者，父评论仍是一级那条）。
    回复回包比一级评论严：必须是带整数 code 的 JSON，且 `data.id` 要给（不给就报错并提示
    先核对是否已落，不许拿父编号冒充新回复 id）。
    """
    tid = str(params.get("tid") or params.get("id") or "").strip()
    内容 = str(params.get("content") or "").strip()
    if not tid:
        return _错(1400, "评说说要 tid")
    if not 内容:
        return _错(1400, "评说说要 content")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    # 不给 target_uin 就是评自己的说说（NRM 同款默认）；给了就必须是正 QQ 号——
    # 显式传 0 / 乱码不许悄悄落到「评自己」（那会拿别人的 tid 发到自己空间）
    原主人 = params.get("target_uin", params.get("host_uin"))
    if 原主人 is None or str(原主人).strip() == "":
        主人 = uin
    else:
        try:
            主人号 = int(str(原主人).strip())
        except ValueError:
            return _错(1400, "target_uin 要是 QQ 号：%r" % (原主人,))
        if 主人号 <= 0:
            return _错(1400, "target_uin 要是正的 QQ 号：%r" % (原主人,))
        主人 = str(主人号)
    # —— 楼中楼回复（comment_id + comment_uin 一起给；NRM comment_qzone 契约）——
    父评 = params.get("comment_id")
    父作者 = params.get("comment_uin")
    if (父评 is None) != (父作者 is None):
        return _错(1400, "comment_id 和 comment_uin 要一起给")
    if 父评 is not None:
        父评号 = str(父评).strip()
        if not 父评号:
            return _错(1400, "comment_id 不能是空的")
        try:
            父号 = int(str(父作者).strip())
        except (TypeError, ValueError):
            return _错(1400, "comment_uin 要是 QQ 号：%r" % (父作者,))
        if 父号 <= 0:
            return _错(1400, "comment_uin 要是正的 QQ 号：%r" % (父作者,))
        点号 = params.get("reply_uin")
        点名 = params.get("reply_name")
        if (点号 is None) != (点名 is None):
            return _错(1400, "reply_uin 和 reply_name 要一起给")
        正文 = 内容
        if 点号 is not None:
            try:
                点号 = int(str(点号).strip())
            except (TypeError, ValueError):
                return _错(1400, "reply_uin 要是 QQ 号：%r" % (params.get("reply_uin"),))
            if 点号 <= 0:
                return _错(1400, "reply_uin 要是正的 QQ 号：%r" % (params.get("reply_uin"),))
            点名 = str(点名).strip()
            if not 点名:
                return _错(1400, "reply_name 不能是空的")
            # 网页编辑器的点名串（不是 HTML/URL 编码），父评论仍是一级那条
            正文 = "@{uin:%d,nick:%s,auto:1} %s" % (点号, _点名转义(点名), 内容)
        体 = {
            "uin": uin, "hostUin": 主人, "hostuin": uin,
            "topicId": "%s_%s" % (主人, tid),      # 楼中楼不带 __1（NRM 明确）
            "commentId": 父评号, "commentUin": str(父号),
            "content": 正文,
            "inCharset": "utf-8", "outCharset": "utf-8",
            "ref": "", "code_version": "1", "format": "json",
            "qzreferrer": "https://user.qzone.qq.com/%s" % 主人,
        }
        r = 原.调("取网页", {"址": _带令牌(回复口, bkn), "体": _表单(体),
                             "头": _请求头(凭据, uin), "超时": 20})
        if r.get("码") != 200:
            return _错(1500, "回复被拒：HTTP %s" % r.get("码"))
        回 = r.get("数据") or {}
        if 回.get("_原文") is not None:
            return _错(1500, "回复回包不是 JSON：%s" % 回.get("_原文"))
        码 = 回.get("code")
        if isinstance(码, bool) or not isinstance(码, int):
            return _错(1500, "回复回包没给整数 code（先核对是否已落，别重试）：%r" % (回,))
        子码 = 回.get("subcode")
        if 子码 is not None and (isinstance(子码, bool) or not isinstance(子码, int)):
            return _错(1500, "回复回包 subcode 不是整数（先核对是否已落，别重试）：%r" % (回,))
        if 码 != 0 or (子码 or 0) != 0:
            return _错(码 or 子码, "回复被拒：code=%s subcode=%s %s"
                       % (码, 子码 or 0, 回.get("message") or ""))
        数据 = 回.get("data")
        新号 = 数据.get("id") if isinstance(数据, dict) else None
        if not ((isinstance(新号, str) and 新号.strip()) or
                (isinstance(新号, int) and not isinstance(新号, bool) and 新号 >= 0)):
            return _错(1500, "回复被接收但没给回复 id（先核对是否已落，别重试）")
        return _好({"tid": tid, "target_uin": 主人, "comment_id": str(新号),
                    "parent_comment_id": 父评号, "parent_comment_uin": 父号})
    体 = {
        "qzreferrer": "https://user.qzone.qq.com/%s" % uin,
        "inCharset": "utf-8", "outCharset": "utf-8",
        "hostUin": 主人, "format": "json", "ref": "feeds",
        "topicId": "%s_%s__1" % (主人, tid),
        "feedsType": "100", "private": "0", "paramstr": "1",
        "richtype": "", "richval": "", "isSignIn": "",
        "uin": uin, "content": 内容, "plat": "qzone",
        "source": "ic", "platformid": "52",
    }
    r = 原.调("取网页", {"址": _带令牌(评论口, bkn), "体": _表单(体),
                         "头": _请求头(凭据, uin), "超时": 20})
    if r.get("码") != 200:
        return _错(1500, "评论被拒：HTTP %s" % r.get("码"))
    回 = r.get("数据") or {}
    if 回.get("_原文") is not None:
        return _错(1500, "评论回包不是 JSON：%s" % 回.get("_原文"))
    if 回.get("code"):
        return _错(回.get("code"), "评论被拒：code=%s %s" % (回.get("code"), 回.get("message") or ""))
    if 回.get("subcode"):
        return _错(回.get("subcode"), "评论被拒：subcode=%s %s"
                   % (回.get("subcode"), 回.get("message") or ""))
    cid = 回.get("commentid", 回.get("commentId"))
    return _好({"tid": tid, "target_uin": 主人,
                "comment_id": "" if cid is None else str(cid)})


def 看说说详情(原, params):
    """get_qzone_detail —— 详情口 emotion_cgi_msgdetail_v6（照 NRM qzone.ts getQzoneMsgDetail）。

    旧实现走 h5 http2rpc GetFeedDetail（0x97b1_1），真机回包 raw/feed/comments 全空
    （2026-12-16 19:40 实测，接口对 PC 端不返数据）。NRM 用的是 taotao.qq.com 的
    emotion_cgi_msgdetail_v6：GET + 完整参数 + qzone cookie
      tid / uin / t1_source=1 / not_trunc_con=1 / need_right=1 / not_adapt_outpic=1 / g_tk + pos/num
    回包里 commentlist 才是评论（tid=评论 id、uin、name、content、create_time、list_3=楼中楼）。
    """
    tid = (params.get("tid") or params.get("id") or "").strip()
    if not tid:
        return _错(1400, "看详情要 tid")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    看谁 = str(params.get("target_uin") or params.get("uin") or uin).strip()
    位 = int(params.get("pos") or 0)
    数 = int(params.get("num") or params.get("count") or 20)
    参 = {"tid": tid, "uin": 看谁, "t1_source": "1", "not_trunc_con": "1",
          "need_right": "1", "not_adapt_outpic": "1", "g_tk": str(bkn),
          "pos": str(位), "num": str(数)}
    r = 原.调("取网页", {"址": 详情口 + "?" + _urlenc_join(参), "体": None,
                         "头": _请求头(凭据, 看谁), "超时": 20, "原文": True})
    if r.get("码") != 200:
        return _错(1500, "详情被拒：HTTP %s" % r.get("码"))
    回 = _解析qzone({}, r.get("原文") or "")
    if not 回:
        return _错(1500, "详情回包不是 JSON：%s" % (r.get("原文") or "")[:120])
    # code 非 0 优先；code=0 时 subcode 也不能非 0（NRM 同款：subcode=0 不许盖住 code!=0）
    错码 = 回.get("code") if 回.get("code") not in (None, 0) else 回.get("subcode")
    if 错码:
        return _错(错码, "详情被拒：code=%s %s"
                   % (错码, 回.get("message") or 回.get("msg") or ""))
    回tid = str(回.get("tid") or "")
    if 回tid != tid:
        return _错(1500, "详情对不上：请求 tid=%s，回包 tid=%s" % (tid, 回tid))
    评论们 = []
    for c in (回.get("commentlist") or []):
        if not isinstance(c, dict):
            continue
        楼 = []
        for x in (c.get("list_3") or []):
            if isinstance(x, dict):
                楼.append({"comment_id": str(x.get("tid") or ""), "uin": x.get("uin") or 0,
                          "name": x.get("name") or "", "content": x.get("content") or "",
                          "time": x.get("create_time") or 0})
        评论们.append({"comment_id": str(c.get("tid") or ""), "uin": c.get("uin") or 0,
                     "name": c.get("name") or "", "content": c.get("content") or "",
                     "time": c.get("create_time") or 0, "replies": 楼})
    评论数 = 回.get("cmtnum")
    try:
        评论数 = int(评论数 or 0)
    except (TypeError, ValueError):
        return _错(1500, "详情回包 cmtnum 不是数字：%r" % (评论数,))
    # ugc_right = 这条说说的查看权限（1 所有人 / 4 好友 / 16 部分可见 / 64 仅自己 / 128 部分不可见），
    # 改权限后用详情核对是否真变了（回包不给就 None，不猜）
    权 = 回.get("ugc_right")
    if 权 is not None:
        try:
            权 = int(权)
        except (TypeError, ValueError):
            return _错(1500, "详情回包 ugc_right 不是数字：%r" % (权,))
    return _好({"tid": tid, "content": 回.get("content") or "",
                "comment_num": 评论数, "ugc_right": 权, "comments": 评论们,
                "richtype": 回.get("richtype"), "images": _详情图们(回)})


def _详情图们(详情):
    """把详情回包里的 pic 数组摊平成 [{album, lloc, sloc, width, height, url, bo}]。

    真机形状（msgdetail_v6）：pic[i].pic_id = "<picid>,<albumid>,<lloc>,<sloc>,<type>,..."，
    宽高在 pic[i].width/height（老回包可能在 b_width/b_height）。
    """
    出 = []
    for p in (详情.get("pic") or []):
        if not isinstance(p, dict):
            continue
        片 = str(p.get("pic_id") or "").split(",")
        址 = ""
        for 键 in ("url1", "url2", "url3", "smallurl"):
            if p.get(键):
                址 = str(p[键])
                break
        m = _re.search(r"[?&]bo=([^&#]+)", 址)
        try:
            宽 = int(p.get("width") or p.get("b_width") or 0)
            高 = int(p.get("height") or p.get("b_height") or 0)
        except (TypeError, ValueError):
            宽, 高 = 0, 0
        出.append({"album": 片[1] if len(片) > 1 else "",
                   "lloc": 片[2] if len(片) > 2 else "",
                   "sloc": 片[3] if len(片) > 3 else (片[2] if len(片) > 2 else ""),
                   "width": 宽, "height": 高, "url": 址,
                   "bo": urllib.parse.unquote(m.group(1)) if m else ""})
    return 出


def _重建更新体(详情, 权, 允许) -> dict:
    """把 msgdetail_v6 的详情重建成 emotion_cgi_update 的整条提交体。

    照 NRM qzone.ts buildQzoneUpdatePayload（php-qzone buildUpdatePayloadFromDetail 的逐字段移植）：
    update 不是补丁，服务端要整条说说（正文/图片/权限）重新提交；**缺图信息就报错，不许交残缺体**
    （任务100 真机铁证：只发 ugc_right+hostuin+tid，回 code 0 但详情里的权限一点没变）。
    """
    pics = 详情.get("pic")
    pics = [] if pics is None else pics
    if not isinstance(pics, list):
        raise RuntimeError("详情里的 pic 不是数组")
    if 详情.get("richtype") is not None:
        try:
            图类 = int(详情.get("richtype"))
        except (TypeError, ValueError):
            raise RuntimeError("详情里的 richtype 不是数字：%r" % (详情.get("richtype"),))
    else:
        图类 = 0 if not pics else 1
    图值们, 封面们 = [], []
    for p in pics:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("pic_id") or "")
        if not pid:
            continue
        片 = pid.split(",")
        album, lloc = (片[1] if len(片) > 1 else ""), (片[2] if len(片) > 2 else "")
        if not album or not lloc:
            raise RuntimeError("这张说说的图片信息拼不出来（缺 album/lloc），不提交残缺更新")
        型 = str(p.get("pictype") or p.get("type") or 22)
        高 = str(p.get("height") or p.get("b_height") or 0)
        宽 = str(p.get("width") or p.get("b_width") or 0)
        图值们.append(",%s,%s,%s,%s,%s,%s,,0,0" % (album, lloc, lloc, 型, 高, 宽))
        for 键 in ("smallurl", "url1", "url2", "url3"):
            址 = p.get(键)
            if not 址:
                continue
            m = _re.search(r"[?&]bo=([^&#]+)", str(址))
            if m:
                封面们.append(urllib.parse.unquote(m.group(1)))
                break
    if 图类 == 1 and not 图值们:
        raise RuntimeError("这是图片说说，但详情里没有可用的图片信息，不提交残缺更新")
    正文 = 详情.get("content") or ""
    段们 = [c.get("con") for c in (详情.get("conlist") or [])
            if isinstance(c, dict) and c.get("con") is not None]
    if 段们:
        正文 = "".join(段们).strip()
    子类 = 详情.get("t1_subtype")
    if 子类 is None:
        子类 = 详情.get("subrichtype")
    if 子类 is None:
        子类 = "" if not 图值们 else 1
    同 = ",".join(封面们)
    主人 = str(详情.get("uin") or "")
    if not 主人:
        raise RuntimeError("详情里没有说说主人 uin")
    体 = {
        "syn_tweet_verson": "1", "tid": str(详情.get("tid") or ""),
        "paramstr": "1", "pic_template": 详情.get("pic_template") or "",
        "richtype": str(图类),
        "richval": "\t".join(图值们) if 图值们 else (详情.get("richval") or ""),
        "special_url": 详情.get("special_url") or "",
        "subrichtype": str(子类),
        "pic_bo": ("%s\t%s" % (同, 同)) if 同 else "",
        "con": 正文,
        "feedversion": str(详情.get("feedversion") or 1),
        "ver": str(详情.get("ver") or 1),
        "ugc_right": str(权),
        "to_sign": str(int(详情.get("to_sign") or 0)),
        "ugcright_id": str(详情.get("ugcright_id") or 详情.get("tid") or ""),
        "hostuin": 主人,
        "code_version": str(详情.get("code_version") or 1),
        "format": "fs",
        "qzreferrer": "https://user.qzone.qq.com/%s" % 主人,
    }
    if 允许:
        体["allow_uins"] = 允许
    return 体


def _原始详情(原, 凭据, tid):
    """GET emotion_cgi_msgdetail_v6 的原始详情（改权限重建用；失败抛 RuntimeError）。"""
    参 = {"tid": tid, "uin": 凭据["uin"], "t1_source": "1", "not_trunc_con": "1",
          "need_right": "1", "not_adapt_outpic": "1", "g_tk": str(凭据["bkn"]),
          "pos": "0", "num": "20"}
    r = 原.调("取网页", {"址": 详情口 + "?" + _urlenc_join(参), "体": None,
                         "头": _请求头(凭据, 凭据["uin"]), "超时": 20, "原文": True})
    if r.get("码") != 200:
        raise RuntimeError("详情被拒：HTTP %s" % r.get("码"))
    回 = _解析qzone({}, r.get("原文") or "")
    if not 回:
        raise RuntimeError("详情回包不是 JSON：%s" % (r.get("原文") or "")[:120])
    错码 = 回.get("code") if 回.get("code") not in (None, 0) else 回.get("subcode")
    if 错码:
        raise RuntimeError("详情被拒：code=%s %s"
                           % (错码, 回.get("message") or 回.get("msg") or ""))
    if str(回.get("tid") or "") != tid:
        raise RuntimeError("详情对不上：请求 tid=%s，回包 tid=%s" % (tid, 回.get("tid")))
    return 回


def 改说说权限(原, params):
    """set_qzone_right —— 改说说查看权限（两步：读详情 → 整条重建 → emotion_cgi_update）。

    照 NRM qzone.ts updateQzoneMsgRight（php-qzone updateRight 的实测移植）。
    **任务100 真机铁证**：只发 `{ugc_right, hostuin, tid, format}` 服务端回 code 0，
    但详情里 ugc_right 一点没变 —— update 不是补丁，必须整条说说重提交；
    成功判据是 `subcode == 0`（不是 code 0），所以改完再读一次详情核对。
    """
    tid = (params.get("tid") or params.get("id") or "").strip()
    if not tid:
        return _错(1400, "改权限要 tid")
    try:
        权 = int(params.get("ugc_right") or 1)
    except (TypeError, ValueError):
        return _错(1400, "ugc_right 要是数字：%r" % (params.get("ugc_right"),))
    if 权 not in 权限值:
        return _错(1400, "ugc_right 只能是 1/4/16/64/128")
    目标 = params.get("target_uins") or params.get("allow_uins") or []
    if isinstance(目标, str):
        目标 = [x for x in 目标.replace("|", ",").split(",") if x.strip()]
    号们 = []
    for x in 目标:
        try:
            号 = int(str(x).strip())
        except (TypeError, ValueError):
            return _错(1400, "target_uins 里不是 QQ 号：%r" % (x,))
        if 号 <= 0:
            return _错(1400, "target_uins 要是正的 QQ 号：%r" % (x,))
        号们.append(号)
    if 权 in (16, 128) and not 号们:
        return _错(1400, "ugc_right=16/128 时必须给 target_uins")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    try:
        详情 = _原始详情(原, 凭据, tid)
        体 = _重建更新体(详情, 权, "|".join(str(x) for x in 号们) if 权 in (16, 128) else "")
    except RuntimeError as e:
        return _错(1500, str(e))
    r = 原.调("取网页", {"址": _带令牌(改口, 凭据["bkn"]), "体": _表单(体),
                         "头": _请求头(凭据), "超时": 20, "原文": True})
    if r.get("码") != 200:
        return _错(1500, "改权限被拒：HTTP %s" % r.get("码"))
    回 = _解析qzone({}, r.get("原文") or "")
    if not 回:
        return _错(1500, "改权限回包不是 JSON：%s" % (r.get("原文") or "")[:120])
    if 回.get("subcode"):
        return _错(回.get("subcode"), "改权限被拒：subcode=%s %s"
                   % (回.get("subcode"), 回.get("message") or 回.get("msg") or ""))
    if 回.get("code"):
        return _错(回.get("code"), "改权限被拒：code=%s %s"
                   % (回.get("code"), 回.get("message") or 回.get("msg") or ""))
    # 回 ok 不算数：再读一次详情，权限必须真变（任务100 真机踩过「code 0 但没改」）
    try:
        后 = _原始详情(原, 凭据, tid)
    except RuntimeError as e:
        return _错(1500, "改权限后核对失败：%s" % e)
    实权 = 后.get("ugc_right")
    if 实权 is not None:
        try:
            实权 = int(实权)
        except (TypeError, ValueError):
            return _错(1500, "改权限后核对：详情的 ugc_right 不是数字：%r" % (实权,))
    if 实权 != 权:
        return _错(1500, "改权限没生效：请求 ugc_right=%s，详情还是 %r" % (权, 实权))
    return _好({"tid": tid, "ugc_right": 实权})


def 说说列表(原, params):
    """get_qzone_feed / get_qzone_msg_list —— 列表口 emotion_cgi_msglist_v6。

    照 NRM qzone.ts legacyMsgListRoute：**GET + 完整 URL 参数 + jsonp + 完整 cookie**。
    旧实现 POST form + 少参数 + 只 p_skey → 服务端判「请先登录空间」(-3000/-4001)。
    """
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    看谁 = params.get("user_id") or params.get("uin") or uin
    起 = params.get("start") or params.get("pos") or 0
    限 = params.get("count") or params.get("num") or 10
    # NRM legacyMsgListRoute 参数（GET，json/jsonp）
    def _址(口, fmt):
        参 = {"uin": 看谁, "ftype": "0", "sort": "0", "pos": str(起), "num": str(限),
              "replynum": "100", "g_tk": str(bkn), "code_version": "1", "format": fmt}
        if fmt == "jsonp":
            参["callback"] = "_preloadCallback"
            参["need_private_comment"] = "1"
        return 口 + ("&" if "?" in 口 else "?") + _urlenc_join(参)
    last = 1500
    # 主路由常 -10000 限流 → 切备用路由 user.qzone→taotao.qq.com（实测备用 code:0 出真数据）
    for 口, fmt in ((列表口, "jsonp"), (列表口备, "json")):
        r = 原.调("取网页", {"址": _址(口, fmt), "体": None,
                            "头": _请求头(凭据), "超时": 20, "原文": True})
        if r.get("码") != 200:
            last = 1500
            continue
        回 = _解析qzone({}, r.get("原文") or "")
        if not 回.get("code"):
            return _好(回)          # emotion_cgi 回包 msglist 在顶层，整包返回
        last = 回.get("code")
        if last not in (-3000, -10000):
            break          # 非登录/非限流错误就别换路由了，直接报
    return _错(last, "说说列表被拒：code=%s（主/备路由都试过）" % last)


# ================================================================ 好友动态（feeds3_html_more，返回 JS 字面量）
class _JsLiteral:
    """极简 JS 字面量解析器（Qzone feeds3 回包是无引号键的 JS 对象，json.loads 解不了）。"""

    def __init__(s, t):
        s.t = t
        s.i = 0
        s.n = len(t)

    def _ws(s):
        while s.i < s.n and s.t[s.i] in " \t\r\n\ufeff":
            s.i += 1

    def parse(s):
        s._ws()
        return s._value()

    def _value(s):
        s._ws()
        if s.i >= s.n:
            raise ValueError("js eof")
        c = s.t[s.i]
        if c == "{":
            return s._obj()
        if c == "[":
            return s._arr()
        if c in "\"'":
            return s._str()
        st = s.i
        while s.i < s.n and s.t[s.i] not in ",}]":
            s.i += 1
        tok = s.t[st:s.i].strip()
        if tok == "true":
            return True
        if tok == "false":
            return False
        if tok in ("null", "undefined", ""):
            return None
        try:
            return int(tok)
        except ValueError:
            try:
                return float(tok)
            except ValueError:
                return tok

    def _str(s):
        q = s.t[s.i]
        s.i += 1
        out = []
        mp = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "'": "'", "\\": "\\", "/": "/"}
        while s.i < s.n:
            c = s.t[s.i]
            if c == "\\" and s.i + 1 < s.n:
                out.append(mp.get(s.t[s.i + 1], s.t[s.i + 1]))
                s.i += 2
                continue
            if c == q:
                s.i += 1
                return "".join(out)
            out.append(c)
            s.i += 1
        return "".join(out)

    def _key(s):
        s._ws()
        if s.t[s.i] in "\"'":
            return s._str()
        st = s.i
        while s.i < s.n and s.t[s.i] != ":":
            s.i += 1
        return s.t[st:s.i].strip()

    def _obj(s):
        s.i += 1
        d = {}
        while True:
            s._ws()
            if s.i >= s.n or s.t[s.i] == "}":
                s.i += 1
                break
            if s.t[s.i] == ",":
                s.i += 1
                continue
            k = s._key()
            s._ws()
            if s.i < s.n and s.t[s.i] == ":":
                s.i += 1
            d[k] = s._value()
            s._ws()
            if s.i < s.n and s.t[s.i] == ",":
                s.i += 1
        return d

    def _arr(s):
        s.i += 1
        a = []
        while True:
            s._ws()
            if s.i >= s.n or s.t[s.i] == "]":
                s.i += 1
                break
            if s.t[s.i] == ",":
                s.i += 1
                continue
            a.append(s._value())
            s._ws()
            if s.i < s.n and s.t[s.i] == ",":
                s.i += 1
        return a


def _js解(文本):
    s = (文本 or "").strip()
    i = s.find("{")
    j = s.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("没有 JSON 对象")
    return _JsLiteral(s[i:j + 1]).parse()


def _feed正文(html):
    """从 feeds3 的 html（x3C 转义 + 标签）里抠说说正文：找 div.f-info 的文本。"""
    if not html:
        return ""
    解 = _re.sub(r"x([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), html)
    m = _re.search(r'class="f-info"[^>]*>(.*?)</div>', 解, _re.S)
    文 = m.group(1) if m else ""
    if not 文:
        m2 = _re.search(r'class="f-ct"[^>]*>(.*?)</div>', 解, _re.S)
        文 = m2.group(1) if m2 else ""
    文 = _re.sub(r"<[^>]+>", "", 文)
    文 = _re.sub(r"&nbsp;", " ", 文)
    文 = _re.sub(r"\s+", " ", 文).strip()
    return 文


def 好友动态(原, params):
    """get_qzone_feeds —— 好友动态流 feeds3_html_more（返回 data.feeds，供机器侧自动赞/评）。"""
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    页 = int(params.get("page_num") or params.get("pagenum") or 1)
    量 = int(params.get("count") or 10)
    量 = max(1, min(50, 量))
    参 = {"uin": uin, "scope": "0", "view": "1", "filter": "all", "flag": "1",
          "applist": "all", "pagenum": str(页), "count": str(量), "g_tk": str(bkn),
          "format": "jsonp", "useutf8": "1", "outputhtmlfeed": "1"}
    址 = (好友动态口 + "?" + _urlenc_join(参))
    r = 原.调("取网页", {"址": 址, "体": None, "头": _请求头(凭据), "超时": 20, "原文": True})
    if r.get("码") != 200:
        return _错(1500, "好友动态被拒：HTTP %s" % r.get("码"))
    try:
        回 = _js解(r.get("原文") or "")
    except Exception as e:                                    # noqa: BLE001
        return _错(1500, "好友动态解析失败：%s" % e)
    if 回.get("code"):
        return _错(回.get("code"), "好友动态被拒：code=%s %s" % (回.get("code"), 回.get("message")))
    原始 = ((回.get("data") or {}).get("data") or [])
    流 = []
    for f in 原始:
        if not isinstance(f, dict):
            continue
        键 = f.get("key") or ""
        if not 键:
            continue
        流.append({
            "tid": 键, "uin": f.get("uin") or 0, "nickname": f.get("nickname") or "",
            "time": f.get("abstime") or 0, "content": _feed正文(f.get("html") or ""),
            "appid": f.get("appid") or 0,
            "likecnt": f.get("likecnt") or 0, "commentcnt": f.get("commentcnt") or 0,
        })
    主 = ((回.get("data") or {}).get("main") or {})
    有更多 = bool(主.get("hasMoreFeeds")) if isinstance(主, dict) else False
    return _好({"feeds": 流, "has_more": 有更多})


# ================================================================ qzone_ext（gotrpc）
def _gotrpc(原, service, method, 命令, 子, 参):
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        raise RuntimeError(str(e))
    bkn = 凭据["bkn"]
    头 = _请求头(凭据)
    头["x-oidb"] = _json.dumps({"uint32_command": 命令, "uint32_service_type": 子})
    址 = "https://h5.qzone.qq.com/http2rpc/gotrpc/v1/%s/%s?g_tk=%s" % (service, method, bkn)
    r = 原.调("取网页", {"址": 址, "体": _json.dumps(参), "头": 头, "超时": 15,
                         "原文": True})
    if r.get("码") != 200:
        raise RuntimeError("gotrpc %s HTTP %s" % (method, r.get("码")))
    # gotrpc 回包是带 `_Callback(...)` 套壳的 JSON（emotion_cgi 那种纯 JSON 是另一条路）：
    # 以前这里取 `r["数据"]["data"]`，套壳解不开、内容落进 `数据["_原文"]`，
    # 结果恒返回 {}（2026-12-19 任务138 实测 get_qzone_public_feeds 永远 0 条，查不出 feed）。
    # 与同文件其它 qzone 接口统一：拿原文 → _解析qzone 三步（纯 JSON / JSONP / 回调套壳）。
    回 = _解析qzone({}, r.get("原文") or "")
    if not 回:
        raise RuntimeError("gotrpc %s 回包不是 JSON：%s"
                           % (method, (r.get("原文") or "")[:120]))
    # 业务码：code/subcode 非 0 就是被拒（照同文件详情接口的判法）
    错码 = 回.get("code") if 回.get("code") not in (None, 0) else 回.get("subcode")
    if 错码:
        raise RuntimeError("gotrpc %s 被拒：code=%s %s"
                           % (method, 错码, 回.get("message") or 回.get("msg") or ""))
    # 一层 data 套子有的接口有、有的没有：两种都认
    内 = 回.get("data")
    return 内 if isinstance(内, dict) else 回


def 取群相册(原, params):
    """get_group_album_list —— qun_list_album_v2。"""
    群 = params.get("group_id") or 0
    if not 群:
        return _错(1400, "缺 group_id")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin = 凭据["uin"]
    参 = "uin=%s&albumid=&start=0&num=20&need_private=1&groupcode=%s&format=json" % (uin, 群)
    址 = "https://h5.qzone.qq.com/proxy/domain/u.photo.qzone.qq.com/cgi-bin/upp/qun_list_album_v2?%s" % 参
    r = 原.调("取网页", {"址": 址, "头": _请求头(凭据), "超时": 15})
    if r.get("码") != 200:
        return _错(1500, "取群相册 HTTP %s" % r.get("码"))
    return _好((r.get("数据") or {}).get("data") or {})


def 取空友爱看(原, params):
    """get_qzone_public_feeds —— 0x9a38_0 GetPublicRecomFeeds。"""
    import time as _t
    refresh_id = params.get("refresh_id") or ("0_%s_%s" % (原.调("取自己账号") or "", int(_t.time())))
    参 = {"refresh_id": refresh_id}
    if params.get("cursor"):
        参["cursor"] = params.get("cursor")
    try:
        data = _gotrpc(原, "trpc.qzone.feeds_reader.FeedsReader", "GetPublicRecomFeeds", "0x9a38", "0", 参)
        return _好(data)
    except RuntimeError as e:
        return _错(1500, str(e))


def 空友点赞(原, params):
    """set_qzone_public_like —— 0x9a3b_1 SetFeedLike。"""
    参 = {"feed": params.get("feed") or {}, "enable": bool(params.get("enable") if params.get("enable") is not None else True)}
    try:
        return _好(_gotrpc(原, "trpc.qzone.interaction_writer.InteractionWriter", "SetFeedLike", "0x9a3b", "1", 参))
    except RuntimeError as e:
        return _错(1500, str(e))


def 空友评论(原, params):
    """comment_qzone_public_feed —— 0x9a3b_2 CommentFeed。"""
    参 = {"feed": params.get("feed") or {}, "content": params.get("content") or ""}
    try:
        return _好(_gotrpc(原, "trpc.qzone.interaction_writer.InteractionWriter", "CommentFeed", "0x9a3b", "2", 参))
    except RuntimeError as e:
        return _错(1500, str(e))


# ================================================================ 注册（OneBot 标准名 + 别名）
动作表 = {
    "send_qzone_msg": 发说说,
    "upload_qzone_image": 上传空间图片,
    "delete_qzone_msg": 删说说,
    "like_qzone": 赞说说,
    "unlike_qzone": 赞说说,
    "comment_qzone": 评说说,
    "get_qzone_detail": 看说说详情,
    "set_qzone_right": 改说说权限,
    "get_qzone_feed": 说说列表,
    "get_qzone_feeds": 好友动态,
    "get_qzone_msg_list": 说说列表,
    "get_group_album_list": 取群相册,
    "get_qzone_public_feeds": 取空友爱看,
    "set_qzone_public_like": 空友点赞,
    "comment_qzone_public_feed": 空友评论,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    p = dict(params or {})
    p.setdefault("_action", action)
    return fn(原, p)
