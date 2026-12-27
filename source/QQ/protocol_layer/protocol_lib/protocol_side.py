#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""协议端.py —— QQ 协议端主体 + 保活（Python 常变层，A1 彻底派）。

对照 Rust protocol.rs + keepalive.rs。职责：
  · 投递事件（本地化 at / 记消息 / 入队）→ POST 到机器人投递地址
  · 上行（收包 → 包转事件 → 投递）
  · 处理动作 → 直连 Python 动作库（A1：不兜底 Rust，全部 Python）
  · 保活：心跳(30s) / 看护载荷(8s) / 登录态轮询(0.5s)

A1：这层全 Python，动作处理直连 动作库/注册.处理动作，不再有 Rust 兜底。
"""

import json
import os
import sys
import threading
import time
import urllib.request

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(本层, "actions"))     # 动作库
sys.path.insert(0, os.path.dirname(本层))            # 协议库

# OneBot 公共层：从当前文件向上找 OneBot/层路径.py（不依赖固定层数）
_p = 本层
while _p != os.path.dirname(_p) and not os.path.isfile(os.path.join(_p, "OneBot", "layer_path.py")):
    _p = os.path.dirname(_p)
_ONEBOT = os.path.join(_p, "OneBot")
if _ONEBOT not in sys.path:
    # 追加而非插到最前：protocol_lib 自己的 primitive_client（进程内直调 primitive_service）
    # 必须优先于 OneBot 下那份旧的 Rust 3020 客户端，否则 QQ 动作层全报 Connection refused。
    sys.path.append(_ONEBOT)
import direct as _直连模块  # noqa: E402

from untree import 包转事件                                # noqa: E402
import register as 动作库                                  # noqa: E402  Python 动作总入口
from persistence import 持久化                          # noqa: E402
import relay_mailbox as 转写信箱  # noqa: E402  语音转写结果信箱

import re as _re                                        # noqa: E402  CQ 码 → OneBot 数组段

_CQ模式 = _re.compile(r"\[CQ:([A-Za-z0-9_\-]+)((?:,[^\]]*)?)\]")


def _CQ反转义(文):
    return (文.replace("&#91;", "[").replace("&#93;", "]")
              .replace("&#44;", ",").replace("&amp;", "&"))


def CQ转段(文本):
    """OneBot v11 字符串消息（CQ 码）→ 数组段（AstrBot/aiocqhttp 只认数组）。"""
    段们 = []
    位 = 0
    for m in _CQ模式.finditer(文本):
        if m.start() > 位:
            段们.append({"type": "text", "data": {"text": _CQ反转义(文本[位:m.start()])}})
        类型 = m.group(1)
        数据 = {}
        for kv in (m.group(2) or "").split(",")[1:]:
            if "=" in kv:
                k, v = kv.split("=", 1)
                数据[k] = _CQ反转义(v)
        段们.append({"type": 类型, "data": 数据})
        位 = m.end()
    if 位 < len(文本) or not 段们:
        段们.append({"type": "text", "data": {"text": _CQ反转义(文本[位:])}})
    return 段们


def _WS事件(事件):
    """给反向 WS（AstrBot）的那份：message 从 CQ 字符串换成数组段，其余不动。"""
    if 事件.get("post_type") == "message" and isinstance(事件.get("message"), str):
        新 = dict(事件)
        新["message"] = CQ转段(事件["message"])
        return 新
    return 事件


class 协议端:
    def _投递循环(self):
        """把队列里的事件投递给机器人。"""
        while True:
            try:
                待发 = self.取待发()
                if 待发:
                    self.发事件到机器人(待发)
                else:
                    time.sleep(0.05)
            except Exception:
                time.sleep(0.1)

    def _心跳循环(self):
        """心跳：30 秒一次，顺便刷 rkey。"""
        while True:
            time.sleep(30)
            try:
                self.投递({"post_type": "meta_event", "meta_event_type": "heartbeat",
                           "self_id": self.账号,
                           "interval": 30000,
                           "平台": "QQ"})
                self._刷rkey()
            except Exception:
                pass

    def _看护循环(self):
        """看护载荷：8 秒一次，不在线就报。"""
        while True:
            time.sleep(8)
            try:
                if self.钩:
                    # 以前这里调 self.钩.最后收包()（那是 int 属性、不是方法），
                    # 每 8 秒抛一次 AttributeError 被吞掉 —— 什么都没看护到。
                    # 现在真查一次健康：载荷 socket 在 / 两分钟内收过包。
                    self.钩.健康()
            except Exception:
                pass

    def _登录态轮询(self):
        """登录态轮询：0.5 秒一次，变了就报。"""
        上次 = None
        while True:
            time.sleep(0.5)
            try:
                if self.钩:
                    态 = self.钩.登录态()
                    if 态 != 上次:
                        上次 = 态
                        self.上报登录态(态)
            except Exception:
                pass

    def __init__(self, 账号, 昵称, 账号目录, 投递地址, 运行时目录):
        self.账号 = str(账号 or "")
        self.昵称 = 昵称 or ""
        self.投递地址 = 投递地址
        self.运行时目录 = 运行时目录
        self.持久 = 持久化(账号目录) if 账号目录 else None
        self.钩 = None
        self._核 = None            # 协议核心（原语服务 _协议核心() 懒建，这里也存一份）
        self.事件队列 = []
        self._队锁 = threading.Lock()
        self._启动时刻 = int(time.time())
        self._消息源 = "载荷推送"
        self.在线设备 = None
        self._应答缓存 = {}
        self._应答锁 = threading.Lock()

    # ------------------------------------------------ 状态
    def 启动时刻(self):
        return self._启动时刻

    def 消息源(self):
        return self._消息源

    def 取自己账号(self):
        return self.账号

    def 设在线设备快照(self, 快照):
        self.在线设备 = 快照

    def 在线设备快照(self):
        return self.在线设备

    # ------------------------------------------------ 钩子/上行
    def 设钩子(self, 钩):
        self.钩 = 钩
        钩.设上行回调(lambda cmd, seq, uin, body, err: self.上行(cmd, seq, uin, body, err))

    def _建核(self):
        """懒建协议核心（跟原语服务 _协议核心() 同一份）。"""
        if not getattr(self, "_核", None):
            try:
                from protocol_core import 协议核心
                self._核 = 协议核心(self.钩)
            except Exception:
                self._核 = None
        return self._核

    def _记应答(self, cmd, body, error):
        with self._应答锁:
            self._应答缓存[cmd] = (body, error)

    def 上行(self, cmd, seq, uin, body, error):
        干净 = (uin or "").strip()
        if 干净.isdigit() and len(干净) >= 5 and 干净 != self.账号:
            self.账号 = 干净       # 学到自己的账号
        self._记应答(cmd, body, error)
        for 事件 in self._包转事件(cmd, seq, 干净, body):
            # 语音转写回执（0x210/61）：只填信箱给 fetch_ptt_text 等，不投递、不入库
            if 事件.get("notice_type") == "ptt_trans":
                try:
                    转写信箱.记(事件.get("message_id"), 事件.get("text") or "")
                except Exception as e:                          # noqa: BLE001
                    print("[协议端] 转写回执入箱失败：%s" % e, flush=True)
                continue
            self.投递(事件)

    def _包转事件(self, cmd, _seq, uin, body):
        if "MsgPush" not in (cmd or ""):
            return []
        # 自号 = 机器人自己，必须用已登录账号（不能用包头 uin，那是发送者/群号）
        try:
            自号 = int(self.账号 or 0)
        except Exception:
            自号 = 0
        if not 自号:
            try:
                自号 = int(uin) if (uin or "").strip().isdigit() else 0
            except Exception:
                自号 = 0
        return 包转事件(造解树(body), 自号)

    # ------------------------------------------------ 事件投递
    def 投递(self, 事件):
        事件 = self._本地化at(事件)
        事件 = self._本地化引用(事件)
        self._记消息(事件)
        with self._队锁:
            self.事件队列.append(事件)

    def 取待发(self):
        with self._队锁:
            待发, self.事件队列 = self.事件队列, []
        return 待发

    def 发事件到机器人(self, 事件们):
        for 事件 in 事件们:
            文本 = json.dumps(事件, ensure_ascii=False)
            ws文 = None
            for cli in getattr(self, "_ws客户端集", []):
                if ws文 is None:
                    ws文 = json.dumps(_WS事件(事件), ensure_ascii=False)
                cli.发事件(ws文)
            if str(self.投递地址 or "").strip().lower() in ("", "off", "none", "-"):
                continue
            try:
                _直连模块.发送POST(
                    self.投递地址,
                    文本.encode("utf-8"), 超时=8)
            except Exception as e:                                # noqa: BLE001
                print("[协议端] 投递事件失败(%s)：%s" % (
                    self.投递地址, e), flush=True)

    def _本地化at(self, 事件):
        raw = 事件.get("raw_message") or ""
        if "[CQ:at,qq=u_" in raw:
            新 = raw.replace("[CQ:at,qq=u_", "[CQ:at,qq=")
            事件["raw_message"] = 新
            事件["message"] = 新
        return 事件

    def _本地化引用(self, 事件):
        return 事件

    def _记消息(self, 事件):
        # 申请/邀请事件（post_type=request）→ 记进请求表，get_friend_requests/get_group_requests 才拉得到。
        # 以前只 _记消息 存消息历史，没存请求表 → 申请列表永远是空的（2026-12-13 补）。
        if (事件.get("post_type") or "") == "request":
            self._记请求(事件)
            return
        # 私聊邀请卡片（com.tencent.qun.invite）→ 记进 GroupInviteTracker，处理群邀请要带真实 msgseq
        卡片 = 事件.get("邀请卡片")
        if 卡片:
            群 = 卡片.get("群号") or 0
            序 = 卡片.get("seq") or 0
            核 = self._核 or self._建核()
            if 核:
                核.记邀请卡片(群, 序)
            try:
                if self.持久 and 群 and 序:
                    self.持久.存邀请卡片(群, 序)      # 落盘：重启后同意邀请仍可用
            except Exception:
                pass
        if not self.持久:
            return
        mid = 事件.get("message_id")
        if not mid:
            return
        群号 = 事件.get("group_id") or 0
        发送者 = 事件.get("user_id") or 0
        # 入站消息自带 sender.uid：顺手落 uid 表。桥接端重启/运行目录重建后 uid 表
        # 是空的，对方发来私聊后回私聊/@ 都要它 —— 以前只有群成员列表/好友列表才
        # 填，私聊回话会 1404「先让 TA 发条消息」，可 TA 发了也没记。
        uid = str((事件.get("sender") or {}).get("uid") or "").strip()
        if 发送者 and uid:
            try:
                self.持久.存uid(发送者, uid)
            except Exception:                                    # noqa: BLE001
                pass
        时间 = 事件.get("time") or 0
        原文 = 事件.get("raw_message") or ""
        私聊 = 群号 == 0
        消息类型 = 事件.get("post_type") or "message"
        段 = 事件.get("_段")
        内容 = json.dumps({"cq": 原文, "段": 段}, ensure_ascii=False) if 段 else 原文
        self.持久.存消息(mid, 群号, 发送者, 时间, 内容, 私聊, 消息类型)
        # 序号落**事件里真的群/私聊序号**（事件.message_seq，来自 MsgPush 元信息 #5）。
        # 以前这里写死 0：查索引拿不到序号 → get_msg / 群精华 / 待回复项引用原句
        # 全部退化（1404「索引里这条消息没有序号」），任务134 的 result=120 就是
        # 待回复项把 0 当 seq 用出来的。事件没带 seq（老事件、系统通知）才留 0。
        try:
            序号 = int(事件.get("message_seq") or 0)
        except (TypeError, ValueError):
            序号 = 0
        if not 序号:
            # 这次没带序号（回显事件 / 系统通知）别把之前落下的真序号抹成 0：
            # 同一条消息会来好几遍（收消息、自己发的回显、重启补推），
            # 只要有一遍缺 seq，写死 0 就等于把真值扔掉。
            try:
                旧 = self.持久.查索引(mid)
                if 旧 and int(旧.get("序号") or 0) > 0:
                    序号 = int(旧["序号"])
            except Exception:                                  # noqa: BLE001
                pass
        self.持久.存索引(mid, 群号, 序号, 发送者, 时间, 私聊)
        if 群号:
            self.持久.存群名(群号, 事件.get("group_name") or "")

    def _记请求(self, 事件):
        """申请/邀请事件 → 存请求表（kind=friend/group，sub_type=invite/add）。

        顺手把申请人的 uin→uid 也记进 uid 表：好友申请处理（0xb65_2c）要 uid 才能构造包，
        但申请人不会先发消息 → uid 表里没有 → 处理会「不知道 uid」。事件里带了 uid，记下就能用。
        """
        if not self.持久:
            return
        flag = 事件.get("flag")
        if not flag:
            return
        # 申请人的 uid（_系统通知事件 产出的 uid 字段）→ 记进 uid 表，供 好友申请处理 查
        uid = 事件.get("uid") or ""
        uin = 事件.get("user_id") or 0
        if uid and uin:
            self.持久.存uid(uin, uid)
        kind = 事件.get("request_type") or ("group" if 事件.get("group_id") else "friend")
        # eventType 原样（群邀请=2，别人申请=1/22）+ operateTransInfo（服务端凭证）
        self.持久.存请求(
            str(flag), kind, 事件.get("sub_type") or "",
            事件.get("user_id") or 0, 事件.get("group_id") or 0,
            事件.get("comment") or "", 事件.get("time") or 0,
            事件.get("event_type") or 0,
            事件.get("operate_trans_info") or 事件.get("operateTransInfo") or "")
        # 邀请通知（sub_type=invite）→ 记进 GroupInviteTracker 配对卡片+通知
        if (事件.get("sub_type") or "") == "invite" and (事件.get("group_id") or 0):
            核 = self._核 or self._建核()
            if 核:
                核.记邀请通知(事件.get("group_id") or 0, 事件.get("uid") or "")

    # ------------------------------------------------ 处理动作（A1：直连 Python，不兜底）
    def 处理动作(self, action, params):
        try:
            回 = 动作库.处理动作(action, params or {})
        except Exception as e:                                    # noqa: BLE001
            return {"status": "failed", "retcode": 1500,
                    "message": "%s: %s" % (type(e).__name__, e), "data": None}
        if 回 is not None:
            return 回
        # A1 不兜底：Python 动作库没这个动作 → 如实报未知动作
        return {"status": "failed", "retcode": 1404,
                "message": "未知动作：%s" % action, "data": None}

    # ------------------------------------------------ 主循环
    def 跑(self):
        print("[协议端] 启动：账号 %s" % self.账号, flush=True)
        if self.钩:
            self.钩.设上行回调(lambda cmd, seq, uin, body, err: self.上行(cmd, seq, uin, body, err))
            self.钩.启动收包循环()
            print("[协议端] 收包循环已启动", flush=True)
        threading.Thread(target=self._投递循环, daemon=True).start()
        threading.Thread(target=self._心跳循环, daemon=True).start()
        threading.Thread(target=self._看护循环, daemon=True).start()
        threading.Thread(target=self._登录态轮询, daemon=True).start()

    # ------------------------------------------------ 保活（keepalive）
    def 上报登录态(self, 登录态):
        self.投递({"post_type": "meta_event", "meta_event_type": "login_state",
                   "self_id": self.账号,
                   "平台": "QQ",
                   "data": 登录态 or {"loggedIn": False}})

    def _预热名单(self):
        """登录后预热一次好友/群名单 + 图片 rkey（让 get_friend_list 等秒回、图片能拼直链）。"""
        try:
            动作库.处理动作("get_friend_list", {"预热": True})
            动作库.处理动作("get_group_list", {"预热": True})
        except Exception:                                        # noqa: BLE001
            pass
        # 预热图片下载 rkey：消息里不带 rkey 时按消息场景（私聊/群）从缓存取。
        # 以前没人拉 rkey 表，rkey缓存 一直空 → 不带 rkey 的图解包后 url=""，取图失败（2026-12-13 修）。
        self._刷rkey()

    def _刷rkey(self):
        """拉一次 0x9067_202 填 rkey缓存（登录后预热 + 心跳定期补，防过期）。"""
        try:
            动作库.处理动作("oidb_fetch_download_rkeys", {})
        except Exception:                                        # noqa: BLE001
            pass


def 造解树(body):
    """裸字节 → 解树.树（包转事件 用）。"""
    import make as 造
    return 造.解包((body or b"").hex())
