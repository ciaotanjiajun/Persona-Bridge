#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语音发送永久离线回归：真实编码、假原语上传，不连接 QQ、不发送真实消息。"""

import base64
import hashlib
import io
import math
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make as 造
import message as 消息
import media as 媒体
import voice as 语音
import voice_send as 送
import fast_channel as 高速通道
from untree import 解一个元素


# 本测试的任何真网络调用都直接失败，所有上传仅由下面的假原语记录。
def _禁网络(事件, 参数):
    if 事件 in ("socket.connect", "socket.getaddrinfo"):
        raise AssertionError("离线测试禁止联网：" + 事件)


sys.addaudithook(_禁网络)


def _源(字节):
    return "base64://" + base64.b64encode(字节).decode("ascii")


def _假SILK(帧数=2, 大帧=False):
    帧 = b"x" * (300 if 大帧 else 10)
    return b"\x02#!SILK_V3" + (len(帧).to_bytes(2, "little") + 帧) * 帧数


def _WAV(帧数=2400, 通道=1, 采样率=24000):
    内存 = io.BytesIO()
    with wave.open(内存, "wb") as 音:
        音.setparams((通道, 2, 采样率, 0, "NONE", "NONE"))
        帧 = b"".join(struct.pack("<h", int(2000 * math.sin(i * 0.08))) * 通道
                    for i in range(帧数))
        音.writeframes(帧)
    return 内存.getvalue()


def _回包(命令号, ukey="upload-key", 外错=0, 内错=0, 缺信息=False, 缺主机=False):
    文件 = 造.拼(造.变长(1, 123), 造.字节段(2, 文本="ab" * 16),
                  造.字节段(4, 文本="ab" * 16 + ".silk"), 造.变长(8, 2))
    索引 = 造.字节段(1, 数据=文件) + 造.字节段(2, 文本="voice-uuid")
    信息 = 造.字节段(1, 数据=造.字节段(1, 数据=索引))
    上传 = 造.字节段(1, 文本=ukey)
    if not 缺主机:
        上传 += 造.字节段(3, 数据=造.变长(1, 0x04030201) + 造.变长(2, 80))
    if not 缺信息:
        上传 += 造.字节段(6, 数据=信息)
    头 = 造.字节段(1, 数据=造.变长(1, 1) + 造.变长(2, 100))
    头 += 造.变长(2, 内错) + 造.字节段(3, 文本="拒绝原话" if 内错 else "success")
    体 = 造.字节段(1, 数据=头) + 造.字节段(2, 数据=上传)
    return 造.拼(造.变长(1, 命令号), 造.变长(2, 100), 造.变长(3, 外错),
                 造.字节段(4, 数据=体), 造.字节段(5, 文本="外层拒绝" if 外错 else ""))


class 假原语:
    def __init__(self, **改):
        self.调用 = []
        self.改 = 改

    def 调(self, 名, 参=None):
        参 = 参 or {}
        self.调用.append((名, 参))
        if 名 == "取uid":
            return "" if self.改.get("缺uid") else "u_offline_test"
        if 名 != "发包":
            raise AssertionError("不该调这个原语：" + 名)
        cmd = 参["cmd"]
        if cmd == 造.命令名:
            回 = 造.变长(1, self.改.get("发送错误", 0)) + 造.变长(11, 2468)
        elif cmd.startswith("OidbSvcTrpcTcp.0x126"):
            号 = 造.解包(参["body_hex"]).取varint(1)
            回 = _回包(号, **{k: v for k, v in self.改.items()
                             if k in ("ukey", "外错", "内错", "缺信息", "缺主机")})
        else:
            raise AssertionError("不该发送这个命令：" + cmd)
        return {"业务码": 0, "正文_hex": 回.hex()}

    def 包们(self):
        return [参 for 名, 参 in self.调用 if 名 == "发包"]


class 编码测试(unittest.TestCase):
    def test_SILK帧长高字节与标准头(self):
        原始 = _假SILK(3, 大帧=True)
        self.assertEqual(送.编码音源(_源(原始)), (原始, 60))
        标准 = 原始[1:] + b"\xff\xff"
        self.assertEqual(送.编码音源(_源(标准)), (原始, 60))

    def test_坏音源明确失败(self):
        for 数据 in (b"", b"#!SILK_V3", b"\x02#!SILK_V3\x01", _假SILK()[:-1],
                     b"\x02#!SILK_V3\x00\x00"):
            with self.subTest(数据=数据), self.assertRaises(ValueError):
                送.编码音源(_源(数据))
        for 源 in ("", "base64://@@@", "ftp://invalid/audio", "file://remote/path"):
            with self.subTest(源=源), self.assertRaises(ValueError):
                送.编码音源(源)
        with patch.object(送, "音源上限", 5), self.assertRaises(ValueError):
            送.编码音源(_源(b"123456"))
        with patch.object(送, "时长上限毫秒", 20), self.assertRaises(ValueError):
            送.编码音源(_源(_假SILK(2)))

    def test_本地路径和file地址(self):
        with tempfile.TemporaryDirectory() as 临时:
            路 = Path(临时) / "中文 空格.silk"
            路.write_bytes(_假SILK())
            self.assertEqual(送.编码音源(str(路)), (_假SILK(), 40))
            self.assertEqual(送.编码音源(路.as_uri()), (_假SILK(), 40))

    def test_http音源只由假接口提供(self):
        回 = io.BytesIO(_假SILK())
        with patch.object(送.urllib.request, "urlopen", return_value=回) as 请求:
            self.assertEqual(送.编码音源("https://example.invalid/test"), (_假SILK(), 40))
            请求.assert_called_once_with("https://example.invalid/test", timeout=20)

    def test_WAV真实编码与解码(self):
        self.assertTrue(callable(getattr(语音.pilk, "encode", None)), "需要已安装的 pilk")
        # 2417 个样本末尾不足 20ms，要补齐，不能默默丢最后一包。
        编后, 毫秒 = 送.编码音源(_源(_WAV(2417)))
        self.assertEqual(毫秒, 120)
        self.assertTrue(编后.startswith(b"\x02#!SILK_V3"))
        with tempfile.TemporaryDirectory() as 临时:
            入 = Path(临时) / "voice.silk"
            出 = Path(临时) / "voice.pcm"
            入.write_bytes(编后)
            语音.pilk.decode(str(入), str(出), pcm_rate=24000)
            self.assertEqual(出.stat().st_size, 6 * 960)
        with patch.object(送.shutil, "which", return_value=None):
            self.assertFalse(媒体.can_send_record(None, {})["data"]["yes"])
        with patch.object(语音, "pilk", None), self.assertRaises(RuntimeError):
            送.编码音源(_源(_WAV()))

    def test_MP3与双声道重采样真实编码(self):
        with tempfile.TemporaryDirectory() as 临时:
            入 = Path(临时) / "input.wav"
            出 = Path(临时) / "voice.mp3"
            入.write_bytes(_WAV(4410, 通道=2, 采样率=44100))
            subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                            "-i", str(入), str(出)], check=True, capture_output=True, timeout=10)
            for 数据 in (入.read_bytes(), 出.read_bytes()):
                with self.subTest(格式=数据[:4]):
                    编后, 毫秒 = 送.编码音源(_源(数据))
                    self.assertGreater(len(编后), 10)
                    self.assertEqual(毫秒, 100)

    def test_临时文件完整清理(self):
        with tempfile.TemporaryDirectory() as 临时, patch.object(tempfile, "tempdir", 临时):
            送.编码音源(_源(_WAV()))
            self.assertEqual(os.listdir(临时), [])
            with patch.object(语音.pilk, "encode", side_effect=RuntimeError("编码失败")):
                with self.assertRaises(RuntimeError):
                    送.编码音源(_源(_WAV()))
            self.assertEqual(os.listdir(临时), [])


class 协议测试(unittest.TestCase):
    def test_群私聊请求与字段(self):
        数据 = _假SILK()
        for 群号 in (0, 123456):
            with self.subTest(群号=群号):
                体 = 造.解包(送.构造语音上传请求(数据, 1600, 群号, "u_test", 789).hex())
                头 = 体.取子(1)
                self.assertEqual(头.取子(1).取varint(2), 100)
                场景 = 头.取子(2)
                self.assertEqual(场景.取varint(101), 2)
                self.assertEqual(场景.取varint(102), 3)
                self.assertEqual(场景.取varint(200), 2 if 群号 else 1)
                if 群号:
                    self.assertEqual(场景.取子(202).取varint(1), 群号)
                else:
                    self.assertEqual(场景.取子(201).取string(2), "u_test")
                上传 = 体.取子(2)
                self.assertEqual(上传.取varint(7), 10)
                self.assertEqual(上传.取varint(4), 789)
                文件 = 上传.取子(1).取子(1)
                self.assertEqual(文件.取varint(8), 1)
                self.assertEqual(文件.取varint(1), len(数据))
                self.assertEqual(文件.取string(2), hashlib.md5(数据).hexdigest())
                self.assertEqual(文件.取string(3), hashlib.sha1(数据).hexdigest())
                self.assertEqual(文件.取子(5).取varint(1), 3)
                self.assertEqual(文件.取子(5).取varint(4), 1)
                PTT = 上传.取子(6).取子(3)
                self.assertEqual(PTT.取bytes_hex(12 if 群号 else 11), "08003800")
                self.assertIsNone(PTT.取字段(11 if 群号 else 12))
                self.assertEqual(PTT.取bytes_hex(13), "9a0107aa030408081200" if 群号
                                 else "9a010baa03080804120400000000")

    def _发(self, 群=True, **改):
        原 = 假原语(**改)
        action = "send_group_msg" if 群 else "send_private_msg"
        参数 = {"group_id" if 群 else "user_id": 123456,
                "message": [{"type": "record", "data": {"file": _源(_假SILK())}}]}
        上传记录 = []

        def 假上传(原, 数据, 命令, **参):
            上传记录.append((数据, 命令, 参))
            return not 改.get("上传失败"), "上传被拒原话"

        with patch.object(高速通道, "分片上传", side_effect=假上传):
            回 = 消息.处理(原, action, 参数)
        return 回, 原, 上传记录

    def test_群私聊全链与秒传(self):
        for 群 in (True, False):
            for 秒传 in (True, False):
                with self.subTest(群=群, 秒传=秒传):
                    回, 原, 上传 = self._发(群, ukey="" if 秒传 else "key")
                    self.assertEqual(回["status"], "ok")
                    self.assertEqual(回["data"]["message_id"], "2468")
                    包们 = 原.包们()
                    self.assertEqual(len(包们), 2)
                    self.assertEqual(包们[0]["cmd"], "OidbSvcTrpcTcp.0x126e_100" if 群
                                     else "OidbSvcTrpcTcp.0x126d_100")
                    self.assertTrue(all(包["裸"] for 包 in 包们))
                    self.assertEqual(len(上传), 0 if 秒传 else 1)
                    if 上传:
                        数据, 命令, 参 = 上传[0]
                        self.assertEqual(命令, 1008 if 群 else 1007)
                        self.assertEqual(参["分块大小"], 1024 * 1024)
                        扩展 = 造.解包(参["扩展"].hex())
                        self.assertEqual(扩展.取子(11).取bytes_hex(1), hashlib.sha1(数据).hexdigest())
                    请求 = 造.解包(包们[-1]["body_hex"])
                    元素 = 请求.取子(3).取子(1).取bytes_hex(2)
                    common = 造.解包(元素).取子(53)
                    self.assertEqual(common.取varint(1), 48)
                    self.assertEqual(common.取varint(3), 22 if 群 else 12)
                    self.assertEqual(解一个元素(元素)["类型"], "record")

    def test_上传错误绝不发送消息(self):
        for 改 in ({"外错": 23}, {"内错": 79}, {"缺信息": True},
                   {"缺主机": True}, {"上传失败": True}):
            with self.subTest(改=改):
                回, 原, _ = self._发(**改)
                self.assertEqual(回["status"], "failed")
                self.assertEqual(回["retcode"], 1500)
                self.assertEqual(len(原.包们()), 1)
        回, _, _ = self._发(内错=79)
        self.assertIn("拒绝原话", 回["message"])

    def test_发送失败保留业务码且不重发(self):
        回, 原, _ = self._发(发送错误=120)
        self.assertEqual(回["status"], "failed")
        self.assertEqual(回["data"]["result"], 120)
        self.assertEqual(len(原.包们()), 2)

    def test_坏目标混发与未知uid不触发上传(self):
        段 = {"type": "record", "data": {"file": _源(_假SILK())}}
        for 参数 in ({"message": [段]}, {"group_id": 0, "message": [段]},
                     {"group_id": 123, "message": [段, {"type": "text", "data": {"text": "x"}}]},
                     {"group_id": "no", "message": [段]}):
            原 = 假原语()
            self.assertEqual(消息.处理(原, "send_group_msg", 参数)["retcode"], 1400)
            self.assertEqual(原.包们(), [])
        原 = 假原语(缺uid=True)
        self.assertEqual(消息.处理(原, "send_private_msg", {"user_id": 123,
                         "message": [段]})["retcode"], 1404)
        self.assertEqual(原.包们(), [])

    def test_空缺畸形回包不冒充秒传(self):
        for 数据 in (b"", b"\x0a\xff", _回包(0x11C4), _回包(0x126E)[:-1]):
            with self.subTest(数据=数据[:10]), self.assertRaises(RuntimeError):
                送._解析语音回包(数据, 0x126E)

    def test_依赖缺失不假报能力(self):
        with patch.object(语音, "pilk", None):
            self.assertFalse(媒体.can_send_record(None, {})["data"]["yes"])
        self.assertTrue(媒体.can_send_record(None, {})["data"]["yes"])

    def test_文字发送不受影响(self):
        原 = 假原语()
        回 = 消息.处理(原, "send_group_msg", {"group_id": 123,
                         "message": [{"type": "text", "data": {"text": "离线文字"}}]})
        self.assertEqual(回["status"], "ok")
        self.assertEqual(len(原.包们()), 1)
        树 = 造.解包(原.包们()[0]["body_hex"])
        元素 = 树.取子(3).取子(1).取bytes_hex(2)
        self.assertEqual(造.解包(元素).取子(1).取string(1), "离线文字")


if __name__ == "__main__":
    套件 = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    结果 = unittest.TextTestRunner(verbosity=2).run(套件)
    if 结果.wasSuccessful():
        print("PASS —— 测试语音发送 全绿，共 %d 组" % 结果.testsRun)
    raise SystemExit(0 if 结果.wasSuccessful() else 1)
