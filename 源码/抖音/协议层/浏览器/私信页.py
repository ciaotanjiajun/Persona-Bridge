#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""私信页.py —— 抖音「发私信 / 认人 / 读会话」的浏览器层（纯 Python CDP 版）。

替代 浏览器桥.mjs + node/puppeteer。网页版抖音的发私信只能在它自己前端里打字（没有可用的
HTTP 发送口），认人（uid→昵称+sec_uid）也只能从会话列表的 React props 里读。这一份用
cdp.py 把同样的活做掉，**不碰 node**。

模式（同 浏览器桥.mjs）：
    --列      读左边会话列表（昵称 + sec_uid + 对端id + 未读）
    --读      点开某会话，读消息（带「谁发的」）
    --发      点开会话，打字，回车，回读确认
输出：一行 JSON（同 浏览器桥.mjs 的 `说()`）。

注：发送的「服务端回执监听」（WS 抓包核 status_code）未移植——它只是**额外的第二层校验**，
原实现自己写「抓不到就当没抓到，绝不影响发」。这里靠回读（我发的条数 +1）确认，够用。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp                                                        # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

# ---------------------------------------------------------------- JS（照 浏览器桥.mjs 原样搬）

# 读左边会话列表：sec_uid 从会话项的 React fiber 读 conversation.toParticipantSecUserId
_JS列会话 = r"""
(() => {
  const 出 = [];
  const 节点们 = Array.prototype.slice.call(document.querySelectorAll('[data-e2e="conversation-item"]'));
  节点们.forEach(function (n) {
    const 键 = Object.keys(n).find((k) => k.indexOf('__reactFiber$') === 0);
    let sec = ''; let 未读 = 0; let 对端 = '';
    if (键) {
      let f = n[键]; let 深 = 0;
      while (f && 深 < 14) {
        const p = f.memoizedProps;
        if (p && p.conversation && typeof p.conversation === 'object') {
          未读 = Number(p.conversation.unreadCount) || 0;
          if (p.conversation.toParticipantSecUserId) sec = String(p.conversation.toParticipantSecUserId);
          const 候选 = [];
          for (const [k, v] of Object.entries(p.conversation)) {
            if (typeof v !== 'string' && typeof v !== 'number') continue;
            const 文 = String(v);
            if (/^\d{13,25}$/.test(文)) 候选.push(文);
          }
          候选.sort((a, b) => b.length - a.length);
          if (候选.length) 对端 = 候选[0];
          if (sec) break;
        }
        f = f.return; 深++;
      }
    }
    const 名元素 = n.querySelector('[class*="ConversationItemTitle"], [class*="conversationItemTitle"], [class*="nickname"], [class*="Nickname"]');
    let 昵称 = 名元素 ? String(名元素.innerText || '').replace(/\s+/g, ' ').trim() : '';
    if (!昵称) 昵称 = String(n.innerText || '').replace(/\s+/g, ' ').trim().split(' ')[0] || '';
    const r = n.getBoundingClientRect();
    const 在视图 = r.left >= 0 && r.top >= 0 && r.right <= window.innerWidth && r.bottom <= window.innerHeight;
    let 归属 = ''; let 层 = 0; let 盒 = n.parentElement;
    while (盒 && 层 < 10) {
      const c = String(盒.className || '');
      if (/StrangerConversationList/.test(c)) { 归属 = '陌生人'; break; }
      if (/ConversationListwrapper/.test(c)) { 归属 = '会话'; break; }
      盒 = 盒.parentElement; 层++;
    }
    出.push({ 昵称: 昵称.slice(0, 40), sec_uid: sec, 对端id: 对端, 未读, 在视图, 归属,
      x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) });
  });
  return JSON.stringify(出);
})()
"""

_JS会话条数 = 'document.querySelectorAll(\'[data-e2e="conversation-item"]\').length'
_JS右栏标题 = r"""
(() => {
  const r = document.querySelector('[class*="componentsRightPanel"]');
  if (!r) return '';
  const 行们 = String(r.innerText || '').split('\n').map((s) => s.trim()).filter(Boolean);
  return 行们.length ? 行们[0] : '';
})()
"""
_JS有登录 = "!!((document.cookie || '').includes('sessionid='))"

# 读消息：用 React message 对象去重，头像落左半/右半边判谁发的
_JS读消息 = r"""
(() => {
  const 列表 = document.querySelector('[class*="messageMessageList"]')
    || document.querySelector('[class*="componentsRightPanel"]') || document.body;
  const 框 = 列表.getBoundingClientRect();
  const 中线 = 框.left + 框.width / 2;
  const 出 = []; const 见过 = new WeakSet();
  const 节点们 = Array.prototype.slice.call(document.querySelectorAll('[class*="messageMessageBox"]'));
  节点们.forEach(function (n) {
    const 键 = Object.keys(n).find((k) => k.indexOf('__reactFiber$') === 0);
    if (!键) return;
    let f = n[键]; let 深 = 0; let 命中 = null;
    while (f && 深 < 24) {
      const p = f.memoizedProps;
      if (p && p.message && typeof p.message === 'object' && p.message.parsedContent) { 命中 = p.message; break; }
      f = f.return; 深++;
    }
    if (!命中 || 见过.has(命中)) return;
    见过.add(命中);
    const 行 = n.getBoundingClientRect();
    let 边 = '';
    const 图 = Array.prototype.slice.call(n.querySelectorAll('img')).filter(function (img) {
      const b = img.getBoundingClientRect();
      if (b.width < 28 || b.width > 48) return false;
      if (Math.abs(b.width - b.height) > 6) return false;
      const 中 = b.top + b.height / 2;
      return 中 >= 行.top - 2 && 中 <= 行.bottom + 2;
    })[0];
    if (图) {
      const b = 图.getBoundingClientRect();
      边 = ((b.left + b.width / 2) < 中线) ? 'them' : 'me';
    }
    const 内容 = 命中.parsedContent || {};
    const 文字 = String(内容.text || 内容.content_title || '').replace(/\s+/g, ' ').trim();
    let 昵称 = '';
    const 键名 = ['nickname', 'nickName', 'nick', 'displayName', 'userName', 'username'];
    const 候选 = [命中.sender, 命中.user, 命中.author, 命中.fromUser, 命中.userInfo]
      .concat(Object.keys(命中).filter((k) => typeof 命中[k] === 'object' && 命中[k]).map((k) => 命中[k]));
    for (const o of 候选) {
      if (!o || typeof o !== 'object') continue;
      for (const k of 键名) { if (typeof o[k] === 'string' && o[k].trim()) { 昵称 = o[k].trim().slice(0, 40); break; } }
      if (昵称) break;
    }
    出.push({ 边, 昵称, 文字, awe: 内容.aweType || 0 });
  });
  return JSON.stringify(出);
})()
"""

# --发：找输入框（取最靠下、最宽那个 contenteditable/textarea，打标 data-发用框）
_JS找输入框 = r"""
(() => {
  const 框们 = Array.prototype.slice
    .call(document.querySelectorAll('[contenteditable="true"], textarea'))
    .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 80 && r.height > 10; });
  if (!框们.length) return null;
  框们.forEach((e) => e.removeAttribute('data-发用框'));
  const 选 = 框们.sort((a, b) => {
    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
    return (rb.bottom - ra.bottom) || (rb.width - ra.width);
  })[0];
  选.setAttribute('data-发用框', '1');
  const r = 选.getBoundingClientRect();
  return { x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) };
})()
"""
_JS框内文 = r"""
(() => {
  const e = document.querySelector('[data-发用框="1"]')
    || document.querySelector('[contenteditable="true"], textarea');
  return e ? String(e.innerText || e.value || '').replace(/[\u200b\r]/g, '') : '';
})()
"""


# ---------------------------------------------------------------- 辅助
def _基名(s):
    import re
    return re.sub(r"\s*\(\d+\)\s*$", "", str(s or "")).strip()


def _紧(s):
    import re
    return re.sub(r"\s+", "", str(s or ""))


# ---------------------------------------------------------------- 起浏览器
def 起浏览器(资料目录, cookie文件="", 等秒=25):
    """起无头浏览器 + 注登录态 + 打开 /chat。返回 cdp.浏览器 实例（with 用）。

    一份 profile 只该有一种指纹：扫码用哪个浏览器、发私信就用哪个（cdp.找浏览器 同一规则）。
    """
    页器 = cdp.浏览器(资料目录=资料目录, headless=True, UA=UA)
    try:
        # 每次起浏览器把登录态注一遍：sessionid 是会话 cookie，关窗就从库里消失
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
        页器.导航("https://www.douyin.com/chat", 到超时=60)
        return 页器
    except Exception:
        页器.关()
        raise


def 等列表(页器, 秒):
    """等会话列表真的画出来（连续两次条数不变 = 渲染完）。返回最终条数。"""
    起 = time.time()
    上回 = 0
    稳 = 0
    while time.time() - 起 < 秒:
        try:
            n = int(页器.求值(_JS会话条数) or 0)
        except Exception:                                        # noqa: BLE001
            n = 0
        if n > 0:
            if n == 上回:
                稳 += 1
            else:
                稳 = 0
                上回 = n
            if 稳 >= 2:
                return n
        页器.等(0.6)
    return 上回


def 列会话(页器):
    try:
        return json.loads(页器.求值(_JS列会话) or "[]") or []
    except Exception:                                            # noqa: BLE001
        return []


def 读消息(页器):
    表 = []
    try:
        表 = json.loads(页器.求值(_JS读消息) or "[]") or []
    except Exception:                                            # noqa: BLE001
        表 = []
    # 同一个人连发几条只有组里最早那条带头像，倒着扫补上「谁」
    带着 = ""
    for i in range(len(表) - 1, -1, -1):
        if 表[i].get("边"):
            带着 = 表[i]["边"]
        表[i]["谁"] = 表[i].get("边") or 带着 or "unknown"
    return [{"谁": m.get("谁"), "昵称": m.get("昵称"), "文字": m.get("文字")} for m in 表]


def 右栏标题(页器):
    try:
        return str(页器.求值(_JS右栏标题) or "")
    except Exception:                                            # noqa: BLE001
        return ""


def 打开会话(页器, 目标):
    """点开会话。只在 sec_uid 对得上 / 昵称唯一时才点。返回 {状态, 人, 表, 说明}。"""
    表 = 列会话(页器)
    if not 表:
        return {"状态": "没列表", "表": 表, "说明": "会话列表没画出来（没登录？／页面改版？）"}
    精确 = [c for c in 表 if c.get("sec_uid") and c["sec_uid"] == 目标]
    命中 = 精确
    靠 = "sec_uid"
    if not 精确:
        同名 = [c for c in 表 if _基名(c.get("昵称")) == _基名(目标)]
        靠 = "昵称"
        if len(同名) > 1:
            return {"状态": "重名", "表": 表, "说明": "有 %d 个人都叫「%s」—— 不猜，改用 sec_uid" % (len(同名), 目标)}
        命中 = 同名
    if not 命中:
        return {"状态": "找不到", "表": 表, "说明": "会话列表里没有「%s」（共 %d 个会话）" % (目标, len(表))}
    人 = 命中[0]
    if not 人.get("在视图"):
        # 屏外点不到，先滚进来
        try:
            页器.求值(
                "(() => { const 节点们 = Array.prototype.slice.call(document.querySelectorAll('[data-e2e=\"conversation-item\"]'));"
                "const n = 节点们.find((x) => { const 键 = Object.keys(x).find((k) => k.indexOf('__reactFiber$') === 0);"
                "let f = 键 ? x[键] : null; let 深=0; while (f && 深<14){ const p=f.memoizedProps;"
                "if (p && p.conversation && p.conversation.toParticipantSecUserId === %s) return true; f=f.return; 深++; }"
                "return false; }); if (n && n.scrollIntoView) n.scrollIntoView({block:'center'}); return true; })()"
                % json.dumps(人.get("sec_uid") or ""))
        except Exception:                                        # noqa: BLE001
            pass
        页器.等(0.5)
    页器.点(人["x"], 人["y"])
    页器.等(1.2)
    标题 = 右栏标题(页器)
    对上了 = _基名(标题) == _基名(人.get("昵称"))
    return {"状态": ("开了" if 对上了 else "没对上"), "表": 表, "靠": 靠, "人": 人,
            "说明": ("" if 对上了 else "点了「%s」，右栏却是「%s」" % (人.get("昵称"), 标题 or "空"))}


def _数我发的(表, 文字):
    return len([m for m in 表 if m.get("谁") == "me" and m.get("文字")
                and _紧(m["文字"]).endswith(_紧(文字))])


def 发(页器, 目标, 文字):
    """点开会话 → 点输入框 → insertText → 回车 → 回读确认（我发的 +1）。返回结果 dict。"""
    开 = 打开会话(页器, 目标)
    if 开["状态"] != "开了":
        return {"ok": False, "模式": "发", "发出": False, "状态": 开["状态"],
                "说明": 开.get("说明"),
                "候选": ["%s｜%s" % (c.get("昵称"), c.get("sec_uid") or "无 id") for c in (开.get("表") or [])[:12]]}
    前 = 读消息(页器)
    位 = 页器.求值(_JS找输入框)
    if not 位:
        return {"ok": False, "模式": "发", "发出": False, "说明": "找不到输入框（页面可能改版了）"}
    页器.点(位["x"], 位["y"])
    页器.等(0.4)
    # 纯文字发送（多行/@ 提及是增强，这里先按单段正文发）
    正文 = str(文字 or "")
    页器.打字(正文)
    页器.等(0.8)
    进了 = str(页器.求值(_JS框内文) or "")
    if not 进了.strip():
        return {"ok": False, "模式": "发", "发出": False, "说明": "正文没进输入框（可能被风控拦了）"}
    页器.回车()
    # 回读：最多等 8 秒，每秒数一次，数到 +1 收工
    前数 = _数我发的(前, 正文)
    截止 = time.time() + 8
    while time.time() < 截止:
        页器.等(1)
        后 = _数我发的(读消息(页器), 正文)
        if 后 > 前数:
            return {"ok": True, "模式": "发", "发出": True, "到": 开["人"].get("昵称"),
                    "sec_uid": 开["人"].get("sec_uid"), "靠": 开.get("靠"),
                    "说明": "已发出（回读 +1）"}
    return {"ok": False, "模式": "发", "发出": False, "到": 开["人"].get("昵称"),
            "说明": "没回读到（可能发出去了但渲染慢，或没发出去）—— 别急着重发，先用 --读 核一下"}


# ---------------------------------------------------------------- 主入口

def _注cookie(页器, cookie文件):
    import time as _t
    if not cookie文件 or not os.path.isfile(cookie文件):
        return
    try:
        with open(cookie文件, encoding="utf-8") as f:
            原 = json.load(f) or {}
    except Exception:                                             # noqa: BLE001
        return
    要 = {k: v for k, v in 原.items() if v}
    if not 要:
        return
    页器.导航("https://www.douyin.com/", 到超时=60)
    到点 = int(_t.time()) + 30 * 86400
    罐 = []
    for 名, 值 in 要.items():
        for 域 in (".douyin.com", "www.douyin.com"):
            罐.append({"name": 名, "value": str(值), "domain": 域, "path": "/",
                       "secure": True, "httpOnly": True, "sameSite": "Lax", "expires": 到点})
    try:
        页器.设cookie(罐)
    except Exception:                                             # noqa: BLE001
        pass


def 分享作品(资料, 作品id, 目标, cookie文件="", 有头=False):
    """把一条作品当卡片发给某个私信会话（走抖音电脑版分享面板）。"""
    try:
        页器 = cdp.浏览器(资料目录=资料, headless=not 有头, UA=UA, 高=2400)
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": "浏览器没起来：" + str(e)[:200]}
    try:
        _注cookie(页器, cookie文件)
        页器.导航("https://www.douyin.com/?modal_id=" + str(作品id), 到超时=60)
        页器.等(8)
        钮 = 页器.求值(r"""
        (() => {
          const 见 = [...document.querySelectorAll('[data-e2e="video-player-share"]')]
            .find((e) => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4; });
          if (!见) return null;
          const r = 见.getBoundingClientRect();
          return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) };
        })()
        """)
        if not 钮:
            return {"ok": False, "说明": "这条作品上没有「分享」按钮（图文/直播/广告位？）"}
        页器.移(钮["x"], 钮["y"], 步=6)
        页器.等(0.3)
        页器.点(钮["x"], 钮["y"])
        页器.等(4)
        _JS行 = r"""
        ((昵称) => {
          const 出 = [];
          for (const e of document.querySelectorAll('div')) {
            const t = String(e.innerText||'').replace(/\s+/g,' ').trim();
            if (!t.includes('分享') || t.length > 40) continue;
            if (昵称 && !t.includes(昵称)) continue;
            const 分享钮 = [...e.querySelectorAll('*')].find((x)=>String(x.innerText||'').trim()==='分享');
            if (!分享钮) continue;
            const r = 分享钮.getBoundingClientRect();
            if (r.width < 4 || r.height < 4) continue;
            出.push({ 行文: t, x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) });
          }
          const 见 = [];
          for (const x of 出) if (!见.some((y)=>Math.abs(y.x-x.x)<4 && Math.abs(y.y-x.y)<4)) 见.push(x);
          return 见;
        })( DESCRIBE )
        """
        行们 = 页器.求值(_JS行.replace("DESCRIBE", json.dumps(str(目标)))) or []
        if not 行们:
            面板 = 页器.求值("String(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,200)") or ""
            return {"ok": False, "面板": 面板,
                    "说明": "分享面板里没有「%s」这一行（面板只列最近的私信会话；先跟他聊过一句才会出现）" % 目标}
        目标行 = 行们[0]
        页器.移(目标行["x"], 目标行["y"], 步=5)
        页器.等(0.25)
        页器.点(目标行["x"], 目标行["y"])
        页器.等(3.5)
        提示 = 页器.求值(r"""
        (() => {
          const 文 = String(document.body.innerText||'');
          const 命中 = ['已发送','发送成功','分享成功','已分享','操作频繁','失败'].filter((k)=>文.includes(k));
          return { 命中, 片段: 文.replace(/\s+/g,' ').slice(0,240) };
        })()
        """) or {}
        try:
            页器.按键("Escape", "Escape", 27)
        except Exception:                                         # noqa: BLE001
            pass
        页器.等(0.6)
        命中 = 提示.get("命中") or []
        return {"ok": True, "发到": 目标行.get("行文"), "面板提示": 提示,
                "说明": "点了「%s」那一行的分享（面板回：%s）"
                        % (目标, ("/".join(命中) if 命中 else "没有明确提示，要靠私信里核对"))}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "说明": str(e)[:200]}
    finally:
        页器.关()


def 桥(资料目录, 模式, 到="", 文字="", cookie文件="", 等列表秒=25):
    """跑一次浏览器交互，返回 dict（同 浏览器桥.mjs 的输出）。"""
    if not 模式:
        return {"ok": False, "说明": "缺模式：列/读/发 三选一"}
    if 模式 in ("读", "发") and not 到:
        return {"ok": False, "说明": "缺 --到（sec_uid 或唯一昵称）"}
    try:
        页器 = 起浏览器(资料目录, cookie文件, 等列表秒)
    except Exception as e:                                        # noqa: BLE001
        文 = str(e)
        占 = any(k in 文 for k in ("SingletonLock", "ProcessSingleton", "already running", "profile"))
        return {"ok": False, "占用": 占,
                "说明": ("浏览器资料正被另一个窗口占着（大概开着扫码登录）。抖音一份 profile 只能一个浏览器用，关掉再来。"
                         if 占 else "浏览器没起来：" + 文[:200])}
    try:
        个数 = 等列表(页器, 等列表秒)
        if not 个数:
            try:
                有登录 = bool(页器.求值(_JS有登录))
            except Exception:                                    # noqa: BLE001
                有登录 = False
            return {"ok": False, "说明": "会话列表没画出来（没登录／被风控？）",
                    "已登录": 有登录, "个数": 0, "浏览器": 页器.浏览器路径}
        if 模式 == "列":
            表 = 列会话(页器)
            return {"ok": True, "模式": "列", "个数": len(表), "浏览器": 页器.浏览器路径,
                    "会话们": [{"昵称": c.get("昵称"), "sec_uid": c.get("sec_uid"),
                              "对端id": c.get("对端id"), "未读": c.get("未读"),
                              "在视图": c.get("在视图"), "归属": c.get("归属")} for c in 表]}
        开 = 打开会话(页器, 到)
        if 开["状态"] != "开了":
            return {"ok": False, "模式": 模式, "到": 到, "状态": 开["状态"], "说明": 开.get("说明"),
                    "候选": ["%s｜%s" % (c.get("昵称"), c.get("sec_uid") or "无 id") for c in (开.get("表") or [])[:12]]}
        if 模式 == "读":
            消息们 = 读消息(页器)
            return {"ok": True, "模式": "读", "到": 开["人"].get("昵称"), "sec_uid": 开["人"].get("sec_uid"),
                    "靠": 开.get("靠"), "浏览器": 页器.浏览器路径,
                    "条数": len(消息们), "我发的": len([m for m in 消息们 if m.get("谁") == "me"]),
                    "消息们": 消息们}
        if 模式 == "发":
            答 = 发(页器, 到, 文字)
            答["浏览器"] = 页器.浏览器路径
            return 答
        return {"ok": False, "说明": "未知模式：" + 模式}
    finally:
        页器.关()


def main(argv=None):
    a = argparse.ArgumentParser(description="抖音私信浏览器桥（纯 Python CDP）")
    a.add_argument("--profile", required=True)
    a.add_argument("--cookie", default="", help="登录态 cookie JSON 文件（{name:value}）")
    a.add_argument("--等列表", dest="等列表", type=int, default=25)
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--列", action="store_true")
    g.add_argument("--读", action="store_true")
    g.add_argument("--发", action="store_true")
    a.add_argument("--到", default="")
    a.add_argument("--文字", default="")
    o = a.parse_args(argv)
    模式 = "列" if o.列 else "读" if o.读 else "发"
    答 = 桥(o.profile, 模式, 到=o.到, 文字=o.文字, cookie文件=o.cookie, 等列表秒=o.等列表)
    print(json.dumps(答, ensure_ascii=False, indent=1))
    sys.exit(0 if 答.get("ok") else 1)


if __name__ == "__main__":
    main()
