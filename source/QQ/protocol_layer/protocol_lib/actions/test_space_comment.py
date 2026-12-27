#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试空间评论.py —— comment_qzone（评论说说）的离线断言（永久测试，不依赖 QQ）。

2026-12-16 19:24 日志实锤：`[规划] 执行出错: 远程异常: RuntimeError: 协议端不支持动作
comment_qzone` —— 机器侧「顺手评一句」和自定义动作 qzone_comment 都在调这个动作，
但协议库 空间.py 的动作表里从来没有它（旧 Rust qzone.rs 也只有发/删/赞/详情/改权限）。
照 NRM qzone.ts commentQzoneMsg（h5.qzone 代理 emotion_cgi_re_feeds）补上：
  topicId = `<说说主人uin>_<tid>__1` · uin=评论者(自己) · hostUin=说说主人
  成功 = code 0 且 subcode 0；comment id 回包不给也不算失败。

跑法：python3 测试空间评论.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import space as 空间  # noqa: E402

断言数 = [0]
自己号 = "1508472365"


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class 假原:
    """原语桩：cookie 罐/算令牌/取自己账号给死值，取网页按预设回包并记账。"""

    def __init__(s, 回=None, 排队=None):
        s.网页们 = []
        s.排队 = list(排队 or [])
        s.回 = 回 if 回 is not None else {"码": 200, "数据": {"code": 0, "commentid": 987654321}}

    def 调(s, 名, 参=None):
        if 名 == "换cookie罐":
            return {"罐": {"p_skey": "ABCdef123"}}
        if 名 == "算令牌":
            return 5381
        if 名 == "取自己账号":
            return int(自己号)
        if 名 == "取网页":
            s.网页们.append(参 or {})
            if s.排队:
                return s.排队.pop(0)
            return s.回
        raise AssertionError("没料到的原语：%s" % 名)


def _表单解(体):
    import urllib.parse
    out = {}
    for 片 in (体 or "").split("&"):
        if not 片:
            continue
        键, _, 值 = 片.partition("=")
        out[urllib.parse.unquote(键)] = urllib.parse.unquote(值)
    return out


def 测_缺参数():
    原 = 假原()
    r = 空间.评说说(原, {"content": "随便说点"})
    是(r["retcode"] == 1400 and "tid" in r["message"], "缺 tid 该 1400: %r" % (r,))
    r = 空间.评说说(原, {"tid": "abc123"})
    是(r["retcode"] == 1400 and "content" in r["message"], "缺 content 该 1400: %r" % (r,))
    是(len(原.网页们) == 0, "参数不全不该发请求: %r" % (原.网页们,))


def 测_请求形状():
    原 = 假原()
    r = 空间.评说说(原, {"tid": "abc123", "content": "路过看看",
                         "target_uin": "2135498758"})
    是(r["status"] == "ok" and r["retcode"] == 0, "该成功: %r" % (r,))
    是(r["data"]["comment_id"] == "987654321", "comment id 该转成字符串: %r" % (r["data"],))
    是(len(原.网页们) == 1, "该只发一次请求: %r" % (原.网页们,))
    参 = 原.网页们[0]
    址 = 参.get("址") or ""
    是(址.startswith("https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/"
                     "cgi-bin/emotion_cgi_re_feeds?g_tk=5381"), "评论口/令牌不对: %r" % (址,))
    头 = 参.get("头") or {}
    是("p_skey=ABCdef123" in (头.get("Cookie") or ""), "cookie 该带 p_skey: %r" % (头,))
    是("uin=o%s" % 自己号 in (头.get("Cookie") or ""), "cookie 的 uin 要带 o 前缀: %r" % (头,))
    表 = _表单解(参.get("体"))
    是(表.get("topicId") == "2135498758_abc123__1", "topicId 该是 主人_tid__1: %r" % (表,))
    是(表.get("hostUin") == "2135498758", "hostUin 该是说说主人: %r" % (表,))
    是(表.get("uin") == 自己号, "uin 该是评论者自己: %r" % (表,))
    是(表.get("content") == "路过看看", "content 该原样过去: %r" % (表,))
    是(表.get("ref") == "feeds" and 表.get("feedsType") == "100", "ref/feedsType 不对: %r" % (表,))
    是(表.get("plat") == "qzone" and 表.get("source") == "ic", "plat/source 不对: %r" % (表,))
    是(表.get("platformid") == "52" and 表.get("paramstr") == "1", "platformid/paramstr 不对: %r" % (表,))
    是(表.get("qzreferrer") == "https://user.qzone.qq.com/%s" % 自己号,
       "qzreferrer 该是评论者空间: %r" % (表,))


def 测_不给主人就是评自己():
    原 = 假原()
    r = 空间.评说说(原, {"tid": "t1", "content": "自言自语"})
    是(r["status"] == "ok", "该成功: %r" % (r,))
    表 = _表单解(原.网页们[0].get("体"))
    是(表.get("topicId") == "%s_t1__1" % 自己号, "不给 target_uin 就评自己: %r" % (表,))
    是(r["data"]["target_uin"] == 自己号, "回包 target_uin 该是自己: %r" % (r["data"],))


def 测_业务码报错():
    原 = 假原({"码": 200, "数据": {"code": -10000, "message": "系统繁忙"}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x"})
    是(r["status"] == "failed" and r["retcode"] == -10000, "code 非 0 该原样回: %r" % (r,))
    是("系统繁忙" in r["message"], "message 该带服务端原话: %r" % (r,))

    原 = 假原({"码": 200, "数据": {"code": 0, "subcode": -4001, "message": "请先登录空间"}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x"})
    是(r["status"] == "failed" and r["retcode"] == -4001, "subcode 非 0 也该报: %r" % (r,))


def 测_不给commentid也算成功():
    原 = 假原({"码": 200, "数据": {"code": 0}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x"})
    是(r["status"] == "ok" and r["data"]["comment_id"] == "",
       "code 0 但没 commentid 不算失败: %r" % (r,))


def 测_HTTP与回包异常():
    原 = 假原({"码": 500, "数据": {}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x"})
    是(r["status"] == "failed" and r["retcode"] == 1500 and "HTTP 500" in r["message"],
       "HTTP 非 200 该报 1500: %r" % (r,))

    原 = 假原({"码": 200, "数据": {"_原文": "<html>风控</html>"}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x"})
    是(r["status"] == "failed" and "不是 JSON" in r["message"],
       "回包不是 JSON 该报清楚: %r" % (r,))


def 测_动作表登记():
    是("comment_qzone" in 空间.动作表, "动作表该有 comment_qzone")
    fn = 空间.动作表["comment_qzone"]
    原 = 假原()
    r = fn(原, {"tid": "t9", "content": "登记验证"})
    是(r["status"] == "ok", "从动作表取出来该能直接跑: %r" % (r,))


# ================================================================ 看说说详情（msgdetail_v6）


def 测_详情请求形状():
    import json as _j
    回 = {"tid": "abc123", "content": "正文", "cmtnum": 2, "ugc_right": 64,
          "commentlist": [
              {"tid": 11, "uin": 2135498758, "name": "他", "content": "好看",
               "create_time": 1797421147, "list_3": [
                   {"tid": 12, "uin": 1508472365, "name": "喵呜", "content": "谢谢",
                    "create_time": 1797421200}]},
              {"tid": 13, "uin": 10001, "name": "路人", "content": "路过", "create_time": 1797421300},
          ]}
    原 = 假原({"码": 200, "原文": _j.dumps(回, ensure_ascii=False)})
    r = 空间.看说说详情(原, {"tid": "abc123", "target_uin": 2135498758})
    是(r["status"] == "ok" and r["retcode"] == 0, "详情该成功: %r" % (r,))
    data = r["data"]
    是(data["tid"] == "abc123" and data["content"] == "正文", "tid/正文不对: %r" % (data,))
    是(data["comment_num"] == 2 and len(data["comments"]) == 2, "评论数不对: %r" % (data,))
    是(data["ugc_right"] == 64, "ugc_right 该原样带出: %r" % (data,))
    首 = data["comments"][0]
    是(首["comment_id"] == "11" and 首["uin"] == 2135498758 and 首["name"] == "他",
       "一级评论映射不对: %r" % (首,))
    是(首["content"] == "好看" and 首["time"] == 1797421147, "一级评论内容/时间不对: %r" % (首,))
    是(len(首["replies"]) == 1 and 首["replies"][0]["comment_id"] == "12"
       and 首["replies"][0]["content"] == "谢谢", "楼中楼映射不对: %r" % (首["replies"],))
    参 = 原.网页们[0]
    址 = 参.get("址") or ""
    是(址.startswith("https://h5.qzone.qq.com/proxy/domain/taotao.qq.com/"
                     "cgi-bin/emotion_cgi_msgdetail_v6?"), "详情口不对: %r" % (址,))
    for 片 in ("tid=abc123", "uin=2135498758", "t1_source=1", "not_trunc_con=1",
               "need_right=1", "not_adapt_outpic=1", "g_tk=5381", "pos=0", "num=20"):
        是(片 in 址, "详情请求缺 %s: %r" % (片, 址))
    是(参.get("体") is None, "详情是 GET，不该带体: %r" % (参,))


def 测_详情JSONP与报错():
    import json as _j
    正文 = _j.dumps({"tid": "t7", "content": "x", "cmtnum": 0}, ensure_ascii=False)
    原 = 假原({"码": 200, "原文": "_preloadCallback(%s);" % 正文})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "ok" and r["data"]["comment_num"] == 0, "JSONP 该能剥: %r" % (r,))

    原 = 假原({"码": 200, "原文": _j.dumps({"code": -3000, "message": "请先登录空间"})})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "failed" and r["retcode"] == -3000, "code 非 0 该报: %r" % (r,))

    原 = 假原({"码": 200, "原文": _j.dumps({"code": 0, "subcode": -4001, "tid": "t7"})})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "failed" and r["retcode"] == -4001, "subcode 非 0 也该报: %r" % (r,))

    原 = 假原({"码": 200, "原文": _j.dumps({"code": 0, "tid": "别的tid"})})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "failed" and "对不上" in r["message"], "tid 不匹配该报: %r" % (r,))

    原 = 假原({"码": 200, "原文": _j.dumps({"code": 0, "tid": "t7", "cmtnum": 0,
                                            "ugc_right": "不是数字"})})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "failed" and "ugc_right" in r["message"],
       "ugc_right 非数字该报: %r" % (r,))

    原 = 假原({"码": 200, "原文": "<html>风控</html>"})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "failed" and "不是 JSON" in r["message"], "非 JSON 该报: %r" % (r,))

    原 = 假原({"码": 403, "原文": ""})
    r = 空间.看说说详情(原, {"tid": "t7"})
    是(r["status"] == "failed" and "HTTP 403" in r["message"], "HTTP 非 200 该报: %r" % (r,))


# ================================================================ 楼中楼回复（addreply_ugc）


def 测_楼中楼请求形状():
    原 = 假原({"码": 200, "数据": {"code": 0, "subcode": 0, "data": {"id": "123456"}}})
    r = 空间.评说说(原, {"tid": "abc123", "content": "回你一句",
                         "target_uin": "2135498758",
                         "comment_id": "11", "comment_uin": 2135498758})
    是(r["status"] == "ok" and r["retcode"] == 0, "楼中楼该成功: %r" % (r,))
    是(r["data"]["comment_id"] == "123456", "新回复 id 该取 data.id: %r" % (r["data"],))
    是(r["data"]["parent_comment_id"] == "11", "父评论 id 该回带: %r" % (r["data"],))
    是(r["data"]["parent_comment_uin"] == 2135498758, "父评论作者该回带: %r" % (r["data"],))
    址 = 原.网页们[0].get("址") or ""
    是(址.startswith("https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/"
                     "cgi-bin/emotion_cgi_addreply_ugc?g_tk=5381"), "回复口不对: %r" % (址,))
    表 = _表单解(原.网页们[0].get("体"))
    是(表.get("topicId") == "2135498758_abc123", "回复的 topicId 不该带 __1: %r" % (表,))
    是(表.get("uin") == 自己号 and 表.get("hostuin") == 自己号,
       "uin/hostuin 都该是自己: %r" % (表,))
    是(表.get("hostUin") == "2135498758", "hostUin 该是说说主人: %r" % (表,))
    是(表.get("commentId") == "11" and 表.get("commentUin") == "2135498758",
       "父评论参数不对: %r" % (表,))
    是(表.get("content") == "回你一句", "纯回复不该带点名串: %r" % (表,))
    是(表.get("format") == "json" and 表.get("code_version") == "1",
       "format/code_version 不对: %r" % (表,))
    是(表.get("ref") == "", "ref 该是空串: %r" % (表,))
    是(表.get("qzreferrer") == "https://user.qzone.qq.com/2135498758",
       "qzreferrer 该是说说主人空间: %r" % (表,))
    头 = 原.网页们[0].get("头") or {}
    是("p_skey=ABCdef123" in (头.get("Cookie") or ""), "回复也要带 p_skey cookie: %r" % (头,))


def 测_楼中楼点名():
    原 = 假原({"码": 200, "数据": {"code": 0, "data": {"id": 7}}})
    r = 空间.评说说(原, {"tid": "t1", "content": "我也这么觉得",
                         "comment_id": "0", "comment_uin": "2135498758",
                         "reply_uin": "10003", "reply_name": "评论者"})
    是(r["status"] == "ok", "带点名的楼中楼该成功: %r" % (r,))
    是(r["data"]["comment_id"] == "7", "数字 id 该转字符串: %r" % (r["data"],))
    表 = _表单解(原.网页们[0].get("体"))
    是(表.get("content") == "@{uin:10003,nick:评论者,auto:1} 我也这么觉得",
       "点名串不对: %r" % (表.get("content"),))
    是(表.get("commentId") == "0", "编号 0 也是合法父评论: %r" % (表,))
    是(空间._点名转义("a%b,c}d") == "a%25bCc%7Dd",
       "点名转义顺序不对: %r" % (空间._点名转义("a%b,c}d"),))


def 测_楼中楼参数校验():
    原 = 假原()
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11"})
    是(r["retcode"] == 1400 and "一起给" in r["message"], "只给 comment_id 该 1400: %r" % (r,))
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_uin": 1})
    是(r["retcode"] == 1400 and "一起给" in r["message"], "只给 comment_uin 该 1400: %r" % (r,))
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "", "comment_uin": 1})
    是(r["retcode"] == 1400 and "不能是空" in r["message"], "空 comment_id 该 1400: %r" % (r,))
    for 坏 in ("abc", 0, -3):
        r = 空间.评说说(原, {"tid": "t1", "content": "x",
                             "comment_id": "11", "comment_uin": 坏})
        是(r["retcode"] == 1400 and "comment_uin" in r["message"],
          "comment_uin=%r 该 1400: %r" % (坏, r))
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11",
                         "comment_uin": 1, "reply_uin": 2})
    是(r["retcode"] == 1400 and "reply_name" in r["message"], "点名单给 uin 该 1400: %r" % (r,))
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11",
                         "comment_uin": 1, "reply_name": "某人"})
    是(r["retcode"] == 1400 and "reply_uin" in r["message"], "点名单给 name 该 1400: %r" % (r,))
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11",
                         "comment_uin": 1, "reply_uin": 0, "reply_name": "某人"})
    是(r["retcode"] == 1400 and "正的" in r["message"], "reply_uin=0 该 1400: %r" % (r,))
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11",
                         "comment_uin": 1, "reply_uin": 2, "reply_name": "  "})
    是(r["retcode"] == 1400 and "reply_name" in r["message"], "空 reply_name 该 1400: %r" % (r,))
    是(len(原.网页们) == 0, "参数不合格一律不发请求: %r" % (原.网页们,))


def 测_楼中楼回包报错():
    原 = 假原({"码": 200, "数据": {"code": 0, "subcode": -10002, "message": "评论失败"}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["status"] == "failed" and r["retcode"] == -10002, "subcode 非 0 该报: %r" % (r,))
    原 = 假原({"码": 200, "数据": {"code": -10000, "message": "系统繁忙"}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["status"] == "failed" and r["retcode"] == -10000 and "系统繁忙" in r["message"],
       "code 非 0 该带原话: %r" % (r,))
    原 = 假原({"码": 200, "数据": {"subcode": 0}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["retcode"] == 1500 and "整数 code" in r["message"], "缺 code 该 1500: %r" % (r,))
    原 = 假原({"码": 200, "数据": {"code": 0}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["retcode"] == 1500 and "没给回复 id" in r["message"], "没 data.id 该 1500: %r" % (r,))
    原 = 假原({"码": 200, "数据": {"code": 0, "data": {"id": -1}}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["retcode"] == 1500, "负数 id 也不行: %r" % (r,))
    原 = 假原({"码": 500, "数据": {}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["status"] == "failed" and "HTTP 500" in r["message"], "HTTP 非 200 该报: %r" % (r,))
    原 = 假原({"码": 200, "数据": {"_原文": "<html>x</html>"}})
    r = 空间.评说说(原, {"tid": "t1", "content": "x", "comment_id": "11", "comment_uin": 1})
    是(r["retcode"] == 1500 and "不是 JSON" in r["message"], "非 JSON 该报: %r" % (r,))


# ================================================================ 改说说权限（msgdetail_v6 → emotion_cgi_update）


详情体 = {"tid": "t1", "uin": 2135498758, "content": "正文一句", "cmtnum": 0,
          "ugc_right": 64, "richtype": 0, "conlist": [{"con": "正文一句"}],
          "feedversion": 1, "ver": 1, "to_sign": 0, "code_version": 1,
          "pic_template": "", "special_url": "", "richval": ""}


def _详情回(体=None):
    import json as _j
    return {"码": 200, "原文": _j.dumps(体 if 体 is not None else 详情体, ensure_ascii=False)}


def _更新回(**kw):
    import json as _j
    回 = {"code": 0, "subcode": 0}
    回.update(kw)
    return {"码": 200, "原文": _j.dumps(回, ensure_ascii=False)}


def 测_改权限重建体():
    原 = 假原(排队=[_详情回(), _更新回(ugc_right=4),
                    _详情回(dict(详情体, ugc_right=4))])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 4})
    是(r["status"] == "ok" and r["data"]["ugc_right"] == 4, "改权限该成功: %r" % (r,))
    是(len(原.网页们) == 3, "该读详情→提交→再核对三次请求: %d" % len(原.网页们))
    址 = 原.网页们[0].get("址") or ""
    是(址.startswith("https://h5.qzone.qq.com/proxy/domain/taotao.qq.com/"
                     "cgi-bin/emotion_cgi_msgdetail_v6?"), "第一步该读详情: %r" % (址,))
    是((原.网页们[1].get("址") or "").startswith(
        "https://h5.qzone.qq.com/proxy/domain/taotao.qzone.qq.com/"
        "cgi-bin/emotion_cgi_update?g_tk=5381"),
       "第二步该提交 update: %r" % (原.网页们[1].get("址"),))
    表 = _表单解(原.网页们[1].get("体"))
    是(表.get("ugc_right") == "4", "ugc_right 该覆盖成 4: %r" % (表,))
    是(表.get("con") == "正文一句", "整条正文要重新提交: %r" % (表,))
    是(表.get("hostuin") == "2135498758", "hostuin 该是说说主人: %r" % (表,))
    是(表.get("tid") == "t1" and 表.get("format") == "fs", "tid/format 不对: %r" % (表,))
    是(表.get("syn_tweet_verson") == "1" and 表.get("paramstr") == "1",
       "syn_tweet_verson/paramstr 不对: %r" % (表,))
    是(表.get("richtype") == "0" and 表.get("richval") == "", "纯文字该 richtype=0: %r" % (表,))
    是("allow_uins" not in 表, "非 16/128 不该带 allow_uins: %r" % (表,))


def 测_改权限图片重建():
    详 = dict(详情体, richtype=1,
              pic=[{"pic_id": "x,albumA,llocB,,22,300,400", "height": 300, "width": 400,
                    "smallurl": "http://img.qq.com/a?bo=%E5%9B%BE%2Cbo&x=1"}])
    原 = 假原(排队=[_详情回(详), _更新回(),
                    _详情回(dict(详, ugc_right=1))])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 1})
    是(r["status"] == "ok", "图片说说也该能改: %r" % (r,))
    表 = _表单解(原.网页们[1].get("体"))
    是(表.get("richtype") == "1", "图片说说 richtype=1: %r" % (表,))
    是(表.get("richval") == ",albumA,llocB,llocB,22,300,400,,0,0",
       "richval 拼错: %r" % (表.get("richval"),))
    是(表.get("pic_bo") == "图,bo\t图,bo", "pic_bo 该是 bo 值双份 tab 连: %r" % (表.get("pic_bo"),))


def 测_改权限图片缺信息():
    详 = dict(详情体, richtype=1, pic=[{"pic_id": "x,,,,,,,"}])
    原 = 假原(排队=[_详情回(详)])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 1})
    是(r["status"] == "failed" and r["retcode"] == 1500 and "图片信息" in r["message"],
       "拼不出图片信息该拒: %r" % (r,))
    是(len(原.网页们) == 1, "不许提交残缺更新: %d" % len(原.网页们))


def 测_改权限假成功():
    原 = 假原(排队=[_详情回(), _更新回(ugc_right=64), _详情回()])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 4})
    是(r["status"] == "failed" and "没生效" in r["message"],
       "回 ok 但权限没变该报: %r" % (r,))


def 测_改权限报错():
    原 = 假原(排队=[_详情回(), _更新回(subcode=-10002, message="不许改")])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 4})
    是(r["retcode"] == -10002 and "不许改" in r["message"], "subcode 非 0 该报: %r" % (r,))

    原 = 假原(排队=[{"码": 200, "原文": "<html>风控</html>"}])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 4})
    是(r["status"] == "failed" and "不是 JSON" in r["message"], "详情非 JSON 该报: %r" % (r,))

    原 = 假原(排队=[{"码": 403, "原文": ""}])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 4})
    是(r["retcode"] == 1500 and "HTTP 403" in r["message"], "详情 HTTP 非 200 该报: %r" % (r,))


def 测_改权限参数校验():
    原 = 假原()
    r = 空间.改说说权限(原, {"ugc_right": 4})
    是(r["retcode"] == 1400 and "tid" in r["message"], "缺 tid 该 1400: %r" % (r,))
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 2})
    是(r["retcode"] == 1400 and "1/4/16/64/128" in r["message"], "非法权限该 1400: %r" % (r,))
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": "abc"})
    是(r["retcode"] == 1400 and "数字" in r["message"], "非数字权限该 1400: %r" % (r,))
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 16})
    是(r["retcode"] == 1400 and "target_uins" in r["message"], "16 不给名单该 1400: %r" % (r,))
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 16, "target_uins": ["abc"]})
    是(r["retcode"] == 1400 and "target_uins" in r["message"], "名单有乱码该 1400: %r" % (r,))
    是(len(原.网页们) == 0, "参数不合格不发请求: %r" % (原.网页们,))


def 测_改权限部分可见():
    原 = 假原(排队=[_详情回(), _更新回(),
                    _详情回(dict(详情体, ugc_right=16))])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 16, "target_uins": [111, "222"]})
    是(r["status"] == "ok", "16 带名单该成功: %r" % (r,))
    表 = _表单解(原.网页们[1].get("体"))
    是(表.get("allow_uins") == "111|222", "allow_uins 该用 | 连: %r" % (表,))


def 测_改权限HTML回包():
    html = ('<html><body><script type="text/javascript"> var cb;'
            'try{document.domain="h5.qzone.qq.com";cb=frameElement.callback;}'
            'catch(e){} frameElement.callback({"code":0,"subcode":0}); '
            '</script></body></html>')
    原 = 假原(排队=[_详情回(), {"码": 200, "原文": html},
                    _详情回(dict(详情体, ugc_right=4))])
    r = 空间.改说说权限(原, {"tid": "t1", "ugc_right": 4})
    是(r["status"] == "ok", "format=fs 的 HTML 回调该能解: %r" % (r,))


if __name__ == "__main__":
    测_缺参数()
    测_请求形状()
    测_不给主人就是评自己()
    测_业务码报错()
    测_不给commentid也算成功()
    测_HTTP与回包异常()
    测_动作表登记()
    测_详情请求形状()
    测_详情JSONP与报错()
    测_楼中楼请求形状()
    测_楼中楼点名()
    测_楼中楼参数校验()
    测_楼中楼回包报错()
    测_改权限重建体()
    测_改权限图片重建()
    测_改权限图片缺信息()
    测_改权限假成功()
    测_改权限报错()
    测_改权限参数校验()
    测_改权限部分可见()
    测_改权限HTML回包()
    print("PASS —— 测试空间评论 全绿，共 %d 断言" % 断言数[0])
