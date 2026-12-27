#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试图片上传.py —— NTV2 图片上传回包解析 + highway 扩展构造的纯离线断言。

真机 2026-12-16 对包（0x11c4_100 回包）：
  OidbBase #4 正文 → #2 upload{1: uKey, 2: uKeyTtl, 3: ipv4s{1 outIp,2 outPort},
  6: msgInfo{1: msgInfoBody, 2: extBizInfo}, 11: domain}
  · 秒传命中 = uKey 为空（uKey 非空必须 highway 传字节，传错命令号回 errorCode=68）
  · NTV2RichMediaHighwayExt：1 fileUuid · 2 uKey · 5 network{1: ipv4s{1: domain{1:isEnable,2:ip},2:port}}
    · 6 msgInfoBody · 10 blockSize=1MiB · 11 hash{1: sha1}
跑法：python3 测试图片上传.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import make as 造  # noqa: E402
import fast_channel as 高速通道  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _造回包(uKey="CAIS-uKey", fileUuid="file-uuid-1"):
    """合成一份和真机同形的 0x11c4_100 回包（OidbBase #4 正文）。"""
    idx = 造.拼(造.字节段(2, 文本=fileUuid), 造.变长(3, 1))
    miBody = 造.拼(造.字节段(1, 数据=idx), 造.字节段(2, 数据=b"\x0a\x01/"), 造.变长(5, 1))
    mi = 造.拼(造.字节段(1, 数据=miBody), 造.字节段(2, 数据=b"\x12\x02ok"))
    up = 造.变长(2, 255600)
    if uKey:
        up += 造.字节段(1, 文本=uKey)
    up += 造.字节段(3, 数据=造.拼(造.变长(1, 0x04030201), 造.变长(2, 80)))
    up += 造.字节段(6, 数据=mi)
    up += 造.字节段(11, 文本="multimedia.nt.qq.com.cn")
    正文 = 造.字节段(1, 数据=造.拼(造.字节段(3, 文本="success"))) + 造.字节段(2, 数据=up)
    外 = 造.拼(造.变长(1, 4548), 造.变长(2, 100), 造.字节段(4, 数据=正文))
    return 外.hex(), mi.hex()


def 测_解析上传回包():
    外, mi_hex = _造回包()
    r = 高速通道.解析上传回包(外)
    是(r["秒传命中"] is False, "uKey 非空应不算秒传")
    是(r["uKey"] == "CAIS-uKey", "uKey 读错: %r" % r["uKey"])
    是(r["uKeyTtl"] == 255600, "uKeyTtl 错")
    是(r["上传主机"] == [{"ip": "1.2.3.4", "port": 80}], "ipv4s 读错: %r" % r["上传主机"])
    是(r["图元素"] == mi_hex, "图元素应是 #2.6 msgInfo 原样字节")
    是(r["fileUuid"] == "file-uuid-1", "fileUuid 错: %r" % r["fileUuid"])
    是(len(r["msgInfoBody"]) == 1, "msgInfoBody 条数错")
    是(r["domain"] == "multimedia.nt.qq.com.cn", "domain 错")
    外2, _ = _造回包(uKey="")
    r2 = 高速通道.解析上传回包(外2)
    是(r2["秒传命中"] is True and r2["uKey"] == "", "uKey 空才叫秒传命中")


def 测_构造图片上传扩展():
    sha1 = bytes(range(20))
    扩 = 高速通道.构造图片上传扩展("uKey-1", [{"ip": "1.2.3.4", "port": 80}],
                                   ["0a0161"], sha1, "uuid-1")
    m = 造.解包(扩.hex())
    是(m.取string(1) == "uuid-1", "ext#1 fileUuid 错")
    是(m.取string(2) == "uKey-1", "ext#2 uKey 错")
    网 = m.取子(5)
    是(网 is not None, "缺 #5 network")
    条 = 网.重复(1)
    是(len(条) == 1, "network.ipv4s 条数错")
    是(条[0].取子(1).取string(2) == "1.2.3.4" and 条[0].取varint(2) == 80,
       "network.ipv4s 域/端口错")
    是(条[0].取子(1).取varint(1) == 1, "domain.isEnable 应为 1")
    是(m.取varint(10) == 1024 * 1024, "blockSize 应为 1MiB")
    哈 = m.取子(11)
    是(哈 is not None and 哈.取bytes_hex(1) == sha1.hex(), "hash.fileSha1 错")


if __name__ == "__main__":
    for 名 in (测_解析上传回包, 测_构造图片上传扩展):
        try:
            名()
            print("✓ %s" % 名.__name__)
        except AssertionError as e:
            print("✗ %s: %s" % (名.__name__, e))
            sys.exit(1)
    print("PASS（%d 条断言）" % 断言数[0])
