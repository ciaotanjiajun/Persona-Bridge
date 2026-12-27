#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试私聊文件解码.py —— 收到私聊文件消息 → 文件段 解码的纯离线断言（永久测试，不依赖 QQ）。

对照 NotRainMeow 权威源码验证字段号（零猜测）：
  · NotOnlineFile / FileExtra / RichText / MessageBody ← proto-defs/src/message.ts
  · 解码顺序 / 回执过滤           ← msg-push/rich-body-decoder.ts decodeRichBody
                                   + blank-filter.ts classifyMessageSurvival
  · 文件段键名（文件名/大小/md5/fileUuid/hash）← 解树.片段转文本 [CQ:file,...]

覆盖丢包案（狗叫。m4a 消失）的两个根因：
  1. 文件槽没解（RichText.notOnlineFile #3 主槽 / body.msgContent #2 FileExtra 备用槽）
  2. msgType 167 不在 是聊天消息 集 —— 靠「有文件段即放行」过 包成事件，不硬塞 167（不漏控制推送）

跑法：python3 测试私聊文件解码.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import make as 造  # noqa: E402
import untree as 解树  # noqa: E402
from untree import 成树, 解私聊文件, 解消息包, 包成事件  # noqa: E402

变长 = 造.变长
含零变长 = 造.含零变长
字节段 = 造.字节段
拼 = 造.拼

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _mk_notonlinefile(uuid="fd1849b0-05ff-11ee-95ac-5254005bfddf",
                      name="狗叫。m4a", size=12345, md5=b"\x01" * 16,
                      hash="abc123hash", fileType=0, subcmd=1, downloadFlag=0):
    """NotOnlineFile（字段号照 NRM proto-defs/message.ts）。"""
    段 = [含零变长(1, fileType), 字节段(3, 文本=uuid), 字节段(4, 数据=md5),
          字节段(5, 文本=name), 含零变长(6, size), 变长(9, subcmd),
          变长(12, downloadFlag), 字节段(57, 文本=hash)]
    return 拼(*段)


def _mk_body(rich_notonlinefile=None, msgcontent=None, elems=None):
    """MessageBody{ richText:#1, msgContent:#2 }。"""
    rich_段 = []
    if elems:
        for e in elems:
            rich_段.append(字节段(2, 数据=e))
    if rich_notonlinefile is not None:
        rich_段.append(字节段(3, 数据=rich_notonlinefile))
    rich = 拼(*rich_段) if rich_段 else b""
    段 = []
    if rich:
        段.append(字节段(1, 数据=rich))
    if msgcontent:
        段.append(字节段(2, 数据=msgcontent))
    return 拼(*段)


def _mk_push(msgtype=167, subtype=1, body=b"", c2ccmd=0):
    """PushMsgBody{ responseHead:#1, contentHead:#2, body:#3 }。"""
    头 = 拼(变长(1, 2135498758), 字节段(2, 文本="u_JSwOwMdDr5FlveaA6-d3wA"),
            变长(3, 1001), 变长(5, 1508472365))
    内容头 = 拼(变长(1, msgtype), 变长(2, subtype), 变长(3, c2ccmd),
              变长(4, 537260030), 变长(5, 100), 变长(6, 1797265935))
    return 拼(字节段(1, 数据=头), 字节段(2, 数据=内容头), 字节段(3, 数据=body))


def 测_解私聊文件字段():
    md5 = b"\x11" * 16
    体 = 成树(_mk_notonlinefile(uuid="U-1", name="a.m4a", size=777,
                              md5=md5, hash="H-1"))
    d = 解私聊文件(体)
    是(d is not None, "文件段没解出来")
    是(d["类型"] == "文件", "类型不是 文件")
    是(d["文件名"] == "a.m4a", "文件名错: %s" % d.get("文件名"))
    是(d["大小"] == 777, "大小错: %s" % d.get("大小"))
    是(d["md5"] == "11" * 16, "md5 错: %s" % d.get("md5"))
    是(d["fileUuid"] == "U-1", "fileUuid 错: %s" % d.get("fileUuid"))
    是(d["hash"] == "H-1", "hash 错: %s" % d.get("hash"))


def 测_回执过滤():
    # downloadFlag=2 → 下载回执，不是新文件
    体 = 成树(_mk_notonlinefile(downloadFlag=2))
    是(解私聊文件(体) is None, "downloadFlag=2 回执没被滤掉")
    # fileType=1 且 subcmd=2 → 回执
    体 = 成树(_mk_notonlinefile(fileType=1, subcmd=2))
    是(解私聊文件(体) is None, "fileType=1&subcmd=2 回执没被滤掉")
    # 正常新文件（fileType=0 subcmd=1）要留
    体 = 成树(_mk_notonlinefile(fileType=0, subcmd=1))
    是(解私聊文件(体) is not None, "正常新文件被误杀")
    # 空体 / None
    是(解私聊文件(None) is None, "None 输入没返回 None")


def 测_主槽_notonlinefile():
    nof = _mk_notonlinefile(uuid="U-MAIN", name="狗叫。m4a", size=12345)
    body = _mk_body(rich_notonlinefile=nof)
    push = _mk_push(msgtype=167, body=body)
    d = 解消息包(成树(push))
    是(d is not None, "主槽消息被丢弃")
    段 = d.get("片段") or []
    文件 = next((p for p in 段 if p.get("类型") == "文件"), None)
    是(文件 is not None, "主槽没解出文件段")
    是(文件.get("文件名") == "狗叫。m4a", "主槽文件名错: %s" % 文件.get("文件名"))
    是(文件.get("fileUuid") == "U-MAIN", "主槽 fileUuid 错")


def 测_备用槽_msgcontent():
    nof = _mk_notonlinefile(uuid="U-MC", name="备用.m4a", size=55)
    file_extra = 字节段(1, 数据=nof)          # FileExtra{ file:#1 }
    body = _mk_body(rich_notonlinefile=None, msgcontent=file_extra)
    push = _mk_push(msgtype=167, body=body)
    d = 解消息包(成树(push))
    是(d is not None, "备用槽消息被丢弃")
    段 = d.get("片段") or []
    文件 = next((p for p in 段 if p.get("类型") == "文件"), None)
    是(文件 is not None, "备用槽没解出文件段")
    是(文件.get("文件名") == "备用.m4a", "备用槽文件名错: %s" % 文件.get("文件名"))
    是(文件.get("fileUuid") == "U-MC", "备用槽 fileUuid 错")


def 测_包成事件私聊文件放行():
    nof = _mk_notonlinefile(uuid="U-EV", name="狗叫。m4a", size=999)
    body = _mk_body(rich_notonlinefile=nof)
    push = _mk_push(msgtype=167, body=body)   # msgType 167 不在 是聊天消息 集
    d = 解消息包(成树(push))
    是(d is not None, "事件消息解包失败")
    ev = 包成事件(d, 1508472365)
    是(ev is not None, "私聊文件消息没放行成事件")
    是(ev.get("message_type") == "private", "message_type 不是 private: %s" % ev.get("message_type"))
    是("CQ:file" in (ev.get("raw_message") or ""), "事件没渲染出 CQ:file: %s" % ev.get("raw_message"))
    是("狗叫。m4a" in (ev.get("raw_message") or ""), "CQ:file 里没文件名")


def 测_控制推送仍挡():
    # msgType 167 + 控制 c2cCmd(73) + 无文件段 → 应仍被挡（不漏成聊天）
    body = _mk_body(rich_notonlinefile=None, msgcontent=None)   # 空
    push = _mk_push(msgtype=167, body=body, c2ccmd=73)
    d = 解消息包(成树(push))
    # 空 body：片段空、167 不是聊天消息、非系统通知 → 解包即 None；即便解出空 d 也应不成事件
    if d is not None:
        ev = 包成事件(d, 1508472365)
        是(ev is None, "控制推送漏成了聊天事件")


def 测_渲染_cqfile():
    nof = _mk_notonlinefile(uuid="U-R", name="x.bin", size=10, md5=b"\xaa" * 16, hash="RH")
    d = 解私聊文件(成树(nof))
    t = 解树.片段转文本(d)
    是(t.startswith("[CQ:file,"), "CQ 前缀错: %s" % t)
    是("file=x.bin" in t and "size=10" in t, "CQ 文件名/大小错: %s" % t)
    是("md5=" + "aa" * 16 in t, "CQ md5 错: %s" % t)
    是("file_id=U-R" in t and "file_hash=RH" in t, "CQ id/hash 错: %s" % t)


if __name__ == "__main__":
    测_解私聊文件字段()
    测_回执过滤()
    测_主槽_notonlinefile()
    测_备用槽_msgcontent()
    测_包成事件私聊文件放行()
    测_控制推送仍挡()
    测_渲染_cqfile()
    print("PASS —— 测试私聊文件解码 全绿，共 %d 断言" % 断言数[0])
