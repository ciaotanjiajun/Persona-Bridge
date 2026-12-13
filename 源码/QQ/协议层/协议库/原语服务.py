#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语服务.py —— QQ 协议原语的 Python 实现（A1 彻底派）。

A1：原语服务不再经 Rust，Python 动作层的 `原语.调(名,参数)` 直达本文件，
路由到 Python 协议栈（钩子/协议核心/persistence）+ web 凭据（照抄 web_cred.rs）。
Rust 原语服务.rs 废弃。

动作层实际用到的 22 个原语全部在此实现。协议端.跑 起来后调 `绑定(端)` 注入协议端实例。
"""

import json
import urllib.request
import urllib.parse

import 造
from 解树 import 树

_端 = None            # 协议端实例（跑起来后 绑定）


def 绑定(端):
    global _端
    _端 = 端


def 算令牌(skey):
    """djb2 hash → g_tk/bkn。照抄 web_cred.rs 算令牌。"""
    if not skey:
        return 0
    哈希 = 5381
    for c in skey:
        哈希 = ((哈希 + ((哈希 << 5) & ((1 << 64) - 1)) + ord(c)) & ((1 << 64) - 1))
    return 哈希 & 0x7FFFFFFF


def _取密钥号():
    return 0x102a        # OIDB 取密钥（客户端密钥/域密钥）


def 客户端密钥():
    """客户端密钥 (密钥, 键号)。0x102a_1。"""
    _包 = 造.构造Oidb(_取密钥号(), 1, b"", 1)
    r = _协议核心().发包(_包["cmd"], bytes.fromhex(_包["body_hex"]), 8.0, False)
    业务码, 正文, _ = r
    if 业务码 != 0 or not 正文:
        return None
    根 = 造.解包(正文.hex())
    密钥, 键号 = "", ""
    for f in 根.全部字段():
        if f.get("字段号") == 3 and f.get("类型") == "bytes":
            密钥 = bytes.fromhex(f.get("值") or "").decode("utf-8", "replace")
        elif f.get("字段号") == 2 and f.get("类型") == "varint":
            键号 = str(f.get("值") or "")
    if not 密钥:
        return None
    return [密钥, 键号 or "19"]


def 域密钥(域名):
    """域名 → {域: 钥}。0x102a_0。"""
    体 = 造.字节段(1, 文本=域名)
    _包 = 造.构造Oidb(_取密钥号(), 0, 体, 1)
    表 = {}
    r = _协议核心().发包(_包["cmd"], bytes.fromhex(_包["body_hex"]), 8.0, False)
    业务码, 正文, _ = r
    if 业务码 != 0 or not 正文:
        return 表
    根 = 造.解包(正文.hex())
    for f in 根.全部字段():
        if f.get("字段号") != 1:
            continue
        项 = 造.解包(f.get("值") or "")
        if not 项:
            continue
        域 = 项.取string(1) or ""
        钥 = 项.取string(2) or ""
        if 域 and 钥:
            表.setdefault(域, 钥)
    return 表


def _拼cookie(罐):
    return "; ".join("%s=%s" % (k, v) for k, v in 罐.items())


class _不跟重定向(urllib.request.HTTPRedirectHandler):
    """不自动跟重定向（/jump 逐跳收集 cookie 用）。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def 换cookie罐(域名):
    """换 cookie 罐：客户端密钥(0x102A_1) clientKey → ssl.ptlogin2.qq.com/jump → Set-Cookie 三件套(uin/skey/p_skey)。照 NRM web.ts getCookies。"""
    罐 = {}
    调试 = {}
    号 = _端.取自己账号() if _端 else ""
    密钥 = 客户端密钥()
    if 密钥:
        密钥串, 键号 = 密钥
        url = ("https://ssl.ptlogin2.qq.com/jump?ptlang=1033&clientuin=%s&clientkey=%s"
               "&u1=https%%3AFF%sF%sFinfocenter&keyindex=%s"
               % (号, 密钥串, 域名, 号, 键号))
        try:
            # 不跟重定向，逐跳收集 Set-Cookie（NRM collectCookies 同款：/jump 的 skey/p_skey 常在中间跳 set，
            # 跟到最后一跳会丢中间 cookie，且最终跳 qzone 可能 403）。手动跳最多 5 跳。
            cur = url
            for _hop in range(5):
                req = urllib.request.Request(cur, headers={"Cookie": "p_uin=o%s" % 号, "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36", "Referer": "https://qzone.qq.com/"})
                _op = urllib.request.build_opener(_不跟重定向())
                resp = _op.open(req, timeout=10)
                for k, v in resp.headers.items():
                    if k.lower() == "set-cookie":
                        for 项 in v.split(","):
                            if "=" in 项:
                                kk, _, vv = 项.split(";")[0].partition("=")
                                罐[kk.strip()] = vv.strip()
                loc = resp.headers.get("Location") or resp.headers.get("location")
                if not loc:
                    break
                cur = urllib.parse.urljoin(cur, loc)
            调试["jump"] = "ok"
        except Exception as e:                                        # noqa: BLE001
            调试["jump"] = str(e)
    # 0x102a_0 域密钥的 p_skey 才是「空间认」的凭证（ptlogin2 给的 p_skey 空间不认，判 -4001 请先登录空间）。
    # 优先用它覆盖 —— 12-10 起「发说说失败」根因就是这里用了 ptlogin2 的错 p_skey。
    try:
        表 = 域密钥(域名)
        值 = 表.get(域名)
        if not 值:
            for 域, v in 表.items():
                if 域.endswith(域名) or 域名.endswith(域):
                    值 = v
                    break
        if 值:
            罐["p_skey"] = 值
            调试["p_skey来源"] = "oidb"
    except Exception as e:                                        # noqa: BLE001
        调试["域密钥"] = str(e)
    if "p_skey" not in 罐:
        调试["_原文"] = "p_skey 都没有"
        return None, "", 调试
    if "skey" not in 罐 or 调试.get("p_skey来源") == "oidb":
        罐["skey"] = 罐["p_skey"]
    罐["uin"] = 号
    return 罐, _拼cookie(罐), 调试


def 取网页(址, 体=None, 头=None, 超时=15, 原文=False):
    """网页 CGI 传输。返回 {码, 数据} 或 {码, 原文}。"""
    data = 体.encode() if isinstance(体, str) else 体
    req = urllib.request.Request(址, data=data, headers=头 or {}, method="POST" if data else "GET")
    try:
        resp = urllib.request.urlopen(req, timeout=超时)
        文 = resp.read().decode("utf-8", "replace").strip()
        码 = resp.status
    except Exception as e:                                        # noqa: BLE001
        return {"码": 0, "数据": {"_原文": str(e)}}
    if 原文:
        return {"码": 码, "原文": 文}
    # 剥 _Callback 套子
    for 前缀 in ("_Callback(", "callback(", "frameElement.callback("):
        if 文.startswith(前缀):
            文 = 文[len(前缀):]
            while 文.endswith(")") or 文.endswith(";"):
                文 = 文[:-1]
            文 = 文.strip()
            break
    try:
        return {"码": 码, "数据": json.loads(文)}
    except Exception:                                             # noqa: BLE001
        return {"码": 码, "数据": {"_原文": 文[:300]}}


# ================================================================ 原语分派
def 执行(名, 参):
    """22 个原语分派（对应 Rust 原语服务.rs）。"""
    if _端 is None:
        raise RuntimeError("协议端还没 绑定")
    核 = _协议核心()
    持 = _端.持久
    if 名 == "取自己账号":
        return _端.取自己账号()
    if 名 == "昵称":
        return _端.昵称
    if 名 == "启动时刻":
        return _端.启动时刻()
    if 名 == "消息源":
        return _端.消息源()
    if 名 == "在线设备快照":
        return _端.在线设备快照()
    if 名 == "取uid":
        # 内存映射优先（本次运行收到过消息的人，最快）；查不到回落持久化（sqlite uid表）。
        # 只查内存的问题：uid 是「收到消息时才记」的，重启/换进程后内存空，私聊老用户会 1404
        # 「不知道对方 uid」，但持久化里明明有 —— 2026-12-13 真机踩过（2135498758 在 uid表 却取不到）。
        u = 核.取uid(参.get("uin") or 0)
        if u:
            return u
        if 持:
            u = 持.查uid(参.get("uin") or 0)
            if u:
                # 回填内存，下次直取（省一次 sqlite 查询）
                核.记uid(参.get("uin") or 0, u)
                return u
        return None
    if 名 == "查uid":
        return 持.查uid(参.get("uin") or 0) if 持 else None
    if 名 == "查uin":
        return 持.查uin(参.get("uid") or "") if 持 else None
    if 名 == "存uid":
        核.记uid(参.get("uin") or 0, 参.get("uid") or "")
        if 持:
            持.存uid(参.get("uin") or 0, 参.get("uid") or "")
        return None
    if 名 == "查群名":
        return 持.查群名(参.get("群号") or 0) if 持 else None
    if 名 == "存群名":
        if 持:
            持.存群名(参.get("群号") or 0, 参.get("群名") or "")
        return None
    if 名 == "查消息":
        return 持.查消息(参.get("mid") or 0) if 持 else None
    if 名 == "存请求":
        if 持:
            持.存请求(参.get("flag"), 参.get("kind"), 参.get("sub_type"),
                       参.get("user_id"), 参.get("group_id"), 参.get("comment"), 参.get("时间"))
        return None
    if 名 == "查请求":
        return 持.查请求(参.get("kind"), 参.get("状态"), 参.get("条数")) if 持 else []
    if 名 == "清请求":
        if 持:
            持.清请求(参.get("flag"), 参.get("状态"))
        return None
    if 名 == "查索引":
        return 持.查索引(参.get("mid") or 0) if 持 else None
    if 名 == "最新序号":
        return 持.最新序号(参.get("群号") or 0) if 持 else 0
    if 名 == "拉历史":
        return {"消息": (持.拉历史(参.get("群号"), 参.get("私聊"), 参.get("发送者"),
                                参.get("条数") or 1, 参.get("倒序", True)) if 持 else []),
                "条数": 0}
    if 名 == "持久统计":
        return 持.统计() if 持 else {}
    if 名 == "全部uid":
        表 = [{"uin": a, "uid": b} for a, b in (持.全部uid() if 持 else [])]
        return {"映射": 表, "条数": len(表)}
    if 名 == "算令牌":
        return 算令牌(参.get("skey") or "")
    if 名 == "客户端密钥":
        return 客户端密钥()
    if 名 == "换cookie罐":
        罐, 串, 调试 = 换cookie罐(参.get("域名") or "")
        return {"罐": 罐, "串": 串, "调试": 调试}
    if 名 == "取网页":
        return 取网页(参.get("址") or "", 参.get("体"), 参.get("头") or {},
                     参.get("超时") or 15, bool(参.get("原文")))
    if 名 == "发包":
        r = 核.发包(参.get("cmd") or "", bytes.fromhex(参.get("body_hex") or ""),
                    参.get("超时") or 8.0, bool(参.get("裸")))
        业务码, 正文, 文案 = r
        return {"业务码": 业务码, "正文_hex": 正文.hex(), "文案": 文案}
    if 名 == "发包解析":
        return 核.发包解析(参.get("cmd") or "", bytes.fromhex(参.get("body_hex") or ""),
                          参.get("超时") or 8.0, bool(参.get("裸")))
    # ---- GroupInviteTracker 桥（动作层拿不到 _核，只能走原语）----
    if 名 == "登录态":
        try:
            return (_端.钩.登录态() if (_端 and _端.钩) else {"loggedIn": False})
        except Exception as _e:                        # noqa: BLE001
            return {"loggedIn": False, "错误": str(_e)}
    if 名 == "记邀请卡片":
        群 = int(参.get("群号") or 0)
        序 = int(参.get("seq") or 0)
        _协议核心().记邀请卡片(群, 序)
        try:                                  # 落盘：重启后不丢
            if _端 is not None and _端.持久:
                _端.持久.存邀请卡片(群, 序)
        except Exception:
            pass
        return bool(序)
    if 名 == "取邀请卡片序号":
        群 = int(参.get("群号") or 0)
        try:                                  # 先查落盘（重启后仍有效）
            if _端 is not None and _端.持久:
                序 = _端.持久.取邀请卡片序号(群)
                if 序:
                    return int(序)
        except Exception:
            pass
        序 = _协议核心().取邀请卡片序号(群)
        return int(序) if 序 else 0
    if 名 == "清邀请卡片":
        群 = int(参.get("群号") or 0)
        try:
            if _端 is not None and _端.持久:
                _端.持久.清邀请卡片(群)
        except Exception:
            pass
        return True
    if 名 == "记邀请通知":
        return bool(_协议核心().记邀请通知(int(参.get("群号") or 0), str(参.get("uid") or "")))
    if 名 == "取邀请通知":
        return _协议核心().取邀请通知(int(参.get("群号") or 0), str(参.get("uid") or "")) \
            if hasattr(_协议核心(), "取邀请通知") else None
    raise RuntimeError("不认识的原语：%s" % 名)


def _协议核心():
    from 协议核心 import 协议核心
    if not getattr(_端, "_核", None):
        _端._核 = 协议核心(_端.钩)
    return _端._核
