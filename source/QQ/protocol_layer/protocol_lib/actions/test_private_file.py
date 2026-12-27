#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试私聊文件.py —— upload_private_file 全链路编码的纯离线断言（永久测试，不依赖 QQ）。

逐字段对照 NotRainMeow 源码验证字节形状：
  · 0xE37_1700 申请体   ← proto-defs/src/oidb-actions/media.ts OidbPrivateFileUploadReq
  · 0xE37_800 收尾体    ← oidb-services/group-file/finalize-offline-file.ts
  · highway 私聊文件扩展 ← core/src/bridge/apis/group-file.ts buildPrivateFileUploadExt
  · PbSendMsg 文件消息   ← core/src/bridge/apis/message.ts sendC2cFile + proto-defs/message.ts
跑法：python3 测试私聊文件.py（全绿打 PASS，有断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import make as 造  # noqa: E402
from untree import 树  # noqa: E402


def _树(体):
    """body 字节 → 解树（复用 造.解树 的一层解码）。"""
    return 造.解树(体 if isinstance(体, (bytes, bytearray)) else bytes.fromhex(体 or ""))


def _子树(m, 号):
    x = m.取子(号)
    assert x is not None, "缺 #%s 子块" % 号
    return x


断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_上传申请():
    md5 = bytes(range(16))
    sha1 = bytes(range(20))
    头md5 = bytes(range(20, 36))
    包 = 造.构造私聊文件上传申请("u_self", "u_peer", "a.bin", 4096, sha1, md5, 头md5)
    是(包["cmd"] == "OidbSvcTrpcTcp.0xe37_1700", "命令名错: %s" % 包["cmd"])
    外 = _树(包["body_hex"])
    是(外.取varint(1) == 3639 and 外.取varint(2) == 1700, "OidbBase 1/2 不是 3639/1700")
    体 = _子树(外, 4)
    是(体.取varint(1) == 1700, "体#1 不是 1700")
    是(体.取varint(101) == 3 and 体.取varint(102) == 1 and 体.取varint(200) == 1,
       "101/102/200 不是 3/1/1")
    上 = _子树(体, 19)
    是(上.取string(10) == "u_self", "senderUid 错")
    是(上.取string(20) == "u_peer", "receiverUid 错")
    是(上.取varint(30) == 4096, "fileSize 错")
    是(上.取string(40) == "a.bin", "fileName 错")
    是(上.取bytes_hex(50) == 头md5.hex(), "md510MCheckSum 错（应为前 10002432 字节 md5）")
    是(上.取bytes_hex(60) == sha1.hex(), "sha1CheckSum 错")
    是(上.取string(70) == "/", "localPath 错")
    是(上.取bytes_hex(110) == md5.hex(), "md5CheckSum 错")
    是(上.取字段(120) is None, "sha3CheckSum 空不该上线")


def 测_收尾():
    包 = 造.构造私聊文件收尾("u_self", "u_peer", "uuid-1", "hash-1")
    是(包["cmd"] == "OidbSvcTrpcTcp.0xe37_800", "命令名错: %s" % 包["cmd"])
    外 = _树(包["body_hex"])
    是(外.取varint(1) == 3639 and 外.取varint(2) == 800, "OidbBase 1/2 不是 3639/800")
    体 = _子树(外, 4)
    是(体.取varint(1) == 800, "体#1 不是 800")
    是(体.取varint(101) == 3 and 体.取varint(102) == 1 and 体.取varint(200) == 1,
       "101/102/200 不是 3/1/1")
    内 = _子树(体, 10)
    是(内.取string(10) == "u_self" and 内.取string(20) == "u_peer", "uid 错")
    是(内.取string(30) == "uuid-1" and 内.取string(40) == "hash-1", "fileUuid/fileHash 错")


def 测_私聊扩展():
    md5 = bytes(range(16))
    sha1 = bytes(range(20))
    扩 = 造.组私聊文件扩展("a.bin", 4096, md5, sha1, "uuid-1", b"KEY", 10001, "10.0.0.1", 80)
    m = _树(扩.hex())
    是(m.取varint(1) == 100 and m.取varint(2) == 1, "外壳 1/2 不是 100/1")
    是(m.取varint(200) == 1, "外壳 200 不是 1")
    项 = _子树(m, 100)
    业务 = _子树(项, 100)
    是(业务.取varint(100) == 10001, "busiBuff.senderUin 错")
    是(业务.取字段(1) is None, "busiBuff 不得带 busId（带了大文件收尾失败，NRM #157）")
    件 = _子树(项, 200)
    是(件.取varint(100) == 4096, "fileEntry.fileSize 错")
    是(件.取bytes_hex(200) == md5.hex() and 件.取bytes_hex(400) == md5.hex(), "md5/md5S2 错")
    是(件.取bytes_hex(300) == sha1.hex(), "checkKey 应为 sha1")
    是(件.取string(600) == "uuid-1", "fileId 错")
    是(件.取bytes_hex(700) == b"KEY".hex(), "uploadKey 错")
    客 = _子树(项, 300)
    是(客.取varint(100) == 3 and 客.取string(200) == "100" and 客.取varint(300) == 3
       and 客.取string(400) == "1.1.1" and 客.取varint(600) == 4, "clientInfo 错")
    是(_子树(项, 400).取string(100) == "a.bin", "fileNameInfo 错")
    主 = _子树(项, 500)
    一台 = _子树(主, 200)
    址 = _子树(一台, 1)
    是(址.取varint(1) == 1 and 址.取string(2) == "10.0.0.1", "host.url 错")
    是(一台.取varint(2) == 80, "host.port 错")


def 测_文件消息():
    md5 = bytes(range(16))
    元数据 = {"field3": 7, "field100": b"AA", "field101": b"BB",
              "field110": 9, "timestamp1": 1700000000}
    now = 1700000100
    包 = 造.构造私聊文件消息("u_peer", "uuid-1", "a.bin", 4096, md5, "hash-1", 元数据,
                       "u_self", 123, 456, now)
    是(包["cmd"] == "MessageSvc.PbSendMsg", "命令名错: %s" % 包["cmd"])
    m = _树(包["body_hex"])
    路 = _子树(m, 1)
    是(路.取字段(1) is None and 路.取字段(2) is None, "文件消息不得走常规 c2c/grp 路由")
    换 = _子树(路, 15)
    是(换.取varint(2) == 4, "trans0x211.ccCmd 不是 4")
    是(换.取string(8) == "u_peer", "trans0x211.uid 错")
    头 = _子树(m, 2)
    是(头.取varint(1) == 1, "contentHead.type 不是 1")
    是(头.取字段(3) is None, "c2cCmd 不得写（文件消息必须是 0，11 是遗留值）")
    体 = _子树(m, 3)
    是(体.取子(1) is None, "文件消息不得放 elems/richText")
    附 = _子树(体, 2)                      # messageBody.msgContent = FileExtra
    文件 = _子树(附, 1)                    # FileExtra.file = NotOnlineFile
    是(文件.取字段(1) is not None and 文件.取varint(1) == 0, "fileType=0 必须上线")
    是(文件.取string(3) == "uuid-1", "fileUuid 错")
    是(文件.取bytes_hex(4) == md5.hex(), "fileMd5 错")
    是(文件.取string(5) == "a.bin", "fileName 错")
    是(文件.取varint(6) == 4096, "fileSize 错")
    是(文件.取varint(9) == 1, "subcmd 不是 1")
    是(文件.取字段(50) is not None and 文件.取varint(50) == 0, "dangerEvel=0 必须上线")
    是(文件.取varint(55) == now + 7 * 24 * 3600, "expireTime 不是 now+7 天")
    是(文件.取string(57) == "hash-1", "fileHash 错")
    六 = _子树(附, 6)
    里 = _子树(六, 2)                      # PrivateFileExtra.field2
    是(里.取varint(1) == 9, "field2#1 应为 metadata.field110")
    是(里.取string(4) == "uuid-1" and 里.取string(5) == "a.bin", "field2#4/#5 错")
    是(里.取varint(6) == 7, "field2#6 应为 metadata.field3")
    是(里.取bytes_hex(7) == b"BB".hex(), "field2#7 应为 metadata.field101")
    是(里.取bytes_hex(8) == b"AA".hex(), "field2#8 应为 metadata.field100")
    是(里.取varint(9) == 1700000000, "field2#9 应为 metadata.timestamp1")
    是(里.取string(14) == "hash-1", "field2#14 错")
    是(里.取string(15) == "u_self" and 里.取string(16) == "u_peer", "field2#15/#16 错")
    是(m.取varint(4) == 456 and m.取varint(5) == 123, "客户端序号/随机 错")
    是(_子树(m, 12).取varint(1) == now, "ctrl.msgFlag 错")


def 测_无元数据消息():
    """收尾 metadata 为 None 时不该带 field6（FileExtra 只有 file）。"""
    包 = 造.构造私聊文件消息("u_peer", "uuid-1", "a.bin", 1, b"\x00", "", None, "u_self",
                       1, 2, 100)
    m = _树(包["body_hex"])
    附 = _子树(_子树(m, 3), 2)
    是(附.取字段(6) is None, "没 metadata 不得带 field6")


def 测_私聊直链():
    """0xe37_1200 直链：field99999 要 4 字节魔数（全 0 服务端 [oidb] time out 154）；
    回包要剥信封 #4→#14→#30 取 server/port/url（照 NRM get-private-file-url.ts）。"""
    import fast_channel as 高速通道

    class _假原:
        def __init__(self):
            self.参 = None

        def 调(self, 名, 参=None):
            参 = 参 or {}
            if 名 == "取自己账号":
                return 1508472365
            if 名 == "取uid":
                return "u_self"
            if 名 == "发包":
                self.参 = 参
                结果 = 造.拼(造.字节段(20, 文本="10.1.2.3"), 造.变长(40, 80),
                            造.字节段(50, 文本="/x?y=1"))
                里 = 造.拼(造.字节段(20, 文本="ok"), 造.字节段(30, 数据=结果))
                正文 = 造.拼(造.字节段(14, 数据=里))
                return {"业务码": 0, "正文_hex": 正文.hex(), "文案": ""}
            raise AssertionError("没料到原语调 %s" % 名)

    假 = _假原()
    r = 高速通道.私聊文件直链(假, {"file_id": "uuid-1", "file_hash": "hash-1"})
    是(r.get("status") == "ok", "直链失败: %s" % r.get("message"))
    是(r["data"]["url"] == "http://10.1.2.3:80/x?y=1&isthumb=0",
       "直链拼错: %s" % r["data"]["url"])
    是(假.参.get("裸") is False, "要剥 OidbBase 信封，裸=False")
    外 = _树(假.参["body_hex"])
    体 = _子树(外, 4)
    是(体.取bytes_hex(99999) == "c0852c01", "field99999 不是魔数 c0852c01")
    内 = _子树(体, 14)
    是(内.取string(10) == "u_self" and 内.取string(20) == "uuid-1" and 内.取varint(30) == 2,
       "直链 body 10/20/30 错")
    是(内.取string(60) == "hash-1" and (内.取varint(601) or 0) == 0, "直链 body 60/601 错")


if __name__ == "__main__":
    for 名 in (测_上传申请, 测_收尾, 测_私聊扩展, 测_文件消息, 测_无元数据消息, 测_私聊直链):
        try:
            名.__call__()
            print("✓ %s" % 名.__name__)
        except AssertionError as e:
            print("✗ %s: %s" % (名.__name__, e))
            sys.exit(1)
    print("PASS（%d 条断言）" % 断言数[0])
