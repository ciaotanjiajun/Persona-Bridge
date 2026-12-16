#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qzone.py —— QQ 空间域（Python 常变层）。

对照 Rust actions/qzone.rs + qzone_ext.rs。全走 h5.qzone 的 HTTP CGI（不走 trpc），
只认 p_skey + g_tk（bkn = djb2(p_skey)）。经 取网页 原语传输。
"""

import json as _json
import urllib.parse



def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


_WEB_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

发布口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_publish_v6"
删除口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_delete_v6"
点赞口 = "https://h5.qzone.qq.com/proxy/domain/w.qzone.qq.com/cgi-bin/likes"
评论口 = "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/cgi-bin/emotion_cgi_re_feeds"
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
    """解 Qzone CGI 回包：可能是纯 JSON 或 JSONP（_preloadCallback(...)）。

    NRM qzone.ts parseQzoneJson：JSONP 包一层回调，剥掉拿里面的对象。HTML 报错页当空。
    """
    if isinstance(回, dict) and 回:
        return 回
    t = (文本 or "").strip()
    if not t:
        return {}
    # JSONP：_preloadCallback( {...} ) 或 callback( {...} )
    import re as _re
    m = _re.search(r"[A-Za-z_$][\w$]*\s*\((.*)\)\s*;?\s*$", t, _re.S)
    if m:
        t = m.group(1).strip()
    try:
        return _json.loads(t)
    except Exception:                                            # noqa: BLE001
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


def 发说说(原, params):
    """send_qzone_msg —— 发布口 emotion_cgi_publish_v6。"""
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
    return _好({"tid": tid, "content": 内容})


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
    return _好({"tid": tid, "content": 回.get("content") or "",
                "comment_num": 评论数, "comments": 评论们})


def 改说说权限(原, params):
    """set_qzone_right —— 改口 emotion_cgi_update。"""
    tid = (params.get("tid") or params.get("id") or "").strip()
    if not tid:
        return _错(1400, "改权限要 tid")
    权 = params.get("ugc_right") or 1
    if 权 not in 权限值:
        return _错(1400, "ugc_right 只能是 1/4/16/64/128")
    target = params.get("target_uins") or params.get("allow_uins") or []
    if 权 in (16, 128) and not target:
        return _错(1400, "ugc_right=16/128 时必须给 target_uins")
    try:
        凭据 = _凭据(原)
    except RuntimeError as e:
        return _错(1404, str(e))
    uin, bkn = 凭据["uin"], 凭据["bkn"]
    体 = {
        "ugc_right": 权, "hostuin": uin, "tid": tid, "format": "fs",
        "code_version": "1", "qzreferrer": "https://user.qzone.qq.com/%s" % uin,
    }
    if target:
        体["allowuins"] = ",".join(str(x) for x in target)
    r = 原.调("取网页", {"址": _带令牌(改口, bkn), "体": _表单(体), "头": _请求头(凭据), "超时": 20})
    if r.get("码") != 200:
        return _错(1500, "改权限被拒：HTTP %s" % r.get("码"))
    回 = r.get("数据") or {}
    if 回.get("code"):
        return _错(回.get("code"), "改权限被拒：code=%s" % 回.get("code"))
    return _好({"tid": tid, "ugc_right": 权})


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
    import re as _re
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
    r = 原.调("取网页", {"址": 址, "体": _json.dumps(参), "头": 头, "超时": 15})
    if r.get("码") != 200:
        raise RuntimeError("gotrpc %s HTTP %s" % (method, r.get("码")))
    回 = r.get("数据") or {}
    return 回.get("data") or {}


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
