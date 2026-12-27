#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试空间配图.py —— 发说说带图全链路（永久测试，不连 QQ）。

2026-12-19 任务140 实锤：机器端画了图、把本地路径塞进 images 发过来，
连接端 `发说说` **根本不读 images** —— 图静默丢掉，文字照样发布成功，
机器端日志照写「配图 N 张」。任务141 接通上传+配图，本测试锁三件事：

1. `上传空间图片` 的 multipart 体、`shine0_Callback` 套壳回包、错误码要如实报；
2. `发说说` 带 images 时表单必须有 richtype/richval/pic_template/subrichtype，
   不带 images 时**一个 rich 字段都不许有**（别让服务端把纯文字当图片贴）；
3. 回执里的 `images_in_post` 必须是**回读详情数出来的**，不是本地数出来的 ——
   服务端没真收下就回 0，不许再撒一次谎。

跑法：python3 测试空间配图.py（全绿打 PASS；断言失败退出码 1）。
"""

import base64
import json
import os
import struct
import sys
import tempfile
import urllib.parse

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import space as 空间  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 造PNG(宽=3, 高=5):
    return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR"
            + struct.pack(">II", 宽, 高) + b"\x08\x06\x00\x00\x00" + b"\x00" * 8)


def 造GIF(宽=7, 高=9):
    return b"GIF89a" + struct.pack("<HH", 宽, 高) + b"\x00" * 8


def 造JPEG(宽=11, 高=13):
    return (b"\xff\xd8" + b"\xff\xc0" + struct.pack(">H", 17) + b"\x08"
            + struct.pack(">HH", 高, 宽) + b"\x00" * 12)


def 造WEBP(宽=21, 高=23):
    # RIFF(12) + "VP8X"+块长(8) + 标志/保留(4) + 画布宽-1(3) + 画布高-1(3)
    return (b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"VP8X" + b"\x00" * 4
            + b"\x00" * 4
            + (宽 - 1).to_bytes(3, "little") + (高 - 1).to_bytes(3, "little"))


class 假原:
    """替掉原语：取网页 按队列回包，并把每次参数记下来。"""

    def __init__(self, 队列):
        self.队列 = list(队列)
        self.参数 = []

    def 调(self, 名, 参=None):
        if 名 == "换cookie罐":
            return {"罐": {"p_skey": "sk_test"}}
        if 名 == "算令牌":
            return 99
        if 名 == "取自己账号":
            return 10001
        if 名 == "取网页":
            self.参数.append(dict(参 or {}))
            if not self.队列:
                raise AssertionError("取网页 被多调了一次：%s" % (参 or {}).get("址"))
            return self.队列.pop(0)
        return None

    def 找(self, 关键字):
        for p in self.参数:
            if 关键字 in str(p.get("址") or ""):
                return p
        return None


def 上传回包(data, ret=0, 壳="shine0_Callback"):
    文 = json.dumps({"ret": ret, "msg": "" if ret == 0 else "拒绝", "data": data},
                    ensure_ascii=False)
    return {"码": 200, "原文": "%s(%s);" % (壳, 文)}


上传好的 = {"albumid": "ALB1", "lloc": "LL1", "sloc": "SL1",
            "width": 800, "height": 600, "url": "http://img.example/a.jpg?bo=9_8_7"}


def 测_量图各种头():
    是(空间._量图(造PNG(3, 5)) == (3, 5), "PNG 宽高要读得对")
    是(空间._量图(造GIF(7, 9)) == (7, 9), "GIF 宽高要读得对")
    是(空间._量图(造JPEG(11, 13)) == (11, 13), "JPEG 宽高要读得对（SOF 段）")
    是(空间._量图(造WEBP(21, 23)) == (21, 23), "WebP(VP8X) 宽高要读得对")
    是(空间._量图(b"") == (0, 0), "空数据要回 (0,0)，不许抛")
    是(空间._量图(b"not an image at all") == (0, 0), "认不出的要回 (0,0)，不许瞎猜")


def 测_多段体():
    边, 体 = 空间._多段([("a", "1"), ("filename", "x.png")],
                        [("picfile", "x.png", "image/png", b"ABC")])
    是(边.startswith("----QzoneUpload") and len(边) > 20, "边界要带随机串")
    是(体.startswith(("--%s\r\n" % 边).encode()), "首段要以 --边界 开头")
    是(b'name="a"\r\n\r\n1\r\n' in 体, "普通字段要成段")
    是(b'name="picfile"; filename="x.png"' in 体, "文件段要带 filename")
    是(b"Content-Type: image/png\r\n\r\nABC\r\n" in 体, "文件段要带 MIME + 原始字节")
    是(体.endswith(("--%s--\r\n" % 边).encode()), "结尾要 --边界-- + CRLF")


def 测_读图源本地与内联():
    夹 = tempfile.mkdtemp()
    路 = os.path.join(夹, "a.png")
    数据0 = 造PNG(3, 5)
    with open(路, "wb") as f:
        f.write(数据0)
    数据, 名, mime, 宽, 高 = 空间._读图源(路)
    是(数据 == 数据0, "本地文件要原样读出来")
    是(mime == "image/png", "按真实字节判 MIME，不看扩展名")
    是((宽, 高) == (3, 5), "本地图也要顺手量出宽高")
    是(名.endswith(".png"), "文件名要带扩展名")
    数据, 名, mime, _, _ = 空间._读图源("base64://" + base64.b64encode(数据0).decode())
    是(数据 == 数据0 and mime == "image/png", "base64:// 要解得出")
    数据, _, mime, _, _ = 空间._读图源("data:image/png;base64," + base64.b64encode(数据0).decode())
    是(数据 == 数据0 and mime == "image/png", "data: 内联要解得出")
    中文 = os.path.join(夹, "中文名字.png")
    with open(中文, "wb") as f:
        f.write(数据0)
    _, 名, _, _, _ = 空间._读图源(中文)
    是(名.isascii(), "multipart 里的文件名要 ASCII（中文名不许直接塞头里）")
    是(名.endswith(".png"), "中文名清洗后扩展名要留住")
    try:
        空间._读图源(os.path.join(夹, "没有这个文件.png"))
    except Exception as e:                                        # noqa: BLE001
        是("No such file" in str(e) or "没有这个" in str(e), "文件不存在要如实报")
    else:
        是(False, "文件不存在却没报错")


def 测_上传成功():
    原 = 假原([上传回包(上传好的)])
    路 = os.path.join(tempfile.mkdtemp(), "a.png")
    with open(路, "wb") as f:
        f.write(造PNG(8, 6))
    r = 空间.上传空间图片(原, {"file": 路})
    是(r["status"] == "ok", "上传成功要回 ok，实际 %s" % r.get("message"))
    是(r["data"]["album"] == "ALB1" and r["data"]["lloc"] == "LL1", "album/lloc 要解出来")
    是(r["data"]["sloc"] == "SL1", "sloc 要解出来")
    是(r["data"]["bo"] == "9_8_7", "回包 URL 里的 bo 要取出来")
    参 = 原.找("cgi_upload_image")
    是(参 is not None, "要打到 cgi_upload_image")
    是("g_tk=99" in 参["址"], "上传也要带 g_tk")
    是(str(参["头"].get("Content-Type") or "").startswith("multipart/form-data; boundary="),
       "必须是 multipart（纯 form 上传口不认图）")
    是("p_skey=sk_test" in 参["头"].get("Cookie", ""), "cookie 要带 p_skey")
    是("uin=o10001" in 参["头"].get("Cookie", ""), "cookie 的 uin 要带 o 前缀")
    原样 = 参["体"]
    for 键 in (b"uploadtype", b"albumtype", b"p_skey", b"output_type", b"shine0_Callback"):
        是(键 in 原样, "multipart 体里要有 %s 字段" % 键.decode())
    是(原样.count(b'name="filename"; filename="a.png"') == 1,
       "filename 必须是**文件段**（真机 -432 就是这里踩的）")
    是(原样.count(b'name="picfile"; filename="a.png"') == 1,
       "picfile 也要在同一次请求里（两个文件段都要有）")
    是(b'name="filename"\r\n\r\n' not in 原样,
       "filename 不许退化成普通文本字段，否则服务端不认图")


def 测_上传失败要如实报():
    路 = os.path.join(tempfile.mkdtemp(), "a.png")
    with open(路, "wb") as f:
        f.write(造PNG(8, 6))
    for 回, 关键词 in (
            (上传回包({}, ret=100), "ret=100"),
            # 真机 -432 的形状：ret 藏在 data 里，外层没有 ret —— 不许当成成功
            ({"码": 200, "原文": 'shine0_Callback({"data": {"ret": -432, "msg": "不支持"}});'},
             "ret=-432"),
            (上传回包({"lloc": "LL1"}), "缺 albumid/lloc"),
            ({"码": 502, "数据": {"_原文": "bad gateway"}}, "HTTP 502"),
            ({"码": 200, "原文": "<html>502</html>"}, "不是 JSON")):
        r = 空间.上传空间图片(假原([回]), {"file": 路})
        是(r["status"] == "failed", "失败要回 failed：%s" % (回,))
        是(关键词 in r["message"], "失败原因要含「%s」，实际「%s」" % (关键词, r["message"]))


def 测_上传非string壳也认():
    # 有的网关回 JSONP 前缀不叫 shine0_Callback；解析逻辑不能只认一种壳
    原 = 假原([上传回包(上传好的, 壳="_Callback")])
    路 = os.path.join(tempfile.mkdtemp(), "a.png")
    with open(路, "wb") as f:
        f.write(造PNG(8, 6))
    r = 空间.上传空间图片(原, {"file": 路})
    是(r["status"] == "ok", "_Callback 壳也要解得出")


详情放图 = {"code": 0, "tid": "TID1", "content": "测试配图", "richtype": 1,
            "pic": [{"pic_id": "PID1,ALB1,LL1,SL1,22", "width": 800, "height": 600,
                     "url1": "http://img.example/a.jpg?bo=9_8_7"}]}


def 造发布原(图=True, 详情=None, 上传回=None):
    队列 = [上传回 or 上传回包(上传好的), {"码": 200, "数据": {"code": 0, "t1_tid": "TID1"}}]
    if 图:
        队列.append({"码": 200, "原文": json.dumps(详情 if 详情 is not None else 详情放图,
                                                 ensure_ascii=False)})
    return 假原(队列)


def 测_发说说带图():
    路 = os.path.join(tempfile.mkdtemp(), "a.png")
    with open(路, "wb") as f:
        f.write(造PNG(800, 600))
    原 = 造发布原()
    r = 空间.发说说(原, {"content": "测试配图", "images": [路]})
    是(r["status"] == "ok", "带图发布要成功，实际 %s" % r.get("message"))
    是(r["data"]["tid"] == "TID1", "tid 要解出来")
    是(r["data"]["images"] == 1, "回执要报上传了几张")
    是(r["data"]["images_in_post"] == 1, "images_in_post 要按详情数（真带上了 1 张）")
    体 = urllib.parse.parse_qs(原.找("publish_v6")["体"], keep_blank_values=True)
    是(体.get("richtype") == ["1"], "表单要有 richtype=1")
    是(体.get("subrichtype") == ["1"], "表单要有 subrichtype=1")
    是(体.get("pic_template") == [""], "表单要有 pic_template（哪怕空）")
    是(体.get("richval") == [",ALB1,LL1,SL1,22,600,800,,0,0"],
       "richval 要按 ,album,lloc,sloc,type,height,width,,0,0 拼，实际 %s" % 体.get("richval"))
    是(体.get("con") == ["测试配图"], "正文要照发")


def 测_发说说不带图():
    原 = 假原([{"码": 200, "数据": {"code": 0, "t1_tid": "TID2"}}])
    r = 空间.发说说(原, {"content": "只有文字"})
    是(r["status"] == "ok", "纯文字发布要成功")
    是(r["data"]["images"] == 0, "没图时 images 要 0")
    是(r["data"]["images_in_post"] == -1, "没图时不去读详情，images_in_post 要 -1")
    体 = urllib.parse.parse_qs(原.找("publish_v6")["体"], keep_blank_values=True)
    for 键 in ("richtype", "richval", "pic_template", "subrichtype"):
        是(键 not in 体, "纯文字说说**不许**出现 %s（否则服务端可能当残图）" % 键)
    是(体.get("con") == ["只有文字"], "正文要照发")


def 测_发说说上传失败就不发():
    路 = os.path.join(tempfile.mkdtemp(), "a.png")
    with open(路, "wb") as f:
        f.write(造PNG(8, 6))
    原 = 假原([上传回包({}, ret=100)])
    r = 空间.发说说(原, {"content": "测试配图", "images": [路]})
    是(r["status"] == "failed", "图没传上去就不许发（不然是半成品）")
    是("配图第 1 张" in r["message"], "要说清是第几张没传上去，实际「%s」" % r["message"])
    是(原.找("publish_v6") is None, "上传失败后**一次**发布都不该发生")


def 测_服务端没带图要如实说():
    路 = os.path.join(tempfile.mkdtemp(), "a.png")
    with open(路, "wb") as f:
        f.write(造PNG(8, 6))
    原 = 造发布原(详情={"code": 0, "tid": "TID1", "pic": []})
    r = 空间.发说说(原, {"content": "测试配图", "images": [路]})
    是(r["status"] == "ok", "文字确实发出去了，整体还是 ok")
    是(r["data"]["images_in_post"] == 0,
       "详情里没有图就必须回 0（机器端靠这个说真话，不许按本地图数糊弄）")
    原2 = 造发布原(详情=None)
    原2.队列[-1] = {"码": 500, "数据": {"_原文": "oops"}}
    r2 = 空间.发说说(原2, {"content": "测试配图", "images": [路]})
    是(r2["status"] == "ok", "详情读不到不影响「说说已发布」这个事实")
    是(r2["data"]["images_in_post"] == -1, "详情读不到要回 -1（未知），不许冒充 0 或 1")


def 测_详情图们():
    图 = 空间._详情图们(详情放图)
    是(len(图) == 1, "一张图要摊平出一条")
    是(图[0]["album"] == "ALB1" and 图[0]["lloc"] == "LL1", "pic_id 里的 album/lloc 要切出来")
    是(图[0]["sloc"] == "SL1", "sloc 取第 4 段")
    是((图[0]["width"], 图[0]["height"]) == (800, 600), "宽高要解出来")
    是(图[0]["bo"] == "9_8_7", "URL 里的 bo 要取出来")
    是(空间._详情图们({}) == [], "没 pic 的详情要回空表，不许抛")
    是(len(空间._详情图们({"pic": [{"pic_id": "", "b_width": 10, "b_height": 20}]})) == 1,
       "老回包只有 b_width/b_height 也要算一张")


if __name__ == "__main__":
    测_量图各种头()
    测_多段体()
    测_读图源本地与内联()
    测_上传成功()
    测_上传失败要如实报()
    测_上传非string壳也认()
    测_发说说带图()
    测_发说说不带图()
    测_发说说上传失败就不发()
    测_服务端没带图要如实说()
    测_详情图们()
    print("PASS %d 断言" % 断言数[0])
