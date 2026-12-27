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

import make as 造  # noqa: E402
import untree as 解树  # noqa: E402
from untree import 解一个元素, 片段转文本  # noqa: E402

断言数 = [0]

语音名 = "0123456789abcdef0123456789abcdef.amr"
视频名 = "53ca4cb8ae11e2f040ff23577ba0842d.mp4"


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _图片形元素(文件名, 大小=1234, 路径="", 域名="", uuid="", 时长=0,
                语音格式=0, 哈希="", 存储号=0):
    """照 解图片 的取值路径拼：commonElem{1:48, 2: MsgInfo{1:{1:{1:{1:大小,4:名字,6:宽,7:高},
    2:{1:路径,3:域名}}}}, 3:20}。

    语音额外带：FileInfo.2 哈希 / FileInfo.5 类型.4 语音格式 / FileInfo.8 时长；
    IndexNode.2 fileUuid / IndexNode.3 storeId（fetch_ptt_text 的 fileId）。
    """
    类型 = 造.拼()
    if 语音格式:
        类型 = 造.拼(类型, 造.含零变长(4, 语音格式))
    信息 = 造.拼(造.含零变长(1, 大小), 造.字节段(4, 文本=文件名),
                 造.含零变长(6, 10), 造.含零变长(7, 20))
    if 哈希:
        信息 = 造.拼(信息, 造.字节段(2, 文本=哈希))
    if 语音格式:
        信息 = 造.拼(信息, 造.字节段(5, 数据=类型))
    if 时长:
        信息 = 造.拼(信息, 造.含零变长(8, 时长))
    内层 = 造.字节段(1, 数据=信息)          # IndexNode.1 = FileInfo
    if uuid:
        内层 = 造.拼(内层, 造.字节段(2, 文本=uuid))      # IndexNode.2 = fileUuid
    if 存储号:
        内层 = 造.拼(内层, 造.含零变长(3, 存储号))       # IndexNode.3 = storeId
    中层 = 造.字节段(1, 数据=内层)          # MsgInfoBody.1 = IndexNode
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


def 测_语音带ptt字段():
    """fetch_ptt_text 要的四个字段：fileUuid / fileId(storeId) / duration / voiceFormat。"""
    段 = 解一个元素(_图片形元素(语音名, 大小=9054, uuid="u_abc123", 时长=5,
                              语音格式=1, 哈希="ab" * 16, 存储号=778899))
    是(段 and 段.get("类型") == "record", "语音该解成 record: %r" % (段,))
    是(段.get("fileUuid") == "u_abc123", "fileUuid 丢了: %r" % (段,))
    是(段.get("fileId") == 778899, "fileId(storeId) 丢了: %r" % (段,))
    是(段.get("duration") == 5, "duration 丢了: %r" % (段,))
    是(段.get("voiceFormat") == 1, "voiceFormat 丢了: %r" % (段,))
    是(段.get("md5") == "ab" * 16, "fileHash 该当 md5: %r" % (段,))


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


def 测_转写回执解出文本():
    """0x210/61 语音转写回执 → notice/ptt_trans（真机结构照抄，2026-12-17 抓包）。"""
    文 = "不是，这玩意儿咋溜呀？我就问咋反制呀？"
    消息 = 造.拼(
        造.字节段(1, 数据=造.拼(造.含零变长(1, 1508472365),
                              造.字节段(2, 文本="u_EfZnj913nPI4AW9MNGJNEg"))),
        造.字节段(2, 数据=造.拼(造.含零变长(1, 528), 造.含零变长(2, 61),
                              造.含零变长(5, 33315), 造.含零变长(6, 1797490934))),
        造.字节段(3, 数据=造.拼(
            造.字节段(1, 数据=造.拼()),
            造.字节段(2, 数据=造.拼(
                造.含零变长(1, 1),
                造.字节段(2, 数据=造.拼(
                    造.含零变长(1, 1709492975), 造.含零变长(2, 1), 造.含零变长(3, 0),
                    造.含零变长(4, len(文.encode())), 造.含零变长(5, 10044),
                    造.含零变长(6, 0), 造.含零变长(7, len(文.encode())),
                    造.字节段(8, 文本=文), 造.含零变长(9, 2141413260),
                    造.含零变长(10, 1047671116), 造.含零变长(11, 1),
                    造.字节段(12, 文本="E52CF36D79C267B27C5A0BAF1210AB64"))))))),
    )
    事件 = 解树.包转事件(造.拼(造.字节段(1, 数据=消息)), 1508472365)
    是(len(事件) == 1, "该解出一条事件: %r" % (事件,))
    ev = 事件[0]
    是(ev.get("post_type") == "notice", "转写回执不是聊天消息: %r" % (ev,))
    是(ev.get("notice_type") == "ptt_trans", "notice_type 该是 ptt_trans: %r" % (ev,))
    是(ev.get("message_id") == 1709492975, "mid 丢了: %r" % (ev,))
    是(ev.get("text") == 文, "文本解错: %r" % (ev,))
    是(ev.get("group_id") == 1047671116, "群号丢了: %r" % (ev,))
    是(ev.get("user_id") == 2141413260, "发送者丢了: %r" % (ev,))


def 测_取语音文件():
    """get_record_file：裸文件名 → 本机缓存路径；文件晚落盘要等，找不到回 1404。"""
    import time
    import voice as 语音
    原 = 语音._本地音频路径
    with tempfile.TemporaryDirectory() as tmp:
        路 = os.path.join(tmp, 语音名)
        with open(路, "wb") as f:
            f.write(b"#!SILK_V3")
        真 = os.path.realpath(路)
        try:
            # 1) 文件就在：立刻 ok，path/url 都是真路径
            语音._本地音频路径 = lambda 名: 路 if 名 == 语音名 else ""
            回 = 语音.取语音文件(None, {"file": 语音名})
            是(回.get("status") == "ok", "文件在本机该成功: %r" % (回,))
            数据 = 回.get("data") or {}
            是(数据.get("path") == 真, "path 该是真实路径: %r" % (数据,))
            是(数据.get("url") == "file://" + 真, "url 该是 file:// 绝对路径: %r" % (数据,))

            # 2) 晚 0.4 秒才出现（QQ 客户端写文件比事件晚约 1 秒）→ 短轮询该等到
            次 = {"n": 0}

            def 晚到(名):
                次["n"] += 1
                return 路 if 次["n"] >= 3 else ""

            语音._本地音频路径 = 晚到
            回2 = 语音.取语音文件(None, {"file": 语音名, "wait": 1.5})
            是(回2.get("status") == "ok", "晚落盘也该等到: %r" % (回2,))
            是(次["n"] == 3, "该轮询到文件出现为止: %r" % (次,))

            # 3) 一直不出现 + wait=0 → 1404，不磨蹭
            语音._本地音频路径 = lambda 名: ""
            t0 = time.time()
            回3 = 语音.取语音文件(None, {"file": 语音名, "wait": 0})
            是(回3.get("retcode") == 1404, "找不到该回 1404: %r" % (回3,))
            是(time.time() - t0 < 0.5, "wait=0 不该等")
            是("找不到" in str(回3.get("message")), "错误该说清楚: %r" % (回3,))

            # 4) 缺 file → 1400；动作表要登记
            是(语音.取语音文件(None, {}).get("retcode") == 1400, "缺 file 该回 1400")
            是(语音.动作表.get("get_record_file") is 语音.取语音文件,
              "动作表要登记 get_record_file")
        finally:
            语音._本地音频路径 = 原


def 测_转写信箱收发():
    import threading
    import time
    import relay_mailbox as 转写信箱
    转写信箱.清()
    是(转写信箱.等(123, 超时=0.05) == "", "没结果就该空着，不猜")

    def 填():
        time.sleep(0.05)
        转写信箱.记(123, "你好")

    threading.Thread(target=填, daemon=True).start()
    是(转写信箱.等(123, 超时=3) == "你好", "该等到推送填进来的文本")
    是(转写信箱.取(123) == "你好", "取该拿到缓存文本")
    转写信箱.清(123)
    是(转写信箱.取(123) == "", "清过就该空")


if __name__ == "__main__":
    测_语音解成record()
    测_语音带ptt字段()
    测_视频解成video()
    测_真图片还是图片()
    测_片段转文本带url()
    测_本机缓存找地址()
    测_取语音文件()
    测_转写回执解出文本()
    测_转写信箱收发()
    print("PASS —— 测试语音段 全绿，共 %d 断言" % 断言数[0])
