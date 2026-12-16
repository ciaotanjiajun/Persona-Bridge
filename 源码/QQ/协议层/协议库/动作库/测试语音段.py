#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试语音段.py —— 语音/视频元素（commonElem 48 的图片形状）分类的离线断言。

2026-12-16 23:00 查到的坑：
  QQ 语音/视频在这套元素里也是 commonElem(serviceType=48)+MsgInfo，文件名是
  <md5>.amr / <md5>.mp4 —— 解图片 一律当「图片」交出去：
    · 机器端拿 [CQ:image,file=<md5>.amr,url=] 去 get_image 查图片缓存 → 必失败，
      日志刷「取图片失败(…amr): 本机缓存里找不到 …amr」（当晚上百条）
    · 语音根本进不了 record 分支，她听不到；机器端 describe_voice 也还没定义
现在：按后缀分开 —— 音频→record（本机有文件就带 file:// 路径）、视频→video；
      片段转文本 的 record 带 url，另加 video 分支。

跑法：python3 测试语音段.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import 造  # noqa: E402
import 解树  # noqa: E402
from 解树 import 解一个元素, 片段转文本  # noqa: E402

断言数 = [0]

语音名 = "0123456789abcdef0123456789abcdef.amr"
视频名 = "53ca4cb8ae11e2f040ff23577ba0842d.mp4"


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _图片形元素(文件名, 大小=1234, 路径="", 域名=""):
    """照 解图片 的取值路径拼：commonElem{1:48, 2: MsgInfo{1:{1:{1:{1:大小,4:名字,6:宽,7:高},
    2:{1:路径,3:域名}}}}, 3:20}。"""
    信息 = 造.拼(造.含零变长(1, 大小), 造.字节段(4, 文本=文件名),
                 造.含零变长(6, 10), 造.含零变长(7, 20))
    内层 = 造.字节段(1, 数据=信息)
    中层 = 造.字节段(1, 数据=内层)
    if 路径 or 域名:
        二 = 造.拼(造.字节段(1, 文本=路径), 造.字节段(3, 文本=域名))
        中层 = 造.拼(中层, 造.字节段(2, 数据=二))
    msg = 造.字节段(1, 数据=中层)
    内 = 造.拼(造.含零变长(1, 48), 造.字节段(2, 数据=msg), 造.含零变长(3, 20))
    return 造.字节段(53, 数据=内)


def 测_语音解成record():
    段 = 解一个元素(_图片形元素(语音名, 大小=4321))
    是(段 and 段.get("类型") == "record", "语音该解成 record: %r" % (段,))
    是(段.get("fileName") == 语音名, "文件名丢了: %r" % (段,))
    是(段.get("md5") == "0123456789abcdef0123456789abcdef", "md5 丢了: %r" % (段,))
    是(段.get("fileSize") == 4321, "大小该带出来: %r" % (段,))
    是(段.get("url") == "", "假名字不该有本地路径: %r" % (段,))


def 测_视频解成video():
    段 = 解一个元素(_图片形元素(视频名))
    是(段 and 段.get("类型") == "video", "视频该解成 video: %r" % (段,))
    是(段.get("fileName") == 视频名, "文件名丢了: %r" % (段,))
    是(段.get("md5") == "53ca4cb8ae11e2f040ff23577ba0842d", "md5 丢了: %r" % (段,))


def 测_真图片还是图片():
    段 = 解一个元素(_图片形元素("8CB6AFC0390CB1B62D7F2277C4FCB498.jpg",
                             路径="/download?appid=1407", 域名="multimedia.nt.qq.com.cn"))
    是(段 and 段.get("类型") == "图片", "真图片不能被改类型: %r" % (段,))


def 测_片段转文本带url():
    段 = {"类型": "record", "fileName": 语音名, "md5": "e5" * 16,
          "fileSize": 4321, "url": "file:///tmp/x.amr"}
    文 = 片段转文本(段)
    是(文.startswith("[CQ:record,file=" + 语音名), "record 文本头错: %s" % 文)
    是("md5=" in 文 and "size=4321" in 文, "record 该带 md5/size: %s" % 文)
    是("url=file:///tmp/x.amr" in 文, "record 该带 url: %s" % 文)
    段2 = {"类型": "video", "fileName": 视频名, "url": ""}
    是(片段转文本(段2) == "[CQ:video,file=%s]" % 视频名,
      "video 文本错: %s" % 片段转文本(段2))
    段3 = {"类型": "video", "fileName": 视频名, "url": "file:///tmp/x.mp4"}
    是("url=file:///tmp/x.mp4" in 片段转文本(段3), "video 该带 url: %s" % 片段转文本(段3))


def 测_本机缓存找地址():
    旧 = 解树._QQ缓存
    try:
        with tempfile.TemporaryDirectory() as tmp:
            解树._QQ缓存 = tmp
            目录 = os.path.join(tmp, "Ptt", "2026-12", "Ori")
            os.makedirs(目录)
            with open(os.path.join(目录, 语音名), "wb") as f:
                f.write(b"SILK")
            段 = 解一个元素(_图片形元素(语音名))
            是(段.get("url", "").startswith("file://"), "该找到本地语音: %r" % (段,))
            是(段.get("url", "").endswith(语音名), "本地路径该指到那个文件: %r" % (段,))
    finally:
        解树._QQ缓存 = 旧


if __name__ == "__main__":
    测_语音解成record()
    测_视频解成video()
    测_真图片还是图片()
    测_片段转文本带url()
    测_本机缓存找地址()
    print("PASS —— 测试语音段 全绿，共 %d 断言" % 断言数[0])
