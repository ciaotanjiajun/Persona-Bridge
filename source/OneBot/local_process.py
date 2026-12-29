#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地进程 —— 没有 systemd 的机器上，替代 systemctl 管理协议端 / 连接控制台。

单元名沿用层路径里的「单元」叫法（persona-bridge-qq@<uin> 等），只是落在
`协议/数据/运行/<单元>.pid` + `协议/数据/日志/<单元>.log`，不再是 systemd。

谁在用：
  · 连接控制台（服务.py / 注入.py）：注入后起协议端、按钮启停、概览/进程页状态、日志尾巴；
  · 启动.sh / 停止.sh 用的是同一套 pid / 日志文件名，两边互相认。

行为约定：
  · 启动 = 脱离会话（start_new_session）直接拉起 源码/ 下对应入口，解释器用当前 `sys.executable`；
  · 单元状态只有 active（pid 活着）/ inactive（没跑），够前端那些「在跑/已停」判断用；
  · 端口从 `数据/账号/<平台>/<uin>/账号信息.yaml` 的 `端口:` 读，读不到按平台默认段。
"""

import os
import re
import signal
import socket
import subprocess
import sys
import time

import layer_path as 层路径

协议根 = 层路径.连接根
运行目录 = os.path.join(协议根, "数据", "运行")
日志目录 = os.path.join(协议根, "数据", "日志")
# 端口起点跟 层路径.端口段表 共用一份，别各抄一张表。
# 平台名全项目只用中文全称：源码目录、账号目录、平台参数都是它本身，不做别名判断。
默认端口 = 层路径.端口段表


def 单元名(平台, uin):
    return 层路径.协议端单元(str(平台 or "").strip(), str(uin or "").strip())


def _pid路径(单元):
    return os.path.join(运行目录, 单元 + ".pid")


def _日志路径(单元):
    return os.path.join(日志目录, 单元 + ".log")


# 平台判定只在这一处，其余函数按它分支（Linux 保持 /proc 认号零回退）
_是Linux = (层路径.目标契约.系统() == "linux")
_是Windows = (层路径.目标契约.系统() == "win32")
_强杀信号 = getattr(signal, "SIGKILL", signal.SIGTERM)


def 活(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if _是Linux:
        return os.path.isdir("/proc/%d" % pid)
    # Win/macOS 没有 /proc：os.kill(pid, 0) 只探存在、不发信号
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        # Windows 上进程存在但权限不足会抛 PermissionError，仍算活着
        return _是Windows
    except OSError:
        return False


def _读pid(路):
    try:
        with open(路, encoding="utf-8") as f:
            值 = f.read().strip()
        return int(值) if 值.isdigit() else 0
    except OSError:
        return 0


def 当前pid(单元):
    pid = _读pid(_pid路径(单元))
    return pid if 活(pid) else 0


def 端口(平台, uin):
    平 = str(平台 or "").strip()
    路 = os.path.join(层路径.账号根, 平, str(uin or ""), "账号信息.yaml")
    try:
        with open(路, encoding="utf-8") as f:
            for 行 in f:
                m = re.match(r"^\s*端口:\s*['\"]?(\d+)", 行)
                if m:
                    return int(m.group(1))
    except OSError:
        pass
    return 默认端口.get(平, 3000)


def _在听(端口号):
    try:
        with socket.create_connection(("127.0.0.1", int(端口号)), timeout=0.4):
            return True
    except OSError:
        return False


def _入口(平台, uin):
    """(入口脚本, 工作目录, 参数) —— 平台名直接就是 source/ 下的目录名。"""
    平 = str(平台 or "").strip()
    源码 = os.path.join(协议根, "source", 平, "protocol_layer")
    if 平 == "QQ":
        return (os.path.join(源码, "protocol_lib", "account_start.py"), 源码, [str(uin)])
    if 平 in 层路径.平台们:
        return (os.path.join(源码, "protocol_lib", "protocol_side.py"), 源码,
                ["--账号", str(uin)])
    raise RuntimeError("不认的平台：%s" % 平台)


def _日志尾巴(路, 行数=15):
    try:
        with open(路, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()[-int(行数):]
    except OSError:
        return []


def 状态(单元):
    pid = 当前pid(单元)
    if 单元 == "persona-bridge-panel":
        return {"状态": "active" if pid else "inactive",
                "子": "running" if pid else "dead", "pid": pid or None, "重启": 0}
    单元 = str(单元 or "")
    if 单元 == "persona-bridge-qq":
        pid = 找基础单元pid("persona-bridge-qq")
    return {"状态": "active" if pid else "inactive",
            "子": "running" if pid else "dead", "pid": pid or None, "重启": 0}


def 找基础单元pid(前缀):
    """给 `persona-bridge-qq` 这种不带 @ 的老叫法找当前活着的实例。"""
    try:
        名单 = sorted(os.listdir(运行目录))
    except OSError:
        return 0
    for 名 in 名单:
        if 名.startswith(前缀) and 名.endswith(".pid"):
            pid = _读pid(os.path.join(运行目录, 名))
            if 活(pid):
                return pid
    return 0


def 单元快照(单元们):
    出 = {}
    for 单元 in 单元们:
        出[单元] = 状态(单元)
    return 出


def _等端口(端口号, pid, 超时=8.0):
    截止 = time.time() + 超时
    while time.time() < 截止:
        if _在听(端口号):
            return True
        if not 活(pid):
            return False
        time.sleep(0.25)
    return _在听(端口号)


def 启动(平台, uin, 重启=False):
    平 = str(平台 or "").strip()
    uin = str(uin or "").strip()
    单元 = 单元名(平, uin)
    if not 单元:
        raise RuntimeError("认不出的平台/账号：%s / %s" % (平台, uin))
    if 重启:
        停止(平, uin, 安静=True)
    else:
        pid = 当前pid(单元)
        if pid:
            return "已在运行：%s（PID %d，端口 %s）" % (单元, pid, 端口(平, uin))

    os.makedirs(运行目录, exist_ok=True)
    os.makedirs(日志目录, exist_ok=True)
    入口, 工作目录, 参数 = _入口(平, uin)
    if not os.path.isfile(入口):
        raise RuntimeError("找不到协议端入口：%s" % 入口)

    日志路 = _日志路径(单元)
    环境 = dict(os.environ)
    环境["PYTHONUNBUFFERED"] = "1"
    with open(日志路, "ab") as 日志:
        # 脱离会话：Linux 用 start_new_session；Windows 用 DETACHED_PROCESS +
        # CREATE_NEW_PROCESS_GROUP（start_new_session/close_fds 在 Windows Popen 不支持）
        启动参数 = dict(cwd=工作目录, stdin=subprocess.DEVNULL,
                     stdout=日志, stderr=subprocess.STDOUT, env=环境)
        if _是Windows:
            启动参数["creationflags"] = (subprocess.DETACHED_PROCESS
                                         | subprocess.CREATE_NEW_PROCESS_GROUP)
        elif _是Linux:
            启动参数["start_new_session"] = True
            启动参数["close_fds"] = True
        进程 = subprocess.Popen([sys.executable, 入口, *参数], **启动参数)
    try:
        with open(_pid路径(单元), "w", encoding="utf-8") as f:
            f.write(str(进程.pid))
    except OSError:
        pass

    端口号 = 端口(平, uin)
    _等端口(端口号, 进程.pid, 超时=8.0)
    if not 活(进程.pid):
        尾巴 = "\n".join(_日志尾巴(日志路, 10))
        raise RuntimeError("协议端启动后马上退出（%s）\n%s" % (单元, 尾巴 or "日志没内容"))
    词 = "重启" if 重启 else "start"
    if _在听(端口号):
        return "已%s %s（PID %d）| 端口 %s 在听" % (词, 单元, 进程.pid, 端口号)
    return ("已%s %s（PID %d）| 端口 %s 还没开 —— QQ 要等注入后才会开，"
            "注入成功会自动接上" % (词, 单元, 进程.pid, 端口号))


def _进程命令行(进程号):
    if not _是Linux:
        return []
    try:
        with open("/proc/%d/cmdline" % 进程号, "rb") as f:
            return [x.decode("utf-8", "replace") for x in f.read().split(b"\0") if x]
    except OSError:
        return []


def _扫描入口pid(平, uin):
    """pid 文件不在/过期时，按 协议端脚本名 + 账号 在 /proc 里找一次（只认本用户）。

    不比对完整入口路径：源码目录一旦改名（bilibili -> 哔哩哔哩），旧进程 cmdline
    里还是旧路径，按完整路径就扫不到，旧进程继续占着端口，新进程 bind 失败。
    """
    if not _是Linux:
        return []          # Win/macOS 靠 pid 文件认进程，没有 /proc 可扫
    命中 = []
    参数末尾 = str(uin)
    脚本 = ("protocol_side.py", "account_start.py")
    for 名 in os.listdir("/proc"):
        if not 名.isdigit():
            continue
        进程号 = int(名)
        段 = _进程命令行(进程号)
        if 参数末尾 in 段 and any(any(x.endswith(s) for s in 脚本) for x in 段):
            命中.append(进程号)
    return 命中


def _占端口pid(端口号):
    """端口已被 LISTEN 但 pid 文件过期时，按 socket inode 反查占用进程。

    只认命令行里带协议端脚本名的进程，避免误杀同端口上的其它服务。
    """
    if not _是Linux:
        return []          # socket inode 反查是 Linux /proc 专属
    try:
        port = int(端口号)
    except (TypeError, ValueError):
        return []
    inodes = set()
    for 表 in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(表, encoding="utf-8") as f:
                行们 = f.read().splitlines()[1:]
        except OSError:
            continue
        for 行 in 行们:
            列 = 行.split()
            if len(列) < 10 or 列[3] != "0A":  # 0A = LISTEN
                continue
            try:
                if int(列[1].rsplit(":", 1)[1], 16) == port:
                    inodes.add(列[9])
            except (IndexError, ValueError):
                continue
    if not inodes:
        return []
    命中 = []
    for 名 in os.listdir("/proc"):
        if not 名.isdigit():
            continue
        进程号 = int(名)
        目录 = "/proc/%d/fd" % 进程号
        try:
            for fd in os.listdir(目录):
                try:
                    链 = os.readlink(os.path.join(目录, fd))
                except OSError:
                    continue
                if 链.startswith("socket:[") and 链[8:-1] in inodes:
                    段 = _进程命令行(进程号)
                    if any(any(x.endswith(s) for s in ("protocol_side.py", "account_start.py"))
                           for x in 段):
                        命中.append(进程号)
                    break
        except OSError:
            continue
    return 命中


def 停止(平台, uin, 安静=False):
    平 = str(平台 or "").strip()
    uin = str(uin or "").strip()
    单元 = 单元名(平, uin)
    if not 单元:
        raise RuntimeError("认不出的平台/账号：%s / %s" % (平台, uin))
    pid = 当前pid(单元)
    候选 = [pid] if pid else _扫描入口pid(平, uin)
    if not 候选:
        候选 = _占端口pid(端口(平, uin))
    if not 候选:
        for 路 in (_pid路径(单元),):
            try:
                os.unlink(路)
            except OSError:
                pass
        return "%s 本来就没在跑" % 单元
    for 号 in 候选:
        try:
            os.kill(号, signal.SIGTERM)
        except OSError:
            pass
    截止 = time.time() + 5.0
    while time.time() < 截止 and any(活(x) for x in 候选):
        time.sleep(0.2)
    for 号 in 候选:
        if 活(号):
            try:
                os.kill(号, _强杀信号)
            except OSError:
                pass
    try:
        os.unlink(_pid路径(单元))
    except OSError:
        pass
    if not 安静:
        return "已停 %s（PID %s）" % (单元, "、".join(str(x) for x in 候选))
    return "已停 %s" % 单元


def 停止单元(单元):
    """给服务级启停用：`persona-bridge-panel` 或某个 protocol 单元。"""
    单元 = str(单元 or "")
    if 单元 == "persona-bridge-panel":
        pid = 当前pid("persona-bridge-panel")
        if not pid:
            return "persona-bridge-panel 本来就没在跑"
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        截止 = time.time() + 5.0
        while time.time() < 截止 and 活(pid):
            time.sleep(0.2)
        if 活(pid):
            try:
                os.kill(pid, _强杀信号)
            except OSError:
                pass
        try:
            os.unlink(_pid路径("persona-bridge-panel"))
        except OSError:
            pass
        return "已停 persona-bridge-panel（PID %d）" % pid
    # protocol 单元：persona-bridge-<单元前缀>@<uin>
    段 = 单元.split("@", 1)
    if len(段) == 2:
        前缀, uin = 段
        for 名 in 层路径.平台们:
            if 层路径.单元前缀(名) == 前缀:
                return 停止(名, uin)
    return "不认的单元：%s" % 单元


def 日志尾巴(单元, 行数=20):
    名 = str(单元 or "")
    if 名.endswith(".service"):
        名 = 名[:-len(".service")]
    for 候选 in (名, 名.replace("@", "@")):
        for 路 in (_日志路径(候选),):
            行 = _日志尾巴(路, 行数)
            if 行:
                return 行
    if 名 in ("persona-bridge-qq", "protocol", "protocol_side"):
        合并 = []
        try:
            for 项 in sorted(os.listdir(日志目录)):
                if 项.startswith("persona-bridge-qq") and 项.endswith(".log"):
                    for 行 in _日志尾巴(os.path.join(日志目录, 项), 行数):
                        合并.append(行)
        except OSError:
            pass
        return 合并[-int(行数):]
    return []
