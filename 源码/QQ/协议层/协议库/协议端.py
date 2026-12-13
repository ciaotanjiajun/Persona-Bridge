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
sys.path.insert(0, os.path.join(本层, "动作库"))     # 动作库
sys.path.insert(0, os.path.dirname(本层))            # 协议库

from 解树 import 包转事件                                # noqa: E402
import 注册 as 动作库                                  # noqa: E402  Python 动作总入口
from persistence import 持久化                          # noqa: E402


class 协议端:
    def __init__(self, 账号, 昵称, 账号目录, 投递地址, 运行时目录):
        self.账号 = str(账号 or "")
        self.昵称 = 昵称 or ""
        self.投递地址 = 投递地址
        self.运行时目录 = 运行时目录
        self.持久 = 持久化(账号目录) if 账号目录 else None
        self.钩 = None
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

    def _记应答(self, cmd, body, error):
        with self._应答锁:
            self._应答缓存[cmd] = (body, error)

    def _等应答(self, cmd, 超时=8.0):
        截止 = time.time() + 超时
        while True:
            with self._应答锁:
                if cmd in self._应答缓存:
                    return self._应答缓存.pop(cmd)
            if time.time() >= 截止:
                return None
            time.sleep(0.02)

    def 上行(self, cmd, seq, uin, body, error):
        干净 = (uin or "").strip()
        if 干净.isdigit() and len(干净) >= 5 and 干净 != self.账号:
            self.账号 = 干净       # 学到自己的账号
        self._记应答(cmd, body, error)
        for 事件 in self._包转事件(cmd, seq, 干净, body):
            self.投递(事件)

    def _包转事件(self, cmd, _seq, uin, body):
        if "MsgPush" not in (cmd or ""):
            return []
        自号 = int(uin) if uin.isdigit() else int(self.账号 or 0)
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
            try:
                req = urllib.request.Request(
                    self.投递地址, data=json.dumps(事件, ensure_ascii=False).encode(),
                    headers={"Content-Type": "application/json"}, method="POST")
                urllib.request.urlopen(req, timeout=8)
            except Exception as e:                                # noqa: BLE001
                print("[协议端] 投递事件失败：%s" % e, flush=True)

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
        if not self.持久:
            return
        mid = 事件.get("message_id")
        if not mid:
            return
        群号 = 事件.get("group_id") or 0
        发送者 = 事件.get("user_id") or 0
        时间 = 事件.get("time") or 0
        原文 = 事件.get("raw_message") or ""
        私聊 = 群号 == 0
        消息类型 = 事件.get("post_type") or "message"
        段 = 事件.get("_段")
        内容 = json.dumps({"cq": 原文, "段": 段}, ensure_ascii=False) if 段 else 原文
        self.持久.存消息(mid, 群号, 发送者, 时间, 内容, 私聊, 消息类型)
        self.持久.存索引(mid, 群号, 0, 发送者, 时间, 私聊)
        if 群号:
            self.持久.存群名(群号, 事件.get("group_name") or "")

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

    def _投递循环(self):
        while True:
            self.发事件到机器人(self.取待发())
            time.sleep(1)

    # ------------------------------------------------ 保活（keepalive）
    def _心跳循环(self):
        while True:
            time.sleep(30)
            登录态 = self.钩.登录态() if self.钩 else {}
            在线 = bool(登录态.get("loggedIn"))
            事件 = {"post_type": "meta_event", "meta_event_type": "heartbeat",
                    "self_id": self.账号,
                    "status": {"online": 在线, "good": True},
                    "interval": 30000, "载荷": self.钩.健康() if self.钩 else False}
            self.投递(事件)

    def _看护循环(self):
        while True:
            time.sleep(8)
            if self.钩 and not self.钩.健康():
                print("[协议端] 载荷连接不健康，尝试重连", flush=True)
                try:
                    self.钩.连接()
                except Exception as e:                            # noqa: BLE001
                    print("[协议端] 重连失败：%s" % e, flush=True)

    def _登录态轮询(self):
        预热过了 = False
        while True:
            time.sleep(0.5)
            登录态 = self.钩.登录态() if self.钩 else {}
            self.上报登录态(登录态)
            if 登录态.get("loggedIn") and not 预热过了:
                预热过了 = True
                self._预热名单()

    def 上报登录态(self, 登录态):
        self.投递({"post_type": "meta_event", "meta_event_type": "login_state",
                   "data": 登录态 or {"loggedIn": False}})

    def _预热名单(self):
        """登录后预热一次好友/群名单（让 get_friend_list 等秒回）。"""
        try:
            动作库.处理动作("get_friend_list", {"预热": True})
            动作库.处理动作("get_group_list", {"预热": True})
        except Exception:                                        # noqa: BLE001
            pass


def 造解树(body):
    """裸字节 → 解树.树（包转事件 用）。"""
    import 造
    return 造.解包((body or b"").hex())
