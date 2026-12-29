#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""宿主后端 —— 把「认 QQ 进程 / 挂载荷 / 起协议端」的平台差异收敛到一处。

对照 NotRainMeow 的 packages/bridge：宿主层是唯一判断平台的地方，
上层（控制台、协议层、Machine 核心）只认下面这一套统一接口，不认自己跑在什么系统上。

  系统() / 当前目标() / 支持说明()   平台识别与不支持原因
  进程们()                           [{pid, 已注入, 载荷在跑, 配置根, 在使用目录}]
  载荷在跑(pid) / 注入(pid) / 卸载(pid) / 启动(pid)
  配置根们()                         QQ 登录库所在的数据根

Linux 分支沿用宿主层既有的 /proc + ptrace + systemd 实现（inject.py 本体），
行为一行不改；Windows 分支委托 payload_layer/utils/injector_windows.py；
macOS 显式返回 支持说明()，不假装能跑。
"""

import glob
import importlib.util
import os
import sys

# 本文件在 source/runtime/，与 target.py 同目录（对齐 nrm packages/bridge 的平台分派层）
_HERE = os.path.dirname(os.path.abspath(__file__))          # source/runtime
_src根 = os.path.dirname(_HERE)                              # source
_QQ根 = os.path.join(_src根, "QQ")
_HOST_UTILS = os.path.join(_QQ根, "host_layer", "utils")
import target as 目标契约  # noqa: E402  # 同目录，单一事实源


def 系统():
    return 目标契约.系统()


def 当前目标():
    return 目标契约.当前目标()


def 支持说明():
    return 目标契约.不支持说明()


def _windows注入器():
    """延迟导入：injector_windows.py 顶层调 ctypes.WinDLL，只有真 Windows 才有。"""
    if os.name != "nt":
        raise RuntimeError("Windows 注入器只在 Windows 上运行；当前是 %s" % 当前目标())
    路 = os.path.join(_QQ根, "payload_layer", "utils", "injector_windows.py")
    spec = importlib.util.spec_from_file_location("injector_windows", 路)
    模 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(模)
    return 模


def _windows配置根们():
    """QQNT Windows 的数据根：优先 LOCALAPPDATA，其次 Documents/Tencent。"""
    出 = []
    for 环 in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        基 = os.environ.get(环, "")
        if 基:
            出.append(os.path.join(基, "Tencent", "QQNT"))
    hom = os.path.expanduser("~")
    出.append(os.path.join(hom, "Documents", "Tencent", "QQNT"))
    return [p for p in dict.fromkeys(出) if os.path.isdir(p)]


def 载荷在跑(pid):
    """control + recv 两条通道同时存在才算载荷在跑（统一契约：缺一条就不算）。"""
    if 系统() == "win32":
        注入器 = _windows注入器()
        return (注入器.管道存在("qqhook-control-%d" % int(pid))
                and 注入器.管道存在("qqhook-recv-%d" % int(pid)))
    if 系统() == "linux":
        # Linux 现网：运行时目录/qqprobe-*/mojo.<pid>.recv.sock
        rt = os.environ.get("XDG_RUNTIME_DIR") or ("/run/user/%d" % os.getuid()
                                                   if hasattr(os, "getuid") else "")
        return bool(glob.glob(os.path.join(rt, "qqprobe-*",
                                           "mojo.%d.recv.sock" % int(pid))))
    return False


def 进程们():
    """[{pid, 已注入, 载荷在跑, 配置根, 在使用目录}] —— 上层只认这一种形状。"""
    if 系统() == "win32":
        注入器 = _windows注入器()
        表 = 注入器.QQ进程列表()
        主 = 注入器.找主进程(表)
        出 = []
        for pid, _ppid, _命令行 in 表:
            if pid != 主:
                continue
            模块 = 注入器.已加载模块(pid)
            出.append({
                "pid": pid,
                "已注入": "qqhook.dll" in 模块,
                "载荷在跑": 载荷在跑(pid),
                "配置根": (_windows配置根们() or [""])[0],
                "在使用目录": "",
            })
        return 出
    if 系统() == "linux":
        # Linux 交给 inject.py 本体的 主进程们()，保持现网 /proc 认号逻辑零改动
        spec = importlib.util.spec_from_file_location("inject_linux", os.path.join(_HOST_UTILS, "inject.py"))
        模 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(模)
        return 模.主进程们()
    return []


def 注入(pid, 提权=False):
    """挂载荷。仅 Windows 分支走这里；Linux 由 inject.py 本体处理，macOS 报不支持。"""
    说明 = 支持说明()
    if 说明:
        raise RuntimeError(说明)
    if 系统() == "win32":
        注入器 = _windows注入器()
        dll = 目标契约.载荷路径()
        状态, _句柄 = 注入器.注入(int(pid), dll)
        注入器.写载荷pid(int(pid))
        注入器.等管道(int(pid))
        return 状态
    raise RuntimeError("宿主后端.注入 只服务 Windows；Linux 请走 inject.py 本体")


def 配置根们():
    """QQ 登录库所在的数据根（认号用）。"""
    if 系统() == "win32":
        return _windows配置根们()
    if 系统() == "linux":
        出 = []
        for 环 in ("XDG_CONFIG_HOME", "HOME"):
            基 = os.environ.get(环, "")
            if 环 == "HOME" and 基:
                基 = os.path.join(基, ".config")
            if 基:
                出.append(基)
        return 出
    return []


def 说明():
    return {
        "系统": 系统(),
        "当前目标": 当前目标(),
        "支持": not bool(支持说明()),
        "不支持说明": 支持说明(),
        "载荷": 目标契约.载荷路径(),
        "产物目录": 目标契约.产物目录(),
    }
