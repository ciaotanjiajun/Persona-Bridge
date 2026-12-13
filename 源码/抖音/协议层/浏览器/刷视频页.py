#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""刷视频页.py —— 抖音推荐流「刷」和「看」的浏览器层（纯 Python CDP 版）。

替代 刷视频.mjs 的**只读/滚动主干**：看（当前作品）/下一条/自动刷/直播间们/等就绪。
不碰 node/puppeteer。

⚠️ 写操作（点赞/收藏/关注/评论/弹幕/直播弹幕/抽帧）尚未移植——那些是**真实可见动作**，
需要谨慎逐条验证；本文件先覆盖机器人「刷抖音」用的主干（看/翻/列直播间）。

用法（一般由 刷视频.py 调）：
    python3 刷视频页.py --profile <dir> --cookie <json> --看
    python3 刷视频页.py --profile <dir> --cookie <json> --下一条 --次 3
    python3 刷视频页.py --profile <dir> --cookie <json> --自动刷 --条数 5
    python3 刷视频页.py --profile <dir> --cookie <json> --直播间们
输出：一行 JSON。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp                                                        # noqa: E402

COMMON = "device_platform=webapp&aid=6383&channel=channel_pc_web&pc_client_type=1"
推荐页 = "https://www.douyin.com/?recommend=1&from_nav=1"
直播首页 = "https://live.douyin.com/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

# ---------------------------------------------------------------- JS（照 刷视频.mjs 原样搬）
_JS读推荐流 = r"""
(() => {
  const 卡 = document.querySelector('[data-e2e="feed-active-video"]');
  const 标 = 卡 ? 卡.querySelector('video') : null;
  const 大 = [...document.querySelectorAll('video')]
    .filter((v) => v.getBoundingClientRect().width > 200);
  const 在放 = 标 || 大.find((v) => !v.paused) || 大[0] || null;
  const 数 = (s) => { const e = document.querySelector(s); return e ? String(e.innerText || '').replace(/\s+/g, ' ').trim() : ''; };
  return {
    作品id: 卡 ? String(卡.getAttribute('data-e2e-vid') || '') : '',
    作者: 数('[data-e2e="feed-video-nickname"]'),
    文案: 数('[data-e2e="video-desc"]').slice(0, 200),
    评论数: 数('[data-e2e="feed-comment-icon"]'),
    时长: 在放 ? Math.round(在放.duration || 0) : 0,
    进度: 在放 ? Number((在放.currentTime || 0).toFixed(1)) : 0,
    暂停: 在放 ? 在放.paused : null,
    readyState: 在放 ? 在放.readyState : 0,
    有弹幕框: !!document.querySelector('[data-e2e="danmaku-container"] input[placeholder*="弹幕"]'),
    地址: location.href,
  };
})()
"""
_JS视频中心 = r"""
(() => {
  const 卡 = document.querySelector('[data-e2e="feed-active-video"]');
  const v = 卡 ? 卡.querySelector('video') : document.querySelector('video');
  const r = v ? v.getBoundingClientRect() : { x: 400, y: 300, width: 600, height: 400 };
  return { x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) };
})()
"""
_JS就绪 = r"""
(() => {
  const v = [...document.querySelectorAll('video')].some((x) => x.readyState >= 2);
  return v || location.href.includes('live.douyin.com');
})()
"""
_JS直播间列表 = r"""
(() => {
  const 见 = [...document.querySelectorAll('a[href*="live.douyin.com/"]')];
  const 出 = [];
  for (const a of 见) {
    const 路 = String(a.getAttribute('href') || '');
    const m = /live\.douyin\.com\/(\d{4,30})/.exec(路);
    if (!m) continue;
    const 文 = String(a.innerText || '').replace(/\s+/g, ' ').trim();
    if (出.some((x) => x.房间 === m[1])) continue;
    出.push({ 房间: m[1], 卡片文字: 文.slice(0, 80) });
  }
  return JSON.stringify(出);
})()
"""


def _登录校验JS(common):
    return (
        "fetch('/aweme/v1/web/user/profile/self/?" + common + "',{credentials:'include'})"
        ".then(r=>r.json()).then(j=>{const u=(j&&j.user)||{};"
        "return {status_code:j&&j.status_code,uid:String(u.uid||''),昵称:String(u.nickname||'')};})"
        ".catch(()=>({uid:'',昵称:'',错:true}))")


def 起浏览器(资料目录, 地址, cookie文件="", 有头=False, 宽=1440, 高=900):
    """起浏览器 + 注登录态 + 打开地址 + 验登录。返回 (页器, 登录者dict)。"""
    页器 = cdp.浏览器(资料目录=资料目录, headless=not 有头, UA=UA, 宽=宽, 高=高)
    try:
        if cookie文件 and os.path.isfile(cookie文件):
            原 = {}
            try:
                with open(cookie文件, encoding="utf-8") as f:
                    原 = json.load(f) or {}
            except Exception:                                    # noqa: BLE001
                原 = {}
            要 = {k: v for k, v in 原.items() if v}
            if 要:
                页器.导航("https://www.douyin.com/", 到超时=60)
                到点 = int(time.time()) + 30 * 86400
                罐 = []
                for 名, 值 in 要.items():
                    for 域 in (".douyin.com", "www.douyin.com"):
                        罐.append({"name": 名, "value": str(值), "domain": 域, "path": "/",
                                   "secure": True, "httpOnly": True, "sameSite": "Lax", "expires": 到点})
                try:
                    页器.设cookie(罐)
                except Exception:                                # noqa: BLE001
                    pass
        页器.导航(地址, 到超时=60)
        登录者 = 页器.求值(_登录校验JS(COMMON), awaitPromise=True, 到超时=20) or {}
        return 页器, (登录者 if isinstance(登录者, dict) else {})
    except Exception:
        页器.关()
        raise


def 读推荐流(页器):
    try:
        return 页器.求值(_JS读推荐流) or {}
    except Exception:                                            # noqa: BLE001
        return {}


def 等就绪(页器, 秒=20):
    for _ in range(int(秒)):
        try:
            if 页器.求值(_JS就绪):
                return True
        except Exception:                                        # noqa: BLE001
            pass
        页器.等(1)
    return False


def 切下一条(页器):
    """滚轮翻一条；滚轮没翻过去兜底按 ArrowDown。回读作品id 变了算翻过去。"""
    前 = 读推荐流(页器)
    try:
        框 = 页器.求值(_JS视频中心) or {"x": 400, "y": 300}
        页器.移(框["x"], 框["y"])
    except Exception:                                            # noqa: BLE001
        pass
    try:
        页器.命令("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 400, "y": 300,
                                             "deltaX": 0, "deltaY": 1000})
    except Exception:                                            # noqa: BLE001
        pass
    后 = 前
    for _ in range(12):
        页器.等(0.7)
        后 = 读推荐流(页器)
        if 后.get("作品id") and 后.get("作品id") != 前.get("作品id"):
            return {"翻了": True, "前": 前, "后": 后}
    # 兜底：ArrowDown
    try:
        页器.按键("ArrowDown", "ArrowDown", 40)
    except Exception:                                            # noqa: BLE001
        pass
    for _ in range(8):
        页器.等(0.7)
        后 = 读推荐流(页器)
        if 后.get("作品id") and 后.get("作品id") != 前.get("作品id"):
            return {"翻了": True, "前": 前, "后": 后, "靠": "ArrowDown"}
    return {"翻了": False, "前": 前, "后": 后}


# ---------------------------------------------------------------- 模式
def 看(资料, cookie文件="", 有头=False):
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            页器.关()
            return {"ok": False, "没登录": True, "说明": "浏览器里没登录（profile/self 的 uid 空）——先跑扫码登录",
                    "原样": 登录者}
        等就绪(页器, 25)
        页器.等(2.5)
        作品 = 读推荐流(页器)
        状态 = {"ok": bool(作品.get("作品id")), "模式": "看", "登录": 登录者.get("昵称", ""),
                "作品": 作品, "说明": "" if 作品.get("作品id") else "读不到当前作品 id（可能直播预告/广告位）"}
        页器.关()
        return 状态
    except Exception as e:                                        # noqa: BLE001
        页器.关()
        return {"ok": False, "说明": str(e)[:200]}


def _翻(资料, cookie文件, 次, 模式, 有头=False):
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            页器.关()
            return {"ok": False, "没登录": True, "说明": "浏览器里没登录——先跑扫码登录", "原样": 登录者}
        等就绪(页器, 25)
        页器.等(2.5)
        走 = []
        当前 = 读推荐流(页器)
        走.append({**当前, "停留秒": 0})
        for i in range(次):
            翻 = 切下一条(页器)
            if not 翻.get("翻了"):
                页器.关()
                return {"ok": 模式 == "自动刷" and len(走) > 1, "模式": 模式, "登录": 登录者.get("昵称", ""),
                        "翻了": len(走) - 1, "看到的": 走,
                        "说明": "第 %d 次没翻过去（滚轮和↓都试了）——可能到底/被浮层挡住" % (i + 1)}
            走.append({**翻["后"], "停留秒": 0})
            当前 = 翻["后"]
            页器.等(1.2)
        页器.关()
        return {"ok": True, "模式": 模式, "登录": 登录者.get("昵称", ""), "翻了": len(走) - 1, "看到的": 走}
    except Exception as e:                                        # noqa: BLE001
        页器.关()
        return {"ok": False, "说明": str(e)[:200]}


def 下一条(资料, cookie文件="", 次=1, 有头=False):
    return _翻(资料, cookie文件, max(1, min(20, int(次))), "下一条", 有头)


def 自动刷(资料, cookie文件="", 条数=10, 最短秒=5, 最长秒=20, 有头=False):
    """连着刷 N 条：看→随机停→翻，一个会话。这里简化为「翻 N-1 次 + 随机停留」，不算评论。"""
    import random
    条数 = max(1, min(200, int(条数)))
    最短秒 = max(1, float(最短秒))
    最长秒 = max(最短秒, float(最长秒))
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            页器.关()
            return {"ok": False, "没登录": True, "说明": "浏览器里没登录——先跑扫码登录", "原样": 登录者}
        等就绪(页器, 25)
        页器.等(2.5)
        走 = [dict(读推荐流(页器), 停留秒=0)]
        for i in range(max(0, 条数 - 1)):
            停 = 最短秒 + random.random() * max(0, 最长秒 - 最短秒)
            页器.等(停)
            走[-1]["停留秒"] = round(停, 1)
            翻 = 切下一条(页器)
            if not 翻.get("翻了"):
                break
            走.append(dict(翻["后"], 停留秒=0))
            页器.等(1.2)
        if 走:
            停 = 最短秒 + random.random() * max(0, 最长秒 - 最短秒)
            页器.等(停)
            走[-1]["停留秒"] = round(停, 1)
        页器.关()
        return {"ok": True, "模式": "自动刷", "登录": 登录者.get("昵称", ""), "翻了": len(走) - 1, "看到的": 走}
    except Exception as e:                                        # noqa: BLE001
        页器.关()
        return {"ok": False, "说明": str(e)[:200]}


def 直播间们(资料, cookie文件="", 有头=False):
    try:
        页器, 登录者 = 起浏览器(资料, 直播首页, cookie文件, 有头)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        页器.等(6)
        房们 = []
        try:
            房们 = json.loads(页器.求值(_JS直播间列表) or "[]") or []
        except Exception:                                        # noqa: BLE001
            房们 = []
        页器.关()
        return {"ok": len(房们) > 0, "模式": "直播间们", "登录": 登录者.get("昵称", ""),
                "个数": len(房们), "房间们": 房们[:30],
                "说明": "" if 房们 else "直播首页没列出房间（可能没登录/改版）"}
    except Exception as e:                                        # noqa: BLE001
        页器.关()
        return {"ok": False, "说明": str(e)[:200]}


_JS按钮位 = r"""
(() => {
  const 选 = arguments[0];
  return null;
})()
"""
_JS找按钮 = """
(() => {
  const 选 = %s;
  const 见 = [...document.querySelectorAll('[data-e2e="'+选+'"]')]
    .find((e) => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4; });
  if (!见) return null;
  const r = 见.getBoundingClientRect();
  return { x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2),
    态: 见.getAttribute('data-e2e-state') || '' };
})()
"""
_JS互动态 = r"""
(() => {
  const 挑 = (e2e) => {
    const 们 = [...document.querySelectorAll('[data-e2e="'+e2e+'"]')];
    const 见 = 们.find((e) => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4; });
    return 见 ? { 态: 见.getAttribute('data-e2e-state') || '', 文字: String(见.innerText||'').replace(/\s+/g,' ').trim().slice(0,12) } : null;
  };
  return { 赞: 挑('video-player-digg'), 藏: 挑('video-player-collect') };
})()
"""
_JS当前作品 = """
(() => { const c = document.querySelector('[data-e2e="feed-active-video"]');
  return c ? String(c.getAttribute('data-e2e-vid') || '') : ''; })()
"""


def 拟人点击(页器, x, y):
    import random
    抖 = lambda: (random.random() - 0.5) * 6
    try: 页器.移(x + 抖() * 4, y + 抖() * 4, 步=8)
    except Exception: pass                     # noqa: BLE001
    页器.等(0.12 + random.random() * 0.2)
    try:
        页器.命令("Input.dispatchMouseEvent", {"type": "mousePressed", "x": int(x), "y": int(y), "button": "left", "clickCount": 1})
        页器.等(0.07 + random.random() * 0.09)
        页器.命令("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": int(x), "y": int(y), "button": "left", "clickCount": 1})
    except Exception:                        # noqa: BLE001
        pass


def 读互动态(页器):
    try:
        return 页器.求值(_JS互动态) or {}
    except Exception:                        # noqa: BLE001
        return {}


def 打开可互动(页器, 作品id):
    if str(作品id or "").isdigit() and 10 <= len(str(作品id)) <= 30:
        页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
    else:
        页器.导航(推荐页, 到超时=60)
    等就绪(页器, 20)
    页器.等(3)
    try:
        卡 = 页器.求值(_JS当前作品) or ""
    except Exception:                        # noqa: BLE001
        卡 = ""
    return {"作品id": 卡, "和预期一致": (not 作品id) or 卡 == str(作品id)}


def 点互动(页器, 哪个, 想开):
    """点赞/收藏。用 Network 回执核 status_code + is_digg/action。"""
    是赞 = 哪个 == "赞"
    按钮 = "video-player-digg" if 是赞 else "video-player-collect"
    接口 = "/commit/item/digg/" if 是赞 else "/aweme/collect/"
    想 = 1 if 想开 else 0
    页器.抓网络()
    结果 = {"ok": False, "说明": "没点到"}
    for 次 in range(1, 4):
        try:
            位 = 页器.求值(_JS找按钮 % json.dumps(按钮))
        except Exception:                    # noqa: BLE001
            位 = None
        if not 位:
            结果 = {"ok": False, "说明": "页面上没有可点的「%s」按钮" % 哪个}
            break
        页器.取事件()
        拟人点击(页器, 位["x"], 位["y"])
        # 等回执：反复泵（发轻量命令 drain 事件）最多 10×0.7s
        请求体, 回执 = "", None
        for _ in range(10):
            页器.等(0.7)
            evs = 页器.泵()
            for e in evs:
                m = e.get("method"); p2 = e.get("params") or {}
                if m == "Network.requestWillBeSent":
                    u = ((p2.get("request") or {}).get("url") or "")
                    if 接口 in u:
                        请求体 = (p2.get("request") or {}).get("postData") or ""
                elif m == "Network.responseReceived":
                    u = ((p2.get("response") or {}).get("url") or "")
                    if 接口 in u:
                        body = 页器.响应体(p2.get("requestId") or "")
                        try:
                            回执 = json.loads(body) if body else {"_空": True}
                        except Exception:    # noqa: BLE001
                            回执 = {"_解析失败": True}
            if 回执 is not None:
                break
        页器.取事件()
        if 回执 is None:
            结果 = {"ok": False, "第几次": 次, "说明": "第 %d 次点击没发出请求（先点是聚焦），再点一次" % 次}
            页器.等(0.6)
            continue
        码 = 回执.get("status_code", 回执.get("statusCode"))
        if 码 is not None and int(码) != 0:
            结果 = {"ok": False, "第几次": 次, "回执": 回执, "说明": "接口回了 status_code=%s" % 码}
            break
        import re
        m2 = re.search(r"(?:^|&)(?:type|action)=(\d)", 请求体)
        发了值 = int(m2.group(1)) if m2 else None
        try:
            态 = 页器.求值(_JS找按钮 % json.dumps(按钮)) or {}
        except Exception:                    # noqa: BLE001
            态 = {}
        if 是赞:
            成了 = (回执.get("is_digg") is not None and int(回执["is_digg"]) == 想)
        else:
            成了 = (发了值 == 想)
        if 成了:
            结果 = {"ok": True, "第几次": 次, "发了": 发了值, "状态": (态 or {}).get("态", ""),
                    "回执": 回执, "说明": ("已" if 想 else "已取消") + 哪个}
            break
        结果 = {"ok": False, "第几次": 次, "发了": 发了值, "状态": (态 or {}).get("态", ""), "回执": 回执,
                "说明": ("网页端取消不了赞：按钮只发 type=1（连点也不切）" if (是赞 and 想 == 0 and 发了值 == 1)
                       else "这次发的是 %s，不是想要的动作，再点一次" % 发了值)}
        if 是赞 and 想 == 0 and 发了值 == 1:
            break
        页器.等(1)
    return 结果


def 互动(资料, 哪个, 想开, 作品id="", cookie文件="", 有头=False):
    中文 = {"点赞": ("赞", True), "取消赞": ("赞", False), "收藏": ("藏", True), "取消收藏": ("藏", False)}[哪个]
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头, 高=2400)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            页器.关()
            return {"ok": False, "没登录": True, "说明": "浏览器里没登录——先跑扫码登录", "原样": 登录者}
        落 = 打开可互动(页器, 作品id)
        if 作品id and not 落["和预期一致"]:
            页器.关()
            return {"ok": False, "说明": "打开的不是指定作品（当前 %s）" % (落.get("作品id") or "空"), "想要": 作品id}
        答 = 点互动(页器, 中文[0], 中文[1])
        态 = 读互动态(页器)
        页器.关()
        return {**答, "登录": 登录者.get("昵称", ""), "作品id": 落.get("作品id"), "现在": 态}
    except Exception as e:                                        # noqa: BLE001
        页器.关()
        return {"ok": False, "说明": str(e)[:200]}


_JS视频基本 = r"""
(() => {
  const v = [...document.querySelectorAll('video')]
    .filter((x) => x.getBoundingClientRect().width > 200)
    .sort((a, b) => b.getBoundingClientRect().width - a.getBoundingClientRect().width)[0];
  const 数 = (s) => { const e = document.querySelector(s); return e ? String(e.innerText || '').replace(/\s+/g, ' ').trim() : ''; };
  if (!v) return null;
  const r = v.getBoundingClientRect();
  return { 时长: Number(v.duration || 0), 宽: Math.round(r.width), 高: Math.round(r.height),
    x: Math.round(r.x), y: Math.round(r.y),
    作者: 数('[data-e2e="video-player-nickname"]') || 数('[data-e2e="feed-video-nickname"]'),
    文案: 数('[data-e2e="video-desc"]').slice(0, 300) };
})()
"""


def _跳帧JS(t):
    return (
        "(async (t) => {"
        "const v=[...document.querySelectorAll('video')].filter((x)=>x.getBoundingClientRect().width>200)"
        ".sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];"
        "if(!v)return;v.pause();"
        "await new Promise((r)=>{let done=false;const 收=()=>{if(!done){done=true;r();}};"
        "v.addEventListener('seeked',收,{once:true});v.currentTime=t;setTimeout(收,2500);});"
        "await new Promise((r)=>requestAnimationFrame(()=>requestAnimationFrame(r)));"
        "})(%s)" % json.dumps(t))


def 抽帧(资料, 作品id, cookie文件="", 帧张数=4, 质量=70, 帧目录="/tmp", 有头=False):
    """把一条作品采样成几张画面（看懂视频）。只读截图，安全。"""
    帧张数 = max(2, min(8, int(帧张数)))
    质量 = max(40, min(90, int(质量)))
    出 = {"ok": False, "作品id": 作品id, "帧们": []}
    if not str(作品id or "").isdigit() or not (10 <= len(str(作品id)) <= 30):
        return {**出, "说明": "缺 --作品（作品 id，一串数字）"}
    try:
        页器 = cdp.浏览器(资料目录=资料, headless=not 有头, UA=UA)
    except Exception as e:                                        # noqa: BLE001
        return {**出, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
        页器.等(7)
        基本 = 页器.求值(_JS视频基本)
        if not 基本:
            raise RuntimeError("页面上没有可截的视频元素（图文/直播/广告位？）")
        出["作者"] = 基本.get("作者")
        出["文案"] = 基本.get("文案")
        出["时长"] = round(float(基本.get("时长") or 0))
        if not (float(基本.get("时长") or 0) >= 1):
            raise RuntimeError("读不到视频时长（%s）" % 基本.get("时长"))
        边 = {"x": 基本["x"], "y": 基本["y"],
              "width": max(80, 基本["宽"] - 90), "height": max(80, 基本["高"] - 110)}
        出["裁剪"] = 边
        for i in range(帧张数):
            秒 = round(float(基本["时长"]) * (0.08 + 0.84 * (i / max(1, 帧张数 - 1))) * 10) / 10
            try:
                页器.求值(_跳帧JS(秒), awaitPromise=True, 到超时=10)
            except Exception:                                    # noqa: BLE001
                pass
            页器.等(0.35)
            路 = os.path.join(帧目录, "抖音帧_%s_%d.jpg" % (作品id, i + 1))
            页器.截屏(路, 类型="jpeg", 质量=质量, 裁剪=边)
            出["帧们"].append({"路": 路, "秒": 秒, "宽": 边["width"], "高": 边["height"]})
        出["ok"] = len(出["帧们"]) > 0
        出["说明"] = "抽了 %d 帧" % len(出["帧们"])
    except Exception as e:                                        # noqa: BLE001
        出["说明"] = str(e)[:200]
    finally:
        页器.关()
    return 出


_JS要人验证 = r"""
(() => {
  const 文 = String(document.body.innerText || '');
  const 命中 = /接收短信验证码|为确保是本人操作|请输入验证码|安全验证|拖动滑块|请完成下方验证|使用原设备扫码/.test(文);
  const 框 = !!document.querySelector('#captcha_container,[id^="captcha_container"],[data-e2e="captcha-container"],[class*="second_verification"],[class*="secondVerification"]');
  return { 要: 命中 || 框 };
})()
"""
_JS有编辑器 = r"""
(() => !![...document.querySelectorAll('.public-DraftEditor-content')]
  .find((e) => { const r = e.getBoundingClientRect(); return r.width > 80 && r.height > 5; }))()
"""


def 要人验证(页器):
    try:
        return bool((页器.求值(_JS要人验证) or {}).get("要"))
    except Exception:                                             # noqa: BLE001
        return False


def 打开评论面板(页器):
    """先点评论图标把评论面板/输入区展开（modal/推荐流默认不展开，输入框和列表都不在DOM里）。"""
    try:
        if int(页器.求值("document.querySelectorAll('[data-e2e=\"comment-list\"]').length") or 0) > 0:
            return True
    except Exception:                                             # noqa: BLE001
        pass
    _JS = r"""
    (() => {
      const e = [...document.querySelectorAll('[data-e2e="feed-comment-icon"],[data-e2e="video-player-comment"]')]
        .find((x) => { const r = x.getBoundingClientRect(); return r.width > 4 && r.height > 4; });
      if (!e) return null;
      const r = e.getBoundingClientRect();
      return { x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2) };
    })()
    """
    for _ in range(3):
        位 = None
        try:
            位 = 页器.求值(_JS)
        except Exception:                                         # noqa: BLE001
            pass
        if not 位:
            break
        拟人点击(页器, 位["x"], 位["y"])
        for _ in range(10):
            页器.等(0.8)
            try:
                if int(页器.求值("document.querySelectorAll('[data-e2e=\"comment-list\"]').length") or 0) > 0:
                    return True
            except Exception:                                     # noqa: BLE001
                pass
    return False


def 打开发评论框(页器):
    """点开评论输入框（Draft.js：容器在、编辑器没挂上时点它才长出来）。"""
    try:
        if 页器.求值(_JS有编辑器):
            return {"开了": True}
    except Exception:                                             # noqa: BLE001
        pass
    页器.求值(
        "(() => { const 容 = document.querySelector('.comment-input-inner-container, "
        ".comment-input-container, [data-e2e=\"comment-input\"]'); "
        "if (容 && 容.scrollIntoView) 容.scrollIntoView({block:'center'}); return true; })()")
    页器.等(0.6)
    _JS位 = r"""
    (() => {
      const 容 = document.querySelector('.comment-input-inner-container, .comment-input-container, [data-e2e="comment-input"]');
      if (容) { const r = 容.getBoundingClientRect();
        if (r.width > 100 && r.height > 10) return { x: Math.round(r.x + Math.min(60, r.width/3)), y: Math.round(r.y + r.height/2) }; }
      const 提 = [...document.querySelectorAll('div,span,p')]
        .filter((e) => !e.childElementCount && /留下你的精彩评论|善语结善缘|说点什么/.test(String(e.textContent||'')))[0];
      if (!提) return null;
      const r = 提.getBoundingClientRect();
      if (r.width < 20 || r.height < 5) return null;
      return { x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2) };
    })()
    """
    for 轮 in range(4):
        try:
            位 = 页器.求值(_JS位)
        except Exception:                                         # noqa: BLE001
            位 = None
        if 位:
            拟人点击(页器, 位["x"], 位["y"])
            页器.等(1.2)
        for _ in range(8):
            try:
                if 页器.求值(_JS有编辑器):
                    return {"开了": True, "第几轮": 轮}
            except Exception:                                     # noqa: BLE001
                pass
            页器.等(0.8)
    return {"开了": False}


def 发评论(页器, 话):
    """发视频评论。发送键=输入行右侧 jfGCpJo0 图标；回读=编辑器空+列表出现这句。"""
    开 = 打开发评论框(页器)
    if not 开.get("开了"):
        return {"ok": False, "说明": "评论输入框点不开（改版/没登录/风控）"}
    位 = 页器.求值(
        "(() => { const e = [...document.querySelectorAll('.public-DraftEditor-content')]"
        ".filter((x) => { const r = x.getBoundingClientRect(); return r.width > 80 && r.height > 5; }).pop();"
        "if (!e) return null; e.setAttribute('data-评用框','1');"
        "const r = e.getBoundingClientRect(); return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) }; })()")
    if not 位:
        return {"ok": False, "说明": "看不到评论编辑器（尺寸为0）"}
    旧 = 页器.求值(
        "(() => { const e = document.querySelector('[data-评用框=\"1\"]');"
        "return String((e&&(e.innerText||e.textContent))||'').replace(/[\\u200b\\s]/g,''); })()") or ""
    if 旧:
        return {"ok": False, "说明": "评论框里有草稿（%s），保留没动" % str(旧)[:20]}
    拟人点击(页器, 位["x"], 位["y"])
    页器.等(0.4)
    段们 = str(话).split("\n")
    for i, 段 in enumerate(段们):
        if i:
            try:
                页器.命令("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Shift", "code": "ShiftLeft", "modifiers": 8})
                页器.回车()
                页器.命令("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Shift", "code": "ShiftLeft"})
            except Exception:                                     # noqa: BLE001
                pass
            页器.等(0.15)
        if 段:
            页器.打字(段)
    页器.等(0.9)
    进了 = 页器.求值(
        "(() => { const e = document.querySelector('[data-评用框=\"1\"]');"
        "return String((e&&(e.innerText||e.textContent))||'').replace(/[\\u200b]/g,'').trim(); })()") or ""
    if not 进了:
        return {"ok": False, "发出": False, "说明": "字没进评论框（可能被风控拦了）"}
    _JS发送 = r"""
    (() => {
      const 在框 = [...document.querySelectorAll('.comment-input-inner-container .jfGCpJo0')]
        .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 8 && r.height > 8; });
      const 候选 = 在框.length ? 在框 : [...document.querySelectorAll('.jfGCpJo0')]
        .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 8 && r.height > 8; });
      if (!候选.length) return null;
      const 选 = 候选[候选.length-1]; 选.setAttribute('data-评发送','1');
      const r = 选.getBoundingClientRect(); return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) };
    })()
    """
    钮 = None
    for _ in range(8):
        钮 = 页器.求值(_JS发送)
        if 钮:
            break
        页器.等(0.7)
    if not 钮:
        return {"ok": False, "发出": False, "说明": "找不到评论发送键（jfGCpJo0 没出现），字留框里没乱点"}
    拟人点击(页器, 钮["x"], 钮["y"])
    要 = " ".join(str(话).split())
    _JS查 = r"""
    ((t) => { const 编 = document.querySelector('[data-评用框="1"]');
      const 剩 = String((编&&(编.innerText||编.textContent))||'').replace(/[\u200b\s]/g,'').length;
      const 列 = document.querySelector('[data-e2e="comment-list"]');
      const 行们 = 列 ? [...列.querySelectorAll('[data-e2e="comment-item"]')].map((e)=>String(e.innerText||'').replace(/\s+/g,' ').trim()) : [];
      const 在列表 = 行们.some((x)=>x.includes(t));
      const 在页面 = !剩 && [...document.querySelectorAll('*')].some((e)=>!e.childElementCount && String(e.textContent||'').trim()===t);
      return { 剩, 在列表, 在页面, 条数: 行们.length }; })( DESCRIBE )
    """
    _JS查 = _JS查.replace("DESCRIBE", json.dumps(要))
    状 = {}
    for _ in range(15):
        try:
            状 = 页器.求值(_JS查) or {}
        except Exception:                                         # noqa: BLE001
            状 = {}
        if 状.get("在列表") or 状.get("在页面"):
            break
        页器.等(1)
    成了 = bool(状.get("在列表") or 状.get("在页面")) and 状.get("剩") == 0
    需验 = 要人验证(页器) if not 成了 else False
    return {"ok": 成了, "发出": 成了, "回读": bool(状.get("在列表") or 状.get("在页面")),
            "要人验证": 需验, "输入框剩余": 状.get("剩"), "列表条数": 状.get("条数"),
            "说明": ("评论列表回读到（输入框也空了）" if 成了 else
                     ("抖音要二次验证，这条没发出去（得 --有头 人工验一次）" if 需验 else
                      ("字还在框里没发出" if (状.get("剩") or 0) > 0 else "输入框空但列表没回读到，结果不明")))}


def 删评论(页器, 话):
    """删自己发的一条评论（按文字找，滚动最多60屏）。回读=列表里没了。"""
    要 = " ".join(str(话).split())
    _JS有行 = r"""
    ((t) => [...document.querySelectorAll('[data-e2e="comment-item"]')].some((e)=>String(e.innerText||'').includes(t)))( DESCRIBE )
    """.replace("DESCRIBE", json.dumps(要))
    for _ in range(20):
        条 = 页器.求值("document.querySelectorAll('[data-e2e=\"comment-item\"]').length") or 0
        if int(条) >= 3:
            break
        页器.等(1)
    轮 = 0
    for 轮 in range(60):
        if 页器.求值(_JS有行):
            break
        区 = 页器.求值(
            "(() => { const 列 = document.querySelector('[data-e2e=\"comment-list\"]');"
            "const r = 列 ? 列.getBoundingClientRect() : null; if (!r||r.width<50) return null;"
            "return { x: Math.round(r.x+Math.min(200,r.width/2)), y: Math.round(Math.min(innerHeight-60, Math.max(60, r.y+40))) }; })()")
        if 区:
            页器.移(区["x"], 区["y"])
        页器.命令("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": (区 or {}).get("x", 400),
                                            "y": (区 or {}).get("y", 800), "deltaX": 0, "deltaY": 1200})
        页器.等(1.4)
    if not 页器.求值(_JS有行):
        return {"ok": False, "删了": False, "滚了几轮": 轮,
                "说明": "滚了 %d 屏没找到这句（可能已删/不在这个评论区）" % 轮}
    页器.求值(
        r"""((t) => { const 行 = [...document.querySelectorAll('[data-e2e="comment-item"]')]
        .find((e)=>String(e.innerText||'').includes(t)); if(行){行.setAttribute('data-我行','1');行.scrollIntoView({block:'center'});} return true; })( DESCRIBE )""".replace("DESCRIBE", json.dumps(要)))
    页器.等(1)
    位 = 页器.求值(
        "(() => { const 行 = document.querySelector('[data-我行=\"1\"]'); if(!行) return null;"
        "const r = 行.getBoundingClientRect(); return { x: Math.round(r.right-30), y: Math.round(r.top+15) }; })()")
    if not 位:
        return {"ok": False, "删了": False, "说明": "这条评论又找不到了（页面重渲染）"}
    页器.移(位["x"], 位["y"])
    页器.等(1.2)
    更多 = 页器.求值(
        "(() => { const 行 = document.querySelector('[data-我行=\"1\"]'); if(!行) return null;"
        "const 候 = [...行.querySelectorAll('[data-e2e=\"video-comment-more\"], .d1ZggioA')]"
        ".filter((e)=>{const r=e.getBoundingClientRect();return r.width>4&&r.height>4;});"
        "if(!候.length) return null; const 选=候[候.length-1]; 选.setAttribute('data-我更多','1');"
        "const r=选.getBoundingClientRect(); return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) }; })()")
    if not 更多:
        return {"ok": False, "删了": False, "说明": "这条评论上没有 ··· 入口（可能不是自己的）"}
    拟人点击(页器, 更多["x"], 更多["y"])
    页器.等(1.5)
    删 = 页器.求值(
        "(() => { const 候 = [...document.querySelectorAll('div,span,li,button')]"
        ".filter((e)=>!e.childElementCount && /^(删除|删除评论)$/.test(String(e.textContent||'').trim()))"
        ".map((e)=>({e,r:e.getBoundingClientRect()})).filter((x)=>x.r.width>8&&x.r.height>8);"
        "if(!候.length) return null; const r=候[0].r; return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) }; })()")
    if not 删:
        return {"ok": False, "删了": False, "说明": "··· 点开了但没有「删除」（不是自己的评论？）"}
    拟人点击(页器, 删["x"], 删["y"])
    页器.等(1.2)
    确认 = 页器.求值(
        "(() => { const 候 = [...document.querySelectorAll('button,div,span')]"
        ".filter((e)=>/^(确定|确认|删除)$/.test(String(e.textContent||'').trim()))"
        ".map((e)=>({e,r:e.getBoundingClientRect()})).filter((x)=>x.r.width>20&&x.r.width<200&&x.r.height>15);"
        "if(!候.length) return null; 候.sort((a,b)=>Math.abs(a.r.y-innerHeight/2)-Math.abs(b.r.y-innerHeight/2));"
        "const r=候[0].r; return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) }; })()")
    if 确认:
        拟人点击(页器, 确认["x"], 确认["y"])
        页器.等(1.2)
    没了 = False
    for _ in range(10):
        页器.等(1)
        没了 = not bool(页器.求值(_JS有行))
        if 没了:
            break
    return {"ok": 没了, "删了": 没了, "滚了几轮": 轮,
            "说明": "列表里已没这句（删掉了）" if 没了 else "点了删除但列表还看得见，结果不明"}


def _评论_打开(资料, 作品id, cookie文件, 有头):
    页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头, 高=2400)
    if not 登录者.get("uid"):
        return 页器, {"没登录": True, "说明": "没登录——先扫码登录"}
    if str(作品id or "").isdigit() and 10 <= len(str(作品id)) <= 30:
        页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
    else:
        页器.导航(推荐页, 到超时=60)
    等就绪(页器, 20)
    页器.等(3)
    打开评论面板(页器)
    页器.等(1)
    return 页器, None


def 评论(资料, 作品id, 话, cookie文件="", 有头=False):
    try:
        页器, 错 = _评论_打开(资料, 作品id, cookie文件, 有头)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if 错:
            return {**错, "ok": False}
        答 = 发评论(页器, 话)
        return 答
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


def 删评论动作(资料, 作品id, 话, cookie文件="", 有头=False):
    try:
        页器, 错 = _评论_打开(资料, 作品id, cookie文件, 有头)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if 错:
            return {**错, "ok": False}
        return 删评论(页器, 话)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


_JS找作者sec = r"""
(() => {
  const 见 = [...document.querySelectorAll('a[href]')].map((a) => a.getAttribute('href') || '');
  for (const h of 见) { const m = /\/user\/(MS4w[A-Za-z0-9_-]{20,})/.exec(h); if (m) return m[1]; }
  return '';
})()
"""


def 找作者sec(页器):
    try:
        return 页器.求值(_JS找作者sec) or ""
    except Exception:                                             # noqa: BLE001
        return ""


def 点关注(页器, 想关注):
    """关注/取关。用 Network 回执核 follow_status + 刷新看按钮落地。只认用户主页 button.semi-button。"""
    页器.抓网络()
    记 = {"回执": None}

    def 读按钮():
        return 页器.求值(r"""
        (() => {
          const 钮 = [...document.querySelectorAll('button.semi-button')]
            .filter((e) => /^(关注|已关注|互相关注|回关)$/.test(String(e.textContent||'').trim()))
            .map((e) => { const r = e.getBoundingClientRect(); return { e, r }; })
            .filter((x) => x.r.width > 30 && x.r.height > 12);
          if (!钮.length) return null;
          const r = 钮[0].r;
          return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2), 文字: String(钮[0].e.textContent||'').trim() };
        })()
        """)

    前 = 读按钮()
    for _ in range(12):
        页器.等(1)
        再 = 读按钮()
        if 再 and 前 and 再.get("文字") == 前.get("文字"):
            前 = 再
            break
        前 = 再 or 前
    if not 前:
        return {"ok": False, "说明": "页面上没有「关注」按钮（不在用户主页/没登录/改版）"}
    已 = bool(__import__("re").search(r"^(已关注|互相关注|回关)$", 前.get("文字") or ""))
    if 已 == bool(想关注) and 已:
        return {"ok": True, "之前": 前.get("文字"), "说明": "本来就关注着，没动"}
    if not 想关注 and not 已:
        return {"ok": True, "之前": 前.get("文字"), "说明": "本来就没关注，没动"}

    页器.取事件()
    拟人点击(页器, 前["x"], 前["y"])
    页器.等(1.2)
    确认 = 页器.求值(r"""
    (() => {
      const 候 = [...document.querySelectorAll('button,div,span')]
        .filter((e) => /^(取消关注|不再关注|确定|确认)$/.test(String(e.textContent||'').trim()))
        .map((e) => ({ e, r: e.getBoundingClientRect() }))
        .filter((x) => x.r.width > 20 && x.r.width < 200 && x.r.height > 12);
      if (!候.length) return null;
      const r = 候[0].r; return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) };
    })()
    """)
    if 确认:
        拟人点击(页器, 确认["x"], 确认["y"])
        页器.等(1.2)

    回执 = None
    for _ in range(12):
        页器.等(0.7)
        for e in 页器.泵():
            if e.get("method") == "Network.responseReceived":
                p = e.get("params") or {}
                u = ((p.get("response") or {}).get("url") or "")
                if "/commit/follow/user/" in u:
                    body = 页器.响应体(p.get("requestId") or "")
                    try:
                        回执 = __import__("json").loads(body) if body else {"_空": True}
                    except Exception:                             # noqa: BLE001
                        回执 = {"_解析失败": True}
        if 回执 is not None:
            break
    页器.取事件()
    后 = 读按钮()
    后文字 = (后 or {}).get("文字", "")
    if 回执 is None:
        return {"ok": False, "之前": 前.get("文字"), "之后": 后文字, "说明": "点了但没有 follow 接口回执（可能被浮层挡住）"}
    状态码 = 回执.get("status_code", 回执.get("statusCode"))
    成了 = (状态码 is not None and int(状态码) == 0 and int(回执.get("follow_status", -1)) == (1 if 想关注 else 0))
    if 成了:
        页器.导航(页器.求值("location.href") or "", 到超时=60)
        页器.等(10)
        刷后 = 读按钮() or {}
        刷后文字 = 刷后.get("文字", "")
        落地 = (bool(__import__("re").search(r"^(已关注|互相关注|回关)$", 刷后文字)) == bool(想关注))
        if not 落地:
            return {"ok": False, "之前": 前.get("文字"), "之后": 后文字, "刷新后": 刷后文字, "回执": 回执, "落地": False,
                    "说明": "接口回了 follow_status=%s、按钮也变了，但刷新后又回到「%s」——抖音收下没落地（静默风控）"
                    % (回执.get("follow_status"), 刷后文字)}
    return {"ok": 成了, "之前": 前.get("文字"), "之后": 后文字, "回执": 回执,
            "说明": ("关注上了（follow_status=1）" if (成了 and 想关注) else
                     "取关好了（follow_status=0）" if 成了 else
                     "接口回执不对（status_code=%s follow_status=%s）" % (状态码, 回执.get("follow_status")))}


def 关注动作(资料, 作品id="", 用户sec="", 想关注=True, cookie文件="", 有头=False):
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头, 高=2400)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            return {"ok": False, "没登录": True, "说明": "没登录——先扫码登录"}
        sec = 用户sec
        if not sec and 作品id:
            页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
            等就绪(页器, 20)
            页器.等(3)
            sec = 找作者sec(页器)
        if not sec:
            return {"ok": False, "说明": "没给出 --用户 sec_uid，也没从作品页找到作者（要 --用户 或 --作品）"}
        页器.导航("https://www.douyin.com/user/" + str(sec), 到超时=60)
        等就绪(页器, 20)
        页器.等(4)
        答 = 点关注(页器, 想关注)
        return {**答, "sec_uid": sec, "登录": 登录者.get("昵称", "")}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


def 发视频弹幕(页器, 话):
    """视频弹幕：danmaku-container 输入框 + 「发送」叶子按钮。回读靠弹幕层飘过的文字（弱）。"""
    位 = 页器.求值(r"""
    (() => {
      const 输们 = [...document.querySelectorAll('[data-e2e="danmaku-container"] input, [data-e2e="danmaku-container"] [contenteditable="true"]')]
        .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 40 && r.height > 8; });
      const 输 = 输们.find((e) => /弹幕/.test(String(e.getAttribute('placeholder')||e.getAttribute('data-placeholder')||''))) || 输们[0];
      if (!输) return null;
      输.setAttribute('data-弹用框','1');
      const r = 输.getBoundingClientRect();
      return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) };
    })()
    """)
    if not 位:
        return {"ok": False, "说明": "这个页面没有弹幕输入框（推荐流/作品页才有；直播间走直播弹幕）"}
    拟人点击(页器, 位["x"], 位["y"])
    页器.等(0.4)
    页器.打字(str(话).replace("\n", " "))
    页器.等(0.6)
    进了 = 页器.求值(r"""(() => { const e=document.querySelector('[data-弹用框="1"]'); return e?String(e.value!==undefined?e.value:e.innerText||''):''; })()""") or ""
    if not str(进了).strip():
        return {"ok": False, "发出": False, "说明": "字没进弹幕框（可能被风控拦了）"}
    钮 = 页器.求值(r"""
    (() => {
      const 容 = document.querySelector('[data-e2e="danmaku-container"]');
      if (!容) return null;
      const 钮们 = [...容.querySelectorAll('div,button,span')]
        .filter((e) => /^发送$/.test(String(e.textContent||'').trim()))
        .map((e) => ({ e, r: e.getBoundingClientRect() }))
        .filter((x) => x.r.width > 20 && x.r.width < 160 && x.r.height > 10)
        .sort((a,b) => (a.e.childElementCount - b.e.childElementCount) || (a.r.width - b.r.width));
      if (!钮们.length) return null;
      const r = 钮们[0].r; return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) };
    })()
    """)
    if 钮:
        拟人点击(页器, 钮["x"], 钮["y"])
    else:
        页器.回车()
    页器.等(1.2)
    还在 = 页器.求值(r"""(() => { const e=document.querySelector('[data-弹用框="1"]'); return String(e?(e.value!==undefined?e.value:e.innerText||''):'').trim().length>0; })()""")
    if 还在 and 钮:
        拟人点击(页器, 钮["x"], 钮["y"])
    要 = " ".join(str(话).split())
    _JS读到 = r"""((t) => { const 框=document.querySelector('[data-弹用框="1"]'); return [...document.querySelectorAll('*')].some((e)=>{ if(e.childElementCount) return false; if(框&&(e===框||框.contains(e))) return false; return String(e.textContent||'').replace(/\s+/g,' ').trim()===t; }); })( DESCRIBE )""".replace("DESCRIBE", __import__("json").dumps(" ".join(str(话).split())))
    读到 = False
    for _ in range(10):
        页器.等(1)
        读到 = bool(页器.求值(_JS读到))
        if 读到:
            break
    空 = 页器.求值(r"""(() => { const e=document.querySelector('[data-弹用框="1"]'); const v=e?String(e.value!==undefined?e.value:e.innerText||''):''; return v.replace(/[\u200b\s]/g,'').length; })()""")
    验 = (not 读到) and 要人验证(页器)
    return {"ok": 读到, "发出": 读到, "回读": 读到, "输入框剩余": 空, "要人验证": 验,
            "说明": ("弹幕层回读到了" if 读到 else
                     ("抖音要二次验证，弹幕没发出去" if 验 else
                      ("输入框已清空但弹幕层没回读到（弹幕飘走了）结果不明" if 空 == 0 else "字还在框里没发出去")))}


def 弹幕动作(资料, 作品id="", 话="", cookie文件="", 有头=False):
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头, 高=2400)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            return {"ok": False, "没登录": True, "说明": "没登录——先扫码登录"}
        if str(作品id or "").isdigit() and 10 <= len(str(作品id)) <= 30:
            页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
        else:
            页器.导航(推荐页, 到超时=60)
        等就绪(页器, 20)
        页器.等(3)
        return {**发视频弹幕(页器, 话), "登录": 登录者.get("昵称", "")}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


_JS读直播 = r"""
(() => {
  const 列 = document.querySelector('.webcast-chatroom___list');
  const 行们 = 列 ? [...列.querySelectorAll('.webcast-chatroom___item')] : [];
  const 输 = [...document.querySelectorAll('div.zone-container[contenteditable="true"], [contenteditable="true"]')]
    .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 60; })
    .map((e) => ({ e, r: e.getBoundingClientRect() }))[0];
  return {
    房主: String((document.querySelector('[data-e2e="live-room-nickname"]')||{}).innerText || '').trim(),
    聊天行数: 行们.length,
    头几行: 行们.slice(-5).map((e) => String(e.innerText||'').replace(/\s+/g,' ').trim()).filter(Boolean),
    有输入框: !!输,
    输入框位: 输 ? { x: Math.round(输.r.x+输.r.width/2), y: Math.round(输.r.y+输.r.height/2) } : null,
  };
})()
"""


def 读直播(页器):
    try:
        return 页器.求值(_JS读直播) or {}
    except Exception:                                             # noqa: BLE001
        return {}


def 直播弹幕动作(资料, 房间, 话, cookie文件="", 有头=False):
    try:
        页器, 登录者 = 起浏览器(资料, "https://live.douyin.com/" + str(房间), cookie文件, 有头, 高=2400)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            return {"ok": False, "没登录": True, "说明": "没登录——先扫码登录"}
        状 = 读直播(页器)
        for _ in range(30):
            if 状.get("有输入框"):
                break
            页器.等(1)
            状 = 读直播(页器)
        if not 状.get("有输入框"):
            return {"ok": False, "说明": "直播间没有弹幕输入框（没登录/未开播/改版）"}
        拟人点击(页器, 状["输入框位"]["x"], 状["输入框位"]["y"])
        页器.等(0.4)
        页器.打字(str(话).replace("\n", " "))
        页器.等(0.6)
        进了 = 页器.求值(r"""(() => { const e=[...document.querySelectorAll('[contenteditable="true"]')].filter((x)=>x.getBoundingClientRect().width>60)[0]; return e?String(e.innerText||''):''; })()""") or ""
        if not str(进了).strip():
            return {"ok": False, "发出": False, "说明": "字没进直播间弹幕框（可能被风控/要绑手机）"}
        页器.回车()
        要 = " ".join(str(话).split())
        读到 = False
        尾行 = []
        for _ in range(12):
            页器.等(1)
            后 = 读直播(页器)
            尾行 = 后.get("头几行") or []
            读到 = any(要 in x for x in 尾行)
            if 读到:
                break
        验 = (not 读到) and 要人验证(页器)
        return {"ok": 读到, "发出": 读到, "回读": 读到, "要人验证": 验, "聊天尾几行": 尾行, "房主": 状.get("房主"),
                "说明": ("聊天列表回读到了" if 读到 else
                         ("抖音要二次验证，弹幕没发出去" if 验 else "聊天列表没回读到——弹幕刷得快/要审核，结果不明"))}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


_JS读评论 = r"""
((个) => {
  const 列 = document.querySelector('[data-e2e="comment-list"]');
  if (!列) return [];
  return [...列.querySelectorAll('[data-e2e="comment-item"]')].slice(0, 个)
    .map((e) => String(e.innerText || '').replace(/\s+/g, ' ').trim());
})( DESCRIBE )
"""


def 读评论(页器, 最多=30):
    try:
        return 页器.求值(_JS读评论.replace("DESCRIBE", str(int(最多)))) or []
    except Exception:                                             # noqa: BLE001
        return []


def 读评论动作(资料, 作品id="", cookie文件="", 有头=False):
    """读一条作品的评论（给机器人当「大家说什么」上下文）。抖音按热度排，两屏封顶。"""
    try:
        页器, 登录者 = 起浏览器(资料, 推荐页, cookie文件, 有头, 高=2400)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        if not 登录者.get("uid"):
            return {"ok": False, "没登录": True, "说明": "没登录——先扫码登录"}
        if str(作品id or "").isdigit() and 10 <= len(str(作品id)) <= 30:
            页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
        else:
            页器.导航(推荐页, 到超时=60)
        等就绪(页器, 20)
        页器.等(3)
        打开评论面板(页器)
        for _ in range(6):
            条 = 页器.求值("document.querySelectorAll('[data-e2e=\"comment-item\"]').length") or 0
            if int(条) >= 3:
                break
            页器.等(1)
        前 = 读评论(页器, 30)
        if len(前) < 12:
            区 = 页器.求值(
                "(() => { const 列 = document.querySelector('[data-e2e=\"comment-list\"]');"
                "const r = 列 ? 列.getBoundingClientRect() : null; if(!r) return null;"
                "return { x: Math.round(r.x+Math.min(200,r.width/2)), y: Math.round(Math.min(innerHeight-60, Math.max(60, r.y+40))) }; })()")
            if 区:
                for _ in range(2):
                    页器.移(区["x"], 区["y"])
                    页器.命令("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 区["x"], "y": 区["y"],
                                                        "deltaX": 0, "deltaY": 900})
                    页器.等(1.5)
        列表 = 读评论(页器, 30)
        return {"ok": len(列表) > 0, "作品id": 作品id, "条数": len(列表), "评论们": 列表,
                "登录": 登录者.get("昵称", ""),
                "说明": "抖音按热度排，只给这一屏能读到的" if 列表 else "评论列表没读到（没登录/关评论/改版）"}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


def 干活(资料, 模式, cookie文件="", 次=1, 条数=10, 最短秒=5, 最长秒=20, 有头=False,
        作品="", 张=4, 质量=70, 到="", 文字="", 用户="", 房间=""):
    if 模式 == "看":
        return 看(资料, cookie文件, 有头)
    if 模式 == "下一条":
        return 下一条(资料, cookie文件, 次=次, 有头=有头)
    if 模式 == "自动刷":
        return 自动刷(资料, cookie文件, 条数=条数, 最短秒=最短秒, 最长秒=最长秒, 有头=有头)
    if 模式 == "直播间们":
        return 直播间们(资料, cookie文件, 有头)
    if 模式 == "抽帧":
        return 抽帧(资料, 作品, cookie文件, 帧张数=张 or 4, 质量=质量 or 70, 帧目录=到 or "/tmp", 有头=有头)
    if 模式 in ("点赞", "取消赞", "收藏", "取消收藏"):
        return 互动(资料, 模式, 模式 in ("点赞", "收藏"), 作品id=作品, cookie文件=cookie文件, 有头=有头)
    if 模式 == "评论":
        return 评论(资料, 作品, 文字, cookie文件=cookie文件, 有头=有头)
    if 模式 == "删评论":
        return 删评论动作(资料, 作品, 文字, cookie文件=cookie文件, 有头=有头)
    if 模式 in ("关注", "取关"):
        return 关注动作(资料, 作品id=作品, 用户sec=用户, 想关注=(模式 == "关注"), cookie文件=cookie文件, 有头=有头)
    if 模式 == "弹幕":
        return 弹幕动作(资料, 作品id=作品, 话=文字, cookie文件=cookie文件, 有头=有头)
    if 模式 == "直播弹幕":
        return 直播弹幕动作(资料, 房间=房间, 话=文字, cookie文件=cookie文件, 有头=有头)
    if 模式 == "评论们":
        return 读评论动作(资料, 作品id=作品, cookie文件=cookie文件, 有头=有头)
    return {"ok": False, "说明": "此模式（%s）纯 Python 版暂未移植（写操作需谨慎验证）；"
            "看/下一条/自动刷/直播间们 已可用" % 模式}


def main(argv=None):
    a = argparse.ArgumentParser(description="抖音刷视频（纯 Python CDP，主干）")
    a.add_argument("--profile", required=True)
    a.add_argument("--cookie", default="")
    a.add_argument("--有头", action="store_true")
    a.add_argument("--次", type=int, default=1)
    a.add_argument("--条数", type=int, default=10)
    a.add_argument("--最短秒", type=float, default=5)
    a.add_argument("--最长秒", type=float, default=20)
    a.add_argument("--作品", default="")
    a.add_argument("--张", type=int, default=4)
    a.add_argument("--质量", type=int, default=70)
    a.add_argument("--到", default="/tmp")
    a.add_argument("--文字", default="")
    a.add_argument("--用户", default="")
    a.add_argument("--房间", default="")
    g = a.add_mutually_exclusive_group(required=True)
    for m in ("看", "下一条", "自动刷", "直播间们", "抽帧", "点赞", "取消赞", "收藏", "取消收藏", "评论", "删评论", "关注", "取关", "弹幕", "直播弹幕", "评论们"):
        g.add_argument("--" + m, action="store_true")
    o = a.parse_args(argv)
    模式 = next(m for m in ("看", "下一条", "自动刷", "直播间们", "抽帧", "点赞", "取消赞", "收藏", "取消收藏", "评论", "删评论", "关注", "取关", "弹幕", "直播弹幕", "评论们") if getattr(o, m))
    答 = 干活(o.profile, 模式, cookie文件=o.cookie,
             次=o.次, 条数=o.条数, 最短秒=o.最短秒, 最长秒=o.最长秒, 有头=o.有头,
             作品=o.作品, 张=o.张, 质量=o.质量, 到=o.到, 文字=o.文字, 用户=o.用户, 房间=o.房间)
    print(json.dumps(答, ensure_ascii=False, indent=1))
    sys.exit(0 if 答.get("ok") else 1)


if __name__ == "__main__":
    main()
