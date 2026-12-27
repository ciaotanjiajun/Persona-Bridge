#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试闪传送.py —— 闪传发文件（send_group_flash）算法与构造的离线断言。

覆盖：
  · 类型码（Rust 测试期望值逐条对）
  · 自己SHA1 中间态逐字节对拍（Rust 对拍测试的 LCG(seed=42) 数据 + 期望 hex）
  · 缩略图 PNG 签名 / IHDR 宽高
  · 7 个 OIDB 构造的命令号 / 保留位 / 关键字段
  · 参数校验（1400 / 1404）与申请集合被拒透传
  · 动作表登记

跑法：python3 测试闪传送.py（全绿打 PASS，断言失败退出码 1）。
"""

import hashlib
import os
import struct
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 本层)

import make as 造  # noqa: E402
import flash_transfer_send as 闪传发送  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_类型码():
    是(闪传发送.类型码("a.zip") == (6, 4), "zip 粗=6 细=4")
    是(闪传发送.类型码("a.png") == (7, 26), "png 粗=7 细=26")
    是(闪传发送.类型码("a.mp3") == (7, 1), "mp3 细=1")
    是(闪传发送.类型码("a.mp4") == (7, 2), "mp4 细=2")
    是(闪传发送.类型码("a.docx") == (7, 3), "docx 细=3")
    是(闪传发送.类型码("a.rar") == (2, 4), "rar 粗=2 细=4")
    是(闪传发送.类型码("a.txt") == (7, 11), "txt 细=11")


def _确定数据():
    """Rust 对拍测试同款：LCG(seed=42)，2MiB+500B。"""
    s = 42
    出 = bytearray()
    for _ in range(1024 * 1024 * 2 + 500):
        s = (s * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        出.append((s >> 33) & 0xFF)
    return bytes(出)


def 测_sha1中间态():
    数据 = _确定数据()
    态们, 片数, 整 = 闪传发送.算状态(数据)
    是(片数 == 3, "2MiB+500B 该是 3 片，实际 %d" % 片数)
    是(len(态们) == 3, "状态数该等于片数")
    是(len(整) == 20, "整文件 sha1 该 20 字节")
    期望 = [
        "58decbcd2c31653a1af43e95f1a6e8b2e057c86e",
        "d64ac789868e7aa108aea1231657f77e387694c3",
        "74d92c3d2328465ed7149cd7769af1d1c9c3a35b",
    ]
    for i, 态 in enumerate(态们):
        是(态.hex() == 期望[i], "片%d 中间态对不上：%s" % (i, 态.hex()))
    是(整.hex() == hashlib.sha1(数据).hexdigest(), "最后一片该是整文件标准 SHA1")
    # 单文件不足一片时：就是标准 SHA1
    小 = b"hello"
    _, 小片数, 小整 = 闪传发送.算状态(小)
    是(小片数 == 1, "小于 1MiB 该 1 片")
    是(小整 == hashlib.sha1(小).digest(), "单片就该是标准 SHA1")
    是(len(闪传发送.算状态(b"")[0]) == 1, "空数据也要 1 片（避免 0 片死循环）")


def 测_缩略图():
    png = 闪传发送.造缩略图(526, 360)
    是(png[:8] == b"\x89PNG\r\n\x1a\n", "PNG 签名不对")
    是(png[12:16] == b"IHDR", "IHDR 位置不对")
    宽, 高 = struct.unpack(">II", png[16:24])
    是((宽, 高) == (526, 360), "IHDR 宽高不对：%dx%d" % (宽, 高))
    是(png[-8:-4] == b"IEND", "结尾该是 IEND")


def _外层(包):
    """OidbBase 层：f1=命令 f2=子命令 f4=业务体 f12=保留。"""
    return 造.解包(包["body_hex"])


def _体(包):
    return _外层(包).取子(4)


def 测_构造器():
    # 申请集合 0x93cf_1（保留=0）
    包 = 闪传发送.构造申请集合("a.txt", "a.txt", 1234, 7, "10001", "", "u_abc")
    是(包["cmd"] == "OidbSvcTrpcTcp.0x93cf_1", "申请集合命令号：%s" % 包["cmd"])
    外 = _外层(包)
    是(外.取varint(1) == 0x93CF and 外.取varint(2) == 1, "申请集合 OidbBase 命令/子命令")
    是(外.取varint(12) is None, "申请集合保留=0 不该写 f12")
    根 = 外.取子(4)
    是(根.取varint(1) == 1, "申请集合体 f1=1")
    是(根.取varint(3) == 7, "申请集合体 f3=粗类码")
    文件 = 根.取子(2)
    是(文件.取string(2) == "a.txt", "文件名在文件.f2")
    是(文件.取varint(5) == 1234, "文件大小在文件.f5")
    上传者 = 文件.取子(10)
    是(上传者.取string(1) == "10001", "上传者 f1=uin")
    是(上传者.取string(3) == "u_abc", "上传者 f3=uid")

    # 提交文件 0x93d0_1（#3/#6/#7/#10/#12 显式 0）
    包 = 闪传发送.构造提交文件("fs-1", [{
        "file_uuid": "u-1", "name": "a.txt", "orig": "a.txt",
        "size": 10, "序号": 1, "格式码": 11,
    }])
    是(包["cmd"] == "OidbSvcTrpcTcp.0x93d0_1", "提交文件命令号：%s" % 包["cmd"])
    根 = _体(包)
    是(根.取varint(1) == 1 and 根.取varint(5) == 1 and 根.取varint(6) == 1,
      "提交文件 f1/f5/f6 该都是 1")
    是(根.取string(2) == "fs-1" and 根.取string(3) == "fs-1", "提交文件 f2/f3 都是 fileset")
    条 = 根.取子(4)
    是(条.取string(2) == "u-1", "条 f2=file_uuid")
    是(条.取varint(3) == 0, "条 f3 显式 0 必须在 wire 上")
    是(条.取varint(6) == 1 and 条.取varint(7) == 11, "条 f6/f7 序号/格式码")
    是(条.取varint(11) == 10, "条 f11=size")

    # 完成集合 0x93db_1
    包 = 闪传发送.构造完成集合("fs-1")
    是(包["cmd"] == "OidbSvcTrpcTcp.0x93db_1", "完成集合命令号：%s" % 包["cmd"])
    是(_体(包).取string(1) == "fs-1", "完成集合体 f1=fileset")

    # 集合状态 0x93d1_1
    包 = 闪传发送.构造集合状态("fs-1", 6)
    是(包["cmd"] == "OidbSvcTrpcTcp.0x93d1_1", "集合状态命令号：%s" % 包["cmd"])
    是(_体(包).取varint(2) == 6, "集合状态体 f2=6")

    # 发送闪传 0x93d7_1（群）
    包 = 闪传发送.构造发送闪传("fs-1", 323652497, "")
    是(包["cmd"] == "OidbSvcTrpcTcp.0x93d7_1", "发送闪传命令号：%s" % 包["cmd"])
    根 = _体(包)
    是(根.取string(2) == "fs-1", "发送闪传体 f2=fileset")
    目标 = 根.取子(1)
    是(目标.取varint(1) == 2, "群目标 f1=2")
    是(目标.取子(3).取varint(1) == 323652497, "群目标 f3.f1=群号")
    # 发送闪传（私聊）
    包 = 闪传发送.构造发送闪传("fs-1", 0, "u_dest")
    目标 = _体(包).取子(1)
    是(目标.取varint(1) == 1, "私聊目标 f1=1")
    是(目标.取子(2).取string(1) == "u_dest", "私聊目标 f2.f1=uid")

    # 准备上传 0x12a9_100 / 登记文件 0x12a9_103（保留=1）
    p = {"fileset": "fs-1", "file_uuid": "u-1", "name": "a.txt",
         "size": 10, "sha1hex": "ab" * 20, "md5hex": "cd" * 16,
         "序号": 1, "格式码": 11, "宽": 0, "高": 0}
    包 = 闪传发送.构造准备上传(p)
    是(包["cmd"] == "OidbSvcTrpcTcp.0x12a9_100", "准备上传命令号：%s" % 包["cmd"])
    外 = _外层(包)
    是(外.取varint(12) == 1, "准备上传保留位=1")
    是(外.取子(4).取子(1).取子(1).取varint(1) == 200, "头 f1.f1=序号 200")
    包 = 闪传发送.构造登记文件(p, "file-id-x")
    是(包["cmd"] == "OidbSvcTrpcTcp.0x12a9_103", "登记文件命令号：%s" % 包["cmd"])
    外 = _外层(包)
    是(外.取varint(12) == 1, "登记文件保留位=1")
    是(外.取子(4).取子(12).取子(1).取string(2) == "file-id-x", "登记体 f12.f1.f2=fileId")


def 测_参数校验():
    是(闪传发送.发闪传文件(None, {})["retcode"] == 1400, "缺参该 1400")
    是(闪传发送.发闪传文件(None, {"group_id": 1})["retcode"] == 1400, "缺 file 该 1400")
    是(闪传发送.发闪传文件(None, {"file": "/tmp/x"})["retcode"] == 1400, "缺目标该 1400")
    with tempfile.TemporaryDirectory() as 目录:
        空 = os.path.join(目录, "空.txt")
        open(空, "wb").close()
        是(闪传发送.发闪传文件(None, {"group_id": 1, "file": 空})["retcode"] == 1400,
          "空文件该 1400")
        无 = os.path.join(目录, "没有.txt")
        是(闪传发送.发闪传文件(None, {"group_id": 1, "file": 无})["retcode"] == 1404,
          "文件不存在该 1404")


class 假原:
    """只够跑编排前几步的假原语：取自己账号/取uid/发包。"""

    def __init__(self, 回包们=None):
        self.回包们 = list(回包们 or [])
        self.调用 = []

    def 调(self, 名, 参=None):
        self.调用.append((名, 参 or {}))
        if 名 == "取自己账号":
            return "10001"
        if 名 == "取uid":
            return "u_test"
        if 名 == "发包":
            if self.回包们:
                return self.回包们.pop(0)
            return {"业务码": 0, "正文_hex": "", "文案": ""}
        raise RuntimeError(名)


def 测_申请集合被拒透传():
    with tempfile.TemporaryDirectory() as 目录:
        文件 = os.path.join(目录, "a.txt")
        with open(文件, "wb") as f:
            f.write(b"hello world")
        假 = 假原([{"业务码": 100, "正文_hex": "", "文案": "没权限"}])
        回 = 闪传发送.发闪传文件(假, {"group_id": 323652497, "file": 文件})
        是(回["retcode"] == 100, "被拒业务码该透传：%r" % 回)
        是("申请集合被拒" in 回["message"], "文案该点名申请集合：%r" % 回)
        是(any(c[0] == "取自己账号" for c in 假.调用), "该先取自己账号")

        假2 = 假原([{"业务码": 0, "正文_hex": "", "文案": ""}])
        回2 = 闪传发送.发闪传文件(假2, {"group_id": 323652497, "file": 文件})
        是(回2["retcode"] == 1500, "没 fileset 该 1500：%r" % 回2)
        是("fileset" in 回2["message"], "文案该点名 fileset")


def 测_动作表登记():
    import fast_channel as 高速通道
    是(高速通道.动作表.get("send_group_flash") is 高速通道.闪传发文件,
      "动作表要登记 send_group_flash")
    是(高速通道.闪传发文件.__doc__ and "闪传" in 高速通道.闪传发文件.__doc__,
      "函数 docstring 该说明闪传")


def 测_b64url与文件id():
    # b64url 与 urlsafe base64 去 padding 一致，且不出现 '+/'
    是(闪传发送.b64url(b"\xfb\xff") == "-_8", "b64url 该用 -_ 不用 +/：%s" % 闪传发送.b64url(b"\xfb\xff"))
    是(("=" not in 闪传发送.b64url(b"abcde")), "b64url 不该带 padding")
    fid = 闪传发送.组文件id(b"\x01" * 20, 12345, 14901)
    是(("+" not in fid and "/" not in fid), "fileId 不该含 +/")
    解 = 造.解包(__import__("base64").urlsafe_b64decode(fid + "=" * (-len(fid) % 4)).hex())
    是(解.取bytes_hex(2) == "01" * 20, "fileId f2 该是 20 字节 sha1")
    是(解.取varint(3) == 12345, "fileId f3 该是文件大小")
    是(解.取varint(4) == 14901, "fileId f4 该是 appid")
    是(解.取varint(10) == 1209600, "fileId f10 该是 2 周有效期")
    是(解.取string(6) == "prod", "fileId f6 该是 prod")
    是(解.取string(16) == "gz", "fileId f16 该是 gz")


def 测_取原始字段():
    # "success" 首字节 0x73 会被当成组类型误判，必须走原始扫描
    裸 = 造.拼(造.含零变长(1, 0), 造.变长(2, 14901), 造.字节段(5, 文本="success"))
    是(闪传发送._取原始字段(裸, 5) == b"success", "该扫出 f5 原文")
    是(闪传发送._取原始字段(裸, 9) is None, "没有的字段该回 None")
    是(闪传发送._取原始字段(裸[:6], 5) is None, "截断包不该抛异常、回 None")
    是(闪传发送._取原始字段(造.字节段(5, 文本="fail"), 5) == b"fail", "非 success 也能取出")


class 全假原:
    """一条龙假原语：按命令号返回构造好的回包，验「申请→提交→完成→主文件→两缩略→状态→发送」全链。"""

    def __init__(self):
        self.调用 = []
        self.回包 = {
            "OidbSvcTrpcTcp.0x93cf_1": {
                "业务码": 0,
                "正文_hex": 造.拼(造.字节段(1, 文本="fs-9"),
                                 造.字节段(3, 文本="https://qfile.qq.com/q/9")).hex(),
                "文案": "",
            },
            "OidbSvcTrpcTcp.0x12a9_100": {
                "业务码": 0,
                "正文_hex": 造.字节段(2, 数据=造.字节段(1, 文本="RK")).hex(),
                "文案": "",
            },
        }

    def 调(self, 名, 参=None):
        self.调用.append((名, 参 or {}))
        if 名 == "取自己账号":
            return "10001"
        if 名 == "取uid":
            return "u_me"
        if 名 == "发包":
            return self.回包.get(参.get("cmd"), {"业务码": 0, "正文_hex": "", "文案": ""})
        raise RuntimeError(名)


def 测_全链编排():
    原 = 全假原()
    上传记录 = []
    真传一片 = 闪传发送.传一片

    def 假传一片(rkey, 态们, 起点, 块, appid):
        上传记录.append((rkey, 起点, len(块), appid, len(态们)))
        return True, "success"

    闪传发送.传一片 = 假传一片
    try:
        with tempfile.TemporaryDirectory() as 目录:
            文件 = os.path.join(目录, "报告.txt")
            with open(文件, "wb") as f:
                f.write(b"x" * (1024 * 1024 + 10))   # 2 片
            回 = 闪传发送.发闪传文件(原, {"group_id": 323652497, "file": 文件})
    finally:
        闪传发送.传一片 = 真传一片

    是(回["status"] == "ok" and 回["retcode"] == 0, "全链该成功：%r" % 回)
    是(回["data"]["fileset"] == "fs-9", "该回 fileset")
    是(回["data"]["分享链接"] == "https://qfile.qq.com/q/9", "该回分享链接")
    是(回["data"]["字节"] == 1024 * 1024 + 10, "该回字节数")
    是(回["data"]["名称"] == "报告.txt", "该回名称")

    命令们 = [c[1].get("cmd") for c in 原.调用 if c[0] == "发包"]
    是(命令们.count("OidbSvcTrpcTcp.0x12a9_100") == 3, "准备上传该 3 次（主+2缩略）：%r" % 命令们)
    是(命令们.count("OidbSvcTrpcTcp.0x12a9_103") == 3, "登记文件该 3 次")
    是(命令们[0] == "OidbSvcTrpcTcp.0x93cf_1", "第一步该是申请集合")
    是(命令们[-1] == "OidbSvcTrpcTcp.0x93d7_1", "最后一步该是发送闪传")
    是(命令们.index("OidbSvcTrpcTcp.0x93d0_1") < 命令们.index("OidbSvcTrpcTcp.0x93db_1"),
      "提交文件要在完成集合之前")
    是(命令们.index("OidbSvcTrpcTcp.0x93d1_1") < 命令们.index("OidbSvcTrpcTcp.0x93d7_1"),
      "集合状态要在发送之前")
    是(len(上传记录) == 4, "该上传 4 片（主 2 + 缩略 2）：%r" % (上传记录,))
    是(上传记录[0][3] == 14901 and 上传记录[1][3] == 14901, "主文件 appid 14901")
    是(上传记录[2][3] == 14903, "png 缩略 appid 14903")
    是(上传记录[3][3] == 14902, "jpg 缩略 appid 14902")
    是([u[1] for u in 上传记录[:2]] == [0, 1024 * 1024], "主文件偏移 0 / 1MiB")
    是(all(u[0] == "RK" for u in 上传记录), "rkey 该全用准备上传回的值")

    最后 = [c[1] for c in 原.调用 if c[0] == "发包"][-1]
    根 = 造.解包(最后["body_hex"]).取子(4)
    是(根.取子(1).取子(3).取varint(1) == 323652497, "发送目标该是该群")


def _带假上传(params, rkey=""):
    """公用：跑一次发闪传文件（假原语 + 假切片），返回 (回包, 假原, 上传记录)。"""
    原 = 全假原()
    if not rkey:
        原.回包["OidbSvcTrpcTcp.0x12a9_100"] = {"业务码": 0, "正文_hex": "", "文案": ""}
    上传记录 = []
    return 原, 上传记录, params


def 测_秒传跳过切片():
    原 = 全假原()
    原.回包["OidbSvcTrpcTcp.0x12a9_100"] = {"业务码": 0, "正文_hex": "", "文案": ""}
    上传记录 = []
    真传一片 = 闪传发送.传一片
    闪传发送.传一片 = lambda *a, **k: 上传记录.append(1) or (True, "success")
    try:
        with tempfile.TemporaryDirectory() as 目录:
            文件 = os.path.join(目录, "a.txt")
            with open(文件, "wb") as f:
                f.write(b"hello")
            回 = 闪传发送.发闪传文件(原, {"group_id": 323652497, "file": 文件})
    finally:
        闪传发送.传一片 = 真传一片
    是(回["status"] == "ok", "秒传也该成功：%r" % 回)
    是(上传记录 == [], "rkey 为空即秒传，一次切片都不该传：%r" % 上传记录)


def 测_切片失败报错():
    原 = 全假原()
    真传一片 = 闪传发送.传一片
    闪传发送.传一片 = lambda *a, **k: (False, "file range data sha1 not match")
    try:
        with tempfile.TemporaryDirectory() as 目录:
            文件 = os.path.join(目录, "a.txt")
            with open(文件, "wb") as f:
                f.write(b"hello")
            回 = 闪传发送.发闪传文件(原, {"group_id": 323652497, "file": 文件})
    finally:
        闪传发送.传一片 = 真传一片
    是(回["retcode"] == 1500, "切片失败该 1500：%r" % 回)
    是("sha1 not match" in 回["message"], "文案该带上服务端原话：%r" % 回)
    是("切片 1/" in 回["message"], "文案该点明第几片：%r" % 回)


def 测_私聊目标():
    原 = 全假原()
    真传一片 = 闪传发送.传一片
    闪传发送.传一片 = lambda *a, **k: (True, "success")
    try:
        with tempfile.TemporaryDirectory() as 目录:
            文件 = os.path.join(目录, "a.txt")
            with open(文件, "wb") as f:
                f.write(b"hello")
            回 = 闪传发送.发闪传文件(原, {"uid": "u_dest", "file": 文件})
    finally:
        闪传发送.传一片 = 真传一片
    是(回["status"] == "ok", "私聊也该走通：%r" % 回)
    最后 = [c[1] for c in 原.调用 if c[0] == "发包"][-1]
    目标 = 造.解包(最后["body_hex"]).取子(4).取子(1)
    是(目标.取varint(1) == 1, "私聊目标 f1=1")
    是(目标.取子(2).取string(1) == "u_dest", "私聊目标 f2.f1=uid")


def 测_file前缀与改名():
    原 = 全假原()
    真传一片 = 闪传发送.传一片
    闪传发送.传一片 = lambda *a, **k: (True, "success")
    try:
        with tempfile.TemporaryDirectory() as 目录:
            文件 = os.path.join(目录, "原名.bin")
            with open(文件, "wb") as f:
                f.write(b"hello")
            回 = 闪传发送.发闪传文件(原, {"group_id": 323652497,
                                    "file": "file://" + 文件, "name": "改过名.zip"})
    finally:
        闪传发送.传一片 = 真传一片
    是(回["status"] == "ok", "file:// 前缀该被剥掉：%r" % 回)
    是(回["data"]["名称"] == "改过名.zip", "name 参数该覆盖文件名")
    申请 = 造.解包([c[1] for c in 原.调用 if c[0] == "发包"][0]["body_hex"]).取子(4)
    是(申请.取varint(3) == 6, "zip 该走粗类码 6")


if __name__ == "__main__":
    测_类型码()
    测_sha1中间态()
    测_缩略图()
    测_构造器()
    测_参数校验()
    测_申请集合被拒透传()
    测_动作表登记()
    测_b64url与文件id()
    测_取原始字段()
    测_全链编排()
    测_秒传跳过切片()
    测_切片失败报错()
    测_私聊目标()
    测_file前缀与改名()
    print("PASS —— 测试闪传送 全绿，共 %d 断言" % 断言数[0])
