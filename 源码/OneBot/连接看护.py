#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""连接看护 —— 协议端断线自动恢复：指数退避 + 失败写因 + 状态上报。

from __future__ import annotations
学 NeroNet（2026-12-14 用户指定）：
- 指数退避：1s → 2s → 4s → … → 60s 封顶，无限重试。
- 失败写因：断开时写清 `socket closed / token expired / server 403 / heartbeat timeout`。
- 状态可视化：写 `数据/连接状态.json`，控制台 /api/connection 读这份。

三个协议端（QQ / B站 / 抖音）各调一个 看护 实例：
    看护 = 连接看护("QQ")
    看护.断线("socket closed")        # 记原因 + 算退避
    秒 = 看护.等()                     # 该睡多久
    看护.恢复()                        # 连上了，清计数
    看护.状态()                        # 给 /api/connection 读

轮询式（B站/抖音）没有"断线"事件，用 心跳失败() 等价触发退避。
"""

import json
import os
import time

_源码根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_连接根 = os.path.dirname(_源码根)
_Bot根 = os.path.dirname(_连接根)


def _状态路径():
    return os.path.join(_Bot根, "数据", "连接状态.json")


class 连接看护:
    """一个协议端一个实例。管退避、记原因、写状态。"""

    def __init__(self, 平台: str):
        self.平台 = 平台
        self._次数 = 0            # 连续失败次数
        self._上次失败 = ""       # 最近一次失败原因
        self._上次恢复 = time.time()  # 最近一次成功连接的时间
        self._首次失败 = 0.0      # 本轮断线的起点（第一次失败时刻）
        self._状态 = "连接中"     # 连接中 / 重连中 / 已断
        self._起 = time.time()

    # ---- 退避 ----
    def 退避秒(self) -> float:
        """指数退避：1s → 2s → 4s → … → 60s 封顶。"""
        if self._次数 <= 0:
            return 0.0
        return min(60.0, 2.0 ** (self._次数 - 1))

    # ---- 事件 ----
    def 断线(self, 原因: str = ""):
        """记一次断线。算退避、写状态。"""
        self._次数 += 1
        if self._次数 == 1:
            self._首次失败 = time.time()
        self._上次失败 = str(原因 or "未知原因")
        self._状态 = "重连中" if self._次数 < 100 else "已断"
        self._写状态()
        # 写日志（stdout 让 systemd journal 收走）
        print("[连接看护] %s 断线(第%d次)：%s，%g 秒后重连"
              % (self.平台, self._次数, self._上次失败, self.退避秒()), flush=True)

    def 心跳失败(self, 原因: str = ""):
        """轮询式协议端的"断线"等价物。"""
        self.断线(原因 or "心跳超时")

    def 恢复(self):
        """连上了。清计数、记时间、写状态。"""
        if self._次数 > 0:
            耗时 = time.time() - (self._首次失败 or self._上次恢复)
            print("[连接看护] %s 已恢复（经历 %d 次重试，中断 %g 秒）"
                  % (self.平台, self._次数, 耗时), flush=True)
        self._次数 = 0
        self._上次失败 = ""
        self._状态 = "连接中"
        self._上次恢复 = time.time()
        self._写状态()

    def 等(self) -> float:
        """该睡多久再重连（秒）。给 while 循环里 time.sleep(看护.等())。"""
        return self.退避秒()

    # ---- 状态 ----
    def 状态(self) -> dict:
        return {
            "平台": self.平台,
            "状态": self._状态,
            "连续失败": self._次数,
            "最近原因": self._上次失败,
            "退避秒": round(self.退避秒(), 1),
            "运行秒": int(time.time() - self._起),
        }

    # ---- 持久化 ----
    def _写状态(self):
        """把所有平台的状态汇总写一份 JSON，给 /api/connection 读。"""
        路 = _状态路径()
        os.makedirs(os.path.dirname(路), exist_ok=True)
        表 = _读全状态()
        表[self.平台] = self.状态()
        表["_更新"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(路, "w", encoding="utf-8") as f:
                json.dump(表, f, ensure_ascii=False, indent=1)
        except Exception:
            pass


def _读全状态() -> dict:
    路 = _状态路径()
    if not os.path.isfile(路):
        return {}
    try:
        with open(路, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def 全部状态() -> dict:
    """给 /api/connection 用：返回所有平台连接状态。"""
    return _读全状态()
