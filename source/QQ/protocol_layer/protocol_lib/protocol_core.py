#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""协议核心.py —— OIDB 发包框架 + 线消息转字典 + uid 映射（Python 协议核心，常变层）。

对照 Rust 源码层/src/oidb.rs + codec.rs 的核心职责。动作层经这层发包：
    动作(造包) → 协议核心.发包/发包解析 → 钩子(连载荷层) → QQ

发包→等应答→剥 OidbBase 外壳→给 (业务码, 正文, 文案)。业务码=0 成功，非 0 腾讯拒。
裸=True 时不剥 OidbBase 外壳（SsoGetGroupMsg 这类非 OIDB 协议）。
"""

from untree import 树
import make as 造


def 解OidbBase(体):
    """OidbBase 解码：{ 1:command, 2:subCommand, 3:业务码, 4:正文, 5:文案 }。

    返回 (业务码, 正文bytes, 文案)。对应 Rust wire_format::OidbBase::解码。
    """
    根 = 造.解包((体 if isinstance(体, str) else bytes(体).hex()) or "")
    业务码 = 根.取varint(3) or 0
    正文 = 根.取字段(4)
    # 取字段 返回 {字段号,类型,值}，bytes 的 值 是 hex 串；要转回 bytes
    正文b = b""
    if 正文 and 正文.get("类型") == "bytes":
        正文b = bytes.fromhex(正文.get("值") or "")
    文案 = 根.取string(5) or ""
    return int(业务码), 正文b, 文案


def 线消息转字典(根):
    """线消息/树 → {字段号: 值}（嵌套字节按 UTF-8 试转）。对应 Rust oidb::线消息转字典。"""
    if isinstance(根, str):
        根 = 造.解包(根)
    出 = {}
    for f in 根.全部字段():
        键 = str(f.get("字段号"))
        类 = f.get("类型")
        值 = f.get("值")
        if 类 == "bytes":
            try:
                出[键] = bytes.fromhex(值 or "").decode("utf-8")
            except Exception:                                    # noqa: BLE001
                出[键] = 值       # 转不了就留 hex 串
        else:
            出[键] = 值
    return 出


class 协议核心:
    """挂在 钩子 上的发包框架（替代 Rust 的 oidb 发包 + 编解码器）。"""

    def __init__(self, 钩):
        self.钩 = 钩
        self._uin_uid = {}       # uin -> uid
        self._uid_uin = {}       # uid -> uin
        # GroupInviteTracker（照 NRM group-invite-tracker.ts）：配对"卡片 msgseq"和"通知"
        self._邀请卡片 = {}      # (群号, seq) -> True
        self._邀请通知 = {}      # (群号, uid) -> {卡片seq, ambiguous}

    # ------------------------------------------------ 发包
    def 发包(self, cmd, body, 超时=8.0, 裸=False):
        """发一个包、等应答、剥 OidbBase。返回 (业务码, 正文bytes, 文案)。"""
        if self.钩 is None:
            raise RuntimeError("钩子未连接")
        # 发包（不要回包 —— 应答走 recv.sock 的 response.* 缓存）
        r = self.钩.发包(cmd, body, 想要回包=False)
        if r.get("error", 0) != 0:
            raise RuntimeError("发包失败 error=%s" % r.get("error"))
        体, _error = self.钩._等应答(cmd, 超时)   # _error 是 MSF ack，不是业务错
        if 裸:
            return 0, 体, ""
        业务码, 正文, 文案 = 解OidbBase(体)
        return 业务码, 正文, 文案

    def 发包解析(self, cmd, body, 超时=8.0, 裸=False):
        """发包并解析为 OneBot 结果 {status/retcode/data/message}。"""
        try:
            业务码, 正文, 文案 = self.发包(cmd, body, 超时, 裸)
        except Exception as e:                                    # noqa: BLE001
            return {"status": "failed", "retcode": 1500, "message": str(e), "data": None}
        if 业务码 != 0:
            return {"status": "failed", "retcode": 业务码,
                    "message": "%s 被拒：%s" % (cmd, 文案), "data": None}
        try:
            data = 线消息转字典(造.解包(正文.hex()))
        except Exception:                                         # noqa: BLE001
            data = None
        return {"status": "ok", "retcode": 0, "data": data}

    # ------------------------------------------------ uid 映射（编解码器职责）
    def 记uid(self, uin, uid):
        if not uin or not uid:
            return
        self._uin_uid[int(uin)] = uid
        self._uid_uin[uid] = int(uin)

    def 取uid(self, uin):
        return self._uin_uid.get(int(uin))

    def 取uin(self, uid):
        return self._uid_uin.get(uid)

    # ------------------------------------------------ GroupInviteTracker（照 NRM）
    def 记邀请卡片(self, 群号, seq):
        """记录邀请卡片 msgseq（真实审批序号）。返回 True = 新卡片。"""
        key = (int(群号), int(seq))
        if key in self._邀请卡片:
            return False
        self._邀请卡片[key] = True
        return True

    def 取邀请卡片序号(self, 群号):
        """取该群最近一条卡片的 msgseq（处理群邀请时带回去）。"""
        准 = [seq for (g, seq) in self._邀请卡片 if g == int(群号)]
        return max(准) if 准 else None

    def 记邀请通知(self, 群号, uid):
        """记录邀请通知（实时推送）。返回 True = 新通知（配对窗口内有卡片则为 False）。"""
        key = (int(群号), uid)
        self._邀请通知[key] = {"卡片seq": self.取邀请卡片序号(群号), "ambiguous": False}
        return True
