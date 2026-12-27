#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试gotrpc回包.py —— gotrpc 接口的回包必须解得出内容（永久测试，不依赖 QQ）。

2026-12-19 任务138 实锤：`get_qzone_public_feeds`（空友推荐说说）**永远返回 `{}`**，
查不出任何 feed，于是 `comment_qzone_public_feed` 也没有 feed 可评。

读码根因（`动作库/空间.py:_gotrpc`）：它按 emotion_cgi 那套取 `r["数据"]["data"]`，
但 gotrpc 的回包是**带回调套壳的 JSON**（浏览器端是 `_Callback({...});`），
`取网页` 解不开时把原文塞进 `数据["_原文"]` —— `回.get("data")` 永远为空。
同文件其它 qzone 接口走的都是「`原文": True` + `_解析qzone`」三步，这里漏了。

改法：`_gotrpc` 也走 原文 + `_解析qzone`；code/subcode 非 0 判被拒；有没有 `data` 一层套子都认。

跑法：python3 测试gotrpc回包.py（全绿打 PASS，断言失败退出码 1）。
"""

import json
import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import space as 空间  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 解(文):
    return 空间._解析qzone({}, 文)


def 测_解析qzone各种壳():
    要 = {"feeds": [{"id": "abc"}], "hasmore": 1}
    纯 = json.dumps({"code": 0, "data": 要})
    是(解(纯) == {"code": 0, "data": 要}, "纯 JSON 要原样解出")
    是(解('cb(%s);' % 纯) == {"code": 0, "data": 要}, "JSONP 套壳要解出")
    是(解('_Callback(%s);' % 纯) == {"code": 0, "data": 要}, "_Callback 套壳要解出")
    是(解('frameElement.callback(%s);' % 纯) == {"code": 0, "data": 要},
       "frameElement.callback 套壳要解出")
    是(解('<html><body><script>var cb;try{document.domain="h5.qzone.qq.com";'
          'cb=frameElement.callback;}catch(e){}</script>'
          '<script>frameElement.callback(%s);</script></body></html>' % 纯)
       == {"code": 0, "data": 要}, "HTML 里带 try{} 的回调也要切出 JSON")
    是(解("<html>502 Bad Gateway</html>") == {}, "HTML 报错页要当空，不许抛")
    是(解("") == {}, "空回包要当空")


class 假原:
    """替掉原语：直接给 取网页 的返回，记下调用参数。"""

    def __init__(self, 回):
        self.回 = 回
        self.参数 = None

    def 调(self, 名, 参=None):
        if 名 == "换cookie罐":
            return {"罐": {"p_skey": "test_skey"}}
        if 名 == "算令牌":
            return 12345
        if 名 == "取自己账号":
            return 1508472365
        if 名 == "取网页":
            self.参数 = 参
            return self.回
        return None


def 调gotrpc(回包原文, 码=200):
    原 = 假原({"码": 码, "原文": 回包原文})
    return 空间._gotrpc(原, "trpc.qzone.feeds_reader.FeedsReader",
                       "GetPublicRecomFeeds", "0x9a38", "0", {"refresh_id": "x"}), 原


def 测_gotrpc要原文():
    要 = {"feeds": [{"id": "abc"}], "hasmore": 1}
    值, 原 = 调gotrpc('_Callback(%s);' % json.dumps({"code": 0, "data": 要}))
    是(原.参数 and 原.参数.get("原文") is True,
       "_gotrpc 必须向 取网页 要原文（不然套壳解不开）")
    是(值 == 要, "带 data 套子时解出 data 里的内容，实际 %s" % 值)


def 测_gotrpc无data套子():
    要 = {"feeds": [{"id": "abc"}]}
    值, _ = 调gotrpc(json.dumps({"code": 0, "foo": 1}) + "")
    是(值 == {"code": 0, "foo": 1}, "没有 data 套子时返回整包（不许丢成空）")
    值2, _ = 调gotrpc('_Callback(%s);' % json.dumps({"code": 0, **要}))
    是(值2 == {"code": 0, **要}, "回调套壳且无 data 时返回整包")


def 测_gotrpc被拒要报():
    for 回 in ({"code": -3000, "message": "请先登录空间"},
               {"code": 0, "subcode": -4001, "message": "登录态失效"}):
        try:
            调gotrpc(json.dumps(回))
        except RuntimeError as e:
            是("被拒" in str(e), "code/subcode 非 0 要报「被拒」，实际 %s" % e)
            continue
        是(False, "code/subcode 非 0 却没报错：%s" % 回)


def 测_gotrpc非JSON要报():
    try:
        调gotrpc("<html>502</html>")
    except RuntimeError as e:
        是("不是 JSON" in str(e), "HTML 报错页要如实报，不许当空成功")
    else:
        是(False, "非 JSON 回包应当报错")


def 测_gotrpc_HTTP错要报():
    try:
        调gotrpc("{}", 码=502)
    except RuntimeError as e:
        是("HTTP 502" in str(e), "HTTP 非 200 要报出来")
    else:
        是(False, "HTTP 502 应当报错")


if __name__ == "__main__":
    测_解析qzone各种壳()
    测_gotrpc要原文()
    测_gotrpc无data套子()
    测_gotrpc被拒要报()
    测_gotrpc非JSON要报()
    测_gotrpc_HTTP错要报()
    print("PASS %d 断言" % 断言数[0])
