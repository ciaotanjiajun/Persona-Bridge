#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""injector_windows.py —— 给运行中的 Windows QQ 主进程（QQ.exe 无 --type= 的那个）挂 qqhook.dll。

跟 Linux 版 `utils/injector` 同一分工：只负责"找到 QQ 主进程 → 挂载荷 → 确认管道起来"，
QQ 登录/启动不归这里管（用户自己开官方 QQ 登录）。

做法：OpenProcess → VirtualAllocEx 写 DLL 路径（UTF-16）→ CreateRemoteThread(LoadLibraryW)
→ 等远程线程返回 → 轮询 \\.\pipe\qqhook-control-<pid> 出现。

用法（用协议端 venv 的 python 或任意 64 位 Python 3）：
  python injector_windows.py                 看：QQ 进程列表 / 是否已挂 qqhook.dll / 管道在不在
  python injector_windows.py --注入          自动挑 QQ 主进程注入
  python injector_windows.py --注入 <pid>    指定 pid 注入
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import glob
import json
import os
import subprocess
import sys
import time

本目录 = os.path.dirname(os.path.abspath(__file__))                 # payload_layer\utils
载荷层 = os.path.dirname(本目录)                                      # 载荷层
DLL = os.path.join(载荷层, "source_layer_windows", "artifacts_windows", "qqhook.dll")
协议根 = os.path.dirname(os.path.dirname(os.path.dirname(载荷层)))   # D:\Bot\协议
运行时基 = os.path.join(协议根, "数据", "运行时")

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_READ = 0x0010
PROCESS_CREATE_THREAD = 0x0002
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04
TH32CS_SNAPPROCESS = 0x02
TH32CS_SNAPMODULE = 0x08
TH32CS_SNAPMODULE32 = 0x10
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value


# ---------------------------------------------------------------- Win32 结构
class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.c_void_p), ("modBaseSize", wt.DWORD),
        ("hModule", ctypes.c_void_p),
        ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260),
    ]


class WIN32_FIND_DATAW(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", wt.DWORD), ("ftCreationTime", wt.FILETIME),
        ("ftLastAccessTime", wt.FILETIME), ("ftLastWriteTime", wt.FILETIME),
        ("nFileSizeHigh", wt.DWORD), ("nFileSizeLow", wt.DWORD),
        ("dwReserved0", wt.DWORD), ("dwReserved1", wt.DWORD),
        ("cFileName", wt.WCHAR * 260), ("cAlternateFileName", wt.WCHAR * 14),
    ]


# ---------------------------------------------------------------- 进程/管道枚举
def 枚举管道():
    """\\\\.\\pipe\\ 下全部名字（os.listdir 对设备命名空间不支持，用 FindFirstFileW）。"""
    k32.FindFirstFileW.restype = wt.HANDLE
    k32.FindFirstFileW.argtypes = [wt.LPCWSTR, ctypes.POINTER(WIN32_FIND_DATAW)]
    k32.FindNextFileW.argtypes = [wt.HANDLE, ctypes.POINTER(WIN32_FIND_DATAW)]
    k32.FindClose.argtypes = [wt.HANDLE]
    数据 = WIN32_FIND_DATAW()
    h = k32.FindFirstFileW("\\\\.\\pipe\\*", ctypes.byref(数据))
    名们 = []
    if not h or h == INVALID_HANDLE_VALUE:
        return 名们
    try:
        while True:
            名们.append(数据.cFileName)
            if not k32.FindNextFileW(h, ctypes.byref(数据)):
                break
    finally:
        k32.FindClose(h)
    return 名们


def 管道存在(名):
    目标 = 名.lower()
    return any(n.lower() == 目标 for n in 枚举管道())


def _toolhelp进程表():
    """[(pid, ppid, exe名)]"""
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    快照 = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not 快照 or 快照 == INVALID_HANDLE_VALUE:
        return []
    项 = PROCESSENTRY32W()
    项.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    表 = []
    try:
        if k32.Process32FirstW(快照, ctypes.byref(项)):
            while True:
                表.append((int(项.th32ProcessID), int(项.th32ParentProcessID), 项.szExeFile))
                if not k32.Process32NextW(快照, ctypes.byref(项)):
                    break
    finally:
        k32.CloseHandle(快照)
    return 表


def QQ进程列表():
    """[(pid, ppid, 命令行)] —— 命令行走 PowerShell Win32_Process（拿不到就留空）。"""
    try:
        脚本 = ("Get-CimInstance Win32_Process -Filter \"Name='QQ.exe'\" | "
                "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress")
        出 = subprocess.run(["powershell", "-NoProfile", "-Command", 脚本],
                            capture_output=True, text=True, timeout=25).stdout.strip()
        if 出:
            数据 = json.loads(出)
            if isinstance(数据, dict):
                数据 = [数据]
            表 = [(int(x.get("ProcessId") or 0), int(x.get("ParentProcessId") or 0),
                   str(x.get("CommandLine") or "")) for x in 数据 if x.get("ProcessId")]
            if 表:
                return 表
    except Exception:                                                 # noqa: BLE001
        pass
    表 = []
    for pid, ppid, 名 in _toolhelp进程表():
        if 名.lower() == "qq.exe":
            表.append((pid, ppid, ""))
    return 表


def 找主进程(表):
    """QQ 主进程 = QQ.exe 里命令行不带 --type= / renderer / gpu-process 的那个。"""
    for pid, _ppid, 命令 in 表:
        低 = (命令 or "").lower()
        if 命令 and "--type=" not in 低 and "renderer" not in 低 and "gpu-process" not in 低:
            return pid
    qq集 = {p for p, _, _ in 表}
    根 = [p for p, pp, _ in 表 if pp not in qq集]
    if len(根) == 1:
        return 根[0]
    return min(qq集) if qq集 else 0


def 已加载模块(pid):
    """{小写模块名: 基址}（Toolhelp 模块快照，64 位 Python 对 64 位进程）。"""
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    快照 = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if not 快照 or 快照 == INVALID_HANDLE_VALUE:
        return {}
    项 = MODULEENTRY32W()
    项.dwSize = ctypes.sizeof(MODULEENTRY32W)
    出 = {}
    try:
        if k32.Module32FirstW(快照, ctypes.byref(项)):
            while True:
                出[项.szModule.lower()] = int(项.modBaseAddr or 0)
                if not k32.Module32NextW(快照, ctypes.byref(项)):
                    break
    finally:
        k32.CloseHandle(快照)
    return 出


# ---------------------------------------------------------------- 注入
def 注入(pid, dll=None):
    """远程 LoadLibraryW 注入。返回 (状态文字, HMODULE值)。"""
    dll = os.path.abspath(dll or DLL)
    if not os.path.isfile(dll):
        raise RuntimeError("找不到 DLL：%s" % dll)
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise RuntimeError("必须用 64 位 Python（QQ 是 64 位进程）")
    已在 = 已加载模块(pid).get("qqhook.dll")
    if 已在:
        return ("已注入（qqhook.dll 早已加载，未重复注入）", 已在)

    k32.OpenProcess.restype = wt.HANDLE
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    访问 = (PROCESS_CREATE_THREAD | PROCESS_VM_OPERATION | PROCESS_VM_WRITE
            | PROCESS_VM_READ | PROCESS_QUERY_INFORMATION)
    进程 = k32.OpenProcess(访问, False, pid)
    if not 进程:
        raise RuntimeError("OpenProcess(%d) 失败，GetLastError=%d（QQ 权限比本进程高？请用管理员身份运行）"
                           % (pid, ctypes.get_last_error()))
    远程串 = 0
    try:
        k32.VirtualAllocEx.restype = ctypes.c_void_p
        k32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
        缓冲 = ctypes.create_unicode_buffer(dll)
        大小 = ctypes.sizeof(缓冲)
        远程串 = k32.VirtualAllocEx(进程, None, 大小, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
        if not 远程串:
            raise RuntimeError("VirtualAllocEx 失败，GetLastError=%d" % ctypes.get_last_error())

        k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        写了 = ctypes.c_size_t(0)
        if not k32.WriteProcessMemory(进程, ctypes.c_void_p(远程串),
                                      ctypes.cast(缓冲, ctypes.c_void_p), 大小, ctypes.byref(写了)):
            raise RuntimeError("WriteProcessMemory 失败，GetLastError=%d" % ctypes.get_last_error())

        k32.GetModuleHandleW.restype = wt.HMODULE
        k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        k32.GetProcAddress.restype = ctypes.c_void_p
        k32.GetProcAddress.argtypes = [wt.HMODULE, wt.LPCSTR]
        内核 = k32.GetModuleHandleW("kernel32.dll")
        载入址 = k32.GetProcAddress(内核, b"LoadLibraryW")
        if not 载入址:
            raise RuntimeError("拿不到 LoadLibraryW 地址")

        k32.CreateRemoteThread.restype = wt.HANDLE
        k32.CreateRemoteThread.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                           ctypes.c_void_p, ctypes.c_void_p, wt.DWORD,
                                           ctypes.POINTER(wt.DWORD)]
        线程号 = wt.DWORD(0)
        线程 = k32.CreateRemoteThread(进程, None, 0, ctypes.c_void_p(载入址),
                                      ctypes.c_void_p(远程串), 0, ctypes.byref(线程号))
        if not 线程:
            raise RuntimeError("CreateRemoteThread 失败，GetLastError=%d" % ctypes.get_last_error())
        try:
            k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
            等 = k32.WaitForSingleObject(线程, 15000)
            码 = wt.DWORD(0)
            k32.GetExitCodeThread.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
            k32.GetExitCodeThread(线程, ctypes.byref(码))
            if 等 != 0:
                return ("LoadLibraryW 15 秒未返回（可能仍在初始化，继续看管道）", 0)
            if not 码.value:
                raise RuntimeError("LoadLibraryW 在 QQ 进程里返回 0（DLL 依赖缺失/位数不符/被拦截）")
            return ("注入成功", int(码.value))
        finally:
            k32.CloseHandle(线程)
    finally:
        if 远程串:
            k32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
            k32.VirtualFreeEx(进程, ctypes.c_void_p(远程串), 0, MEM_RELEASE)
        k32.CloseHandle(进程)


def 等管道(pid, 超时=12.0):
    到期 = time.time() + 超时
    while time.time() < 到期:
        if 管道存在("qqhook-control-%d" % pid) and 管道存在("qqhook-recv-%d" % pid):
            return True
        time.sleep(0.2)
    return False


def 写载荷pid(pid):
    """写运行时目录 载荷pid.txt（协议端 帧会话 优先读它定位管道）。"""
    写了 = []
    for 目 in glob.glob(os.path.join(运行时基, "qqprobe-*")):
        try:
            os.makedirs(目, exist_ok=True)
            with open(os.path.join(目, "载荷pid.txt"), "w", encoding="utf-8") as f:
                f.write(str(pid))
            写了.append(目)
        except OSError:
            pass
    return 写了


def 日志尾巴(dll=None, 行数=12):
    路 = os.path.join(os.path.dirname(os.path.abspath(dll or DLL)), "qqhook.log")
    try:
        with open(路, "r", encoding="utf-8", errors="replace") as f:
            行们 = f.read().splitlines()
        return 行们[-行数:]
    except OSError:
        return []


# ---------------------------------------------------------------- CLI
def 打印概览():
    表 = QQ进程列表()
    主 = 找主进程(表)
    管道集 = {n.lower() for n in 枚举管道()}
    print("qqhook.dll：%s" % DLL)
    if not 表:
        print("没有在跑的 QQ.exe（请先打开官方 QQ 登录）")
        return
    print("QQ 进程：")
    for pid, ppid, 命令 in sorted(表, key=lambda x: x[0]):
        短 = (命令 or "").replace("\n", " ")[:90]
        模集 = 已加载模块(pid)
        已 = ("已挂 qqhook.dll @ 0x%x" % 模集["qqhook.dll"]) if "qqhook.dll" in 模集 else "未挂"
        print("  pid=%-6d ppid=%-6d %s%s" % (pid, ppid, "← 主进程 " if pid == 主 else "", 已))
        if 短:
            print("           %s" % 短)
    if 主:
        在 = ("qqhook-control-%d" % 主) in 管道集 and ("qqhook-recv-%d" % 主) in 管道集
        print("主进程 pid=%d；命名管道（control+recv）：%s" % (主, "在" if 在 else "不在"))


def 主():
    解析 = argparse.ArgumentParser(description="给 Windows QQ 主进程注入 qqhook.dll")
    解析.add_argument("--注入", nargs="?", const="auto", default="", metavar="PID或auto",
                      help="注入：不带值=自动找 QQ 主进程，或指定 pid")
    args = 解析.parse_args()

    if not args.注入:
        打印概览()
        return 0

    表 = QQ进程列表()
    if not 表:
        print("[注入器] 没有在跑的 QQ.exe：请先打开官方 QQ 登录", file=sys.stderr)
        return 2
    if args.注入 == "auto":
        pid = 找主进程(表)
        if not pid:
            print("[注入器] 认不出 QQ 主进程", file=sys.stderr)
            return 2
    else:
        try:
            pid = int(args.注入)
        except ValueError:
            print("[注入器] --注入 要给 pid 或留空自动挑", file=sys.stderr)
            return 2
        if pid not in {p for p, _, _ in 表}:
            print("[注入器] pid=%d 不是正在跑的 QQ.exe" % pid, file=sys.stderr)
            return 2

    到 = time.time() + 15
    状态 = ""
    while time.time() < 到:
        状态, 句柄 = 注入(pid)
        print("[注入器] pid=%d %s (HMODULE=0x%x)" % (pid, 状态, 句柄))
        if 等管道(pid, 超时=8.0):
            break
        if "已注入" in 状态:
            break
        time.sleep(1.0)
    if 等管道(pid, 超时=2.0):
        写载荷pid(pid)
        print("[注入器] 命名管道已就绪：\\\\.\\pipe\\qqhook-control-%d / qqhook-recv-%d" % (pid, pid))
        if 写载荷pid(pid):
            print("[注入器] 已写 载荷pid.txt → %s" % "; ".join(写载荷pid(pid)))
        for 行 in 日志尾巴():
            print("  | " + 行)
        return 0
    print("[注入器] 注入后没等到 qqhook 命名管道；DLL 日志尾巴：", file=sys.stderr)
    for 行 in 日志尾巴():
        print("  | " + 行, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(主())
