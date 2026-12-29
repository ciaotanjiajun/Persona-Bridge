#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""目标平台矩阵与载荷契约 —— Win / Linux 平台差异的唯一事实源。

对照 NotRainMeow（packages/common/src/release-targets.ts + SNOWNATIVE.md）的做法：
    上层（OneBot、协议层、Machine 核心）只认一套契约，不判断自己跑在什么系统上；
    平台差异全部收敛到「产物目录 / 注入器 / 通道命名」这三件事，由本文件统一给出。

三条契约（改任何一条，载荷源码与上层要同时改）：
  1 帧：QHP1，40 字节小端头 + cmd + msg + body，Win / Linux 完全一致；
  2 通道：control 发包、recv 收包/应答，两条通道必须同时存在；
     Windows = \\\\.\\pipe\\qqhook-<control|recv>-<pid>（命名管道，字节流）
     Linux   = <运行时>/mojo.<pid>.<control|recv>.sock（AF_UNIX 字节流）
  3 目标矩阵：win32-x64 / win32-arm64 / linux-x64 / linux-arm64。
     原生产物按目标分目录随包带齐，不现场编译；macOS 目前没有有头注入载荷，
     显式列为不支持，而不是假装能跑。

本文件在 source/runtime/（对齐 NotRainMeow 的 packages/runtime），只管「目标与契约」，
不猜具体机器上的路径（那是 层路径.py / 宿主层的事）。
"""

import os
import platform
import sys

# 随发行包带齐原生产物的四个目标（对齐 NotRainMeow 的 RELEASE_TARGETS）
目标矩阵 = ("win32-x64", "win32-arm64", "linux-x64", "linux-arm64")

# 已知但尚未提供载荷的系统：显式列出来，好让控制台给出准确提示而不是撞异常
未支持系统 = {"darwin": "macOS 暂无 QQNT 有头注入载荷（QQNT 的 macOS 客户端没有对应的注入面）"}

# ---- QHP1 帧契约（与 frame_session.py / Rust 载荷 pipe.rs 逐字节一致）----
帧magic = 0x31504851
帧头长 = 40
OP_发请求 = 2
OP_收包 = 6
帧头格式 = "<IHHIiIIIIQ"

# ---- 各目标的原生产物 / 注入器文件名 ----
载荷文件名 = {
    "win32-x64": "qqhook.dll",
    "win32-arm64": "qqhook.dll",
    "linux-x64": "libqq_payload-final-1211.so",
    "linux-arm64": "libqq_payload-final-1211.so",
}
注入器文件名 = {
    "win32-x64": "injector_windows.py",
    "win32-arm64": "injector_windows.py",
    "linux-x64": "injector",
    "linux-arm64": "injector",
}

_发行层 = os.path.dirname(os.path.abspath(__file__))        # source/runtime（对齐 nrm packages/runtime）
_src根 = os.path.dirname(_发行层)                            # source
_产物根 = os.path.join(_发行层, "native")                    # source/runtime/native/<目标>/（清单 + 成品）
_载荷层 = os.path.join(_src根, "QQ", "payload_layer")
_存量产物根 = os.path.join(_载荷层, "artifacts")              # 存量 Linux 包把 .so 放这里，兼容
_工具根 = os.path.join(_载荷层, "utils")


def 系统():
    """归一到 win32 / linux / darwin（不用到处写 sys.platform.startswith）。"""
    值 = sys.platform
    if 值.startswith("win"):
        return "win32"
    if 值 == "darwin":
        return "darwin"
    return "linux"


def 架构():
    """归一到 x64 / arm64（platform.machine 在三家系统上拼法不同）。"""
    值 = platform.machine().lower()
    if 值 in ("x86_64", "amd64", "x64"):
        return "x64"
    if 值 in ("aarch64", "arm64"):
        return "arm64"
    return 值


def 当前目标():
    """与 NotRainMeow currentTarget() 同形：'win32-x64' / 'linux-x64' ..."""
    return "%s-%s" % (系统(), 架构())


def 是支持目标(目标=None):
    return (目标 or 当前目标()) in 目标矩阵


def 不支持说明(目标=None):
    """不支持时给一句准确原因；支持时返回空串。"""
    标 = 目标 or 当前目标()
    系 = 标.split("-", 1)[0]
    if 标 in 目标矩阵:
        return ""
    if 系 in 未支持系统:
        return 未支持系统[系]
    return "没有为 %s 准备载荷产物；支持的目标：%s" % (标, " / ".join(目标矩阵))


def 产物目录(目标=None):
    """runtime/native/<目标>/ —— 按目标分目录，清单与成品随包带齐（对齐 nrm packages/runtime/native）。"""
    return os.path.join(_产物根, 目标 or 当前目标())


def 载荷路径(目标=None):
    """按目标找载荷成品；优先 runtime/native/<目标>/，回退存量 artifacts/ 布局（Linux 现网）。"""
    标 = 目标 or 当前目标()
    名 = 载荷文件名.get(标, "")
    if not 名:
        return ""
    按目标 = os.path.join(产物目录(标), 名)
    if os.path.isfile(按目标):
        return 按目标
    # 存量 Linux 包把 .so 直接放在 载荷层/artifacts/ 下，只兼容「当前目标」，
    # 别让 linux-arm64 也回退到 x64 的 .so（那会误报成品齐全）
    if 标 == 当前目标() and 系统() == "linux":
        存量 = os.path.join(_存量产物根, 名)
        if os.path.isfile(存量):
            return 存量
    return 按目标


def 注入器路径(目标=None):
    """按目标找注入器；Windows 用 Python 注入器，Linux 用 ELF 注入器。"""
    标 = 目标 or 当前目标()
    系 = 标.split("-", 1)[0]
    名 = 注入器文件名.get(标, "")
    if not 名:
        return ""
    按目标 = os.path.join(产物目录(标), 名)
    if os.path.isfile(按目标):
        return 按目标
    # Windows 注入器是纯 Python 脚本，x64/arm64 共用，常驻 载荷层/utils/；
    # Linux ELF 注入器按架构分目录，只对「当前目标」回退到 utils/（现网布局），
    # 避免把本机 x64 的 ELF 算到 arm64 头上。
    if 系 == "win32" or 标 == 当前目标():
        常驻 = os.path.join(_工具根, 名)
        if os.path.isfile(常驻):
            return 常驻
    return os.path.join(产物目录(标), 名)


def 通道名(通道, pid, 目标=None):
    """control / recv 通道名 —— Windows 命名管道、Linux socket 文件名。上层只调这一个。"""
    标 = 目标 or 当前目标()
    系 = 标.split("-", 1)[0]
    if 通道 not in ("control", "recv"):
        raise ValueError("通道只能是 control / recv：%r" % (通道,))
    if 系 == "win32":
        return r"\\.\pipe\qqhook-%s-%d" % (通道, int(pid))
    if 系 == "linux":
        return "mojo.%d.%s.sock" % (int(pid), 通道)
    raise RuntimeError(不支持说明(标) or ("不支持的平台：%s" % 标))


def 说明():
    """给控制台/自检用：当前目标与契约一眼看清。"""
    return {
        "当前目标": 当前目标(),
        "目标矩阵": list(目标矩阵),
        "支持": 是支持目标(),
        "不支持说明": 不支持说明(),
        "载荷": 载荷路径(),
        "注入器": 注入器路径(),
        "帧头长": 帧头长,
        "帧magic": 帧magic,
    }
