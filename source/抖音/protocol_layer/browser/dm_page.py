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
    // 非头像的大图（宽/高 >= 60）说明这是一条图片消息，读消息要能认出来
    const 大图 = Array.prototype.slice.call(n.querySelectorAll('img')).some(function (img) {
      const b = img.getBoundingClientRect();
      return b.width >= 60 || b.height >= 60;
    });
    出.push({ 边, 昵称, 文字, 有图: 大图, awe: 内容.aweType || 0 });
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
    return [{"谁": m.get("谁"), "昵称": m.get("昵称"), "文字": m.get("文字"),
             "有图": bool(m.get("有图"))} for m in 表]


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


def 净字(s):
    import re
    return re.sub(r"\s+", "", str(s or ""))


def 找at面板(页器):
    """把输入框 @ 出来的成员面板抄下来。回 None = 面板没弹（私信不弹，群里才弹）。"""
    try:
        return 页器.求值(r"""
        (() => {
          const 净 = (s) => String(s||'').replace(/\s+/g,'').trim();
          const 框 = Array.prototype.slice.call(document.querySelectorAll('[class*="mentionContainer" i], [class*="Mention"]'))
            .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 120 && r.height > 40; }).pop();
          if (!框) return null;
          const r = 框.getBoundingClientRect();
          const 行们 = Array.prototype.slice.call(框.querySelectorAll('div,span,li'))
            .filter((e) => e.children.length === 0 && 净(e.innerText) && 净(e.innerText) !== '群主')
            .map((e) => { const q = e.getBoundingClientRect();
              return { 名: 净(e.innerText).slice(0,24), x: Math.round(q.x+q.width/2), y: Math.round(q.y+q.height/2) }; });
          return { 位: [Math.round(r.x), Math.round(r.y)], 宽: Math.round(r.width), 高: Math.round(r.height), 行们 };
        })()
        """)
    except Exception:                                             # noqa: BLE001
        return None


def 框里at数(页器):
    try:
        return int(页器.求值("(() => { const e = document.querySelector('[data-发用框=\"1\"]'); return e ? e.querySelectorAll('[data-apm-action=\"输入框@\"]').length : 0; })()") or 0)
    except Exception:                                             # noqa: BLE001
        return 0


def _滚到眼前(页器, 名):
    页器.求值(r"""
    ((nm) => {
      const 净2 = (s) => String(s||'').replace(/\s+/g,'').trim();
      const 框 = Array.prototype.slice.call(document.querySelectorAll('[class*="mentionContainer" i], [class*="Mention"]'))
        .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 120 && r.height > 40; }).pop();
      if (!框) return;
      const 叶 = Array.prototype.slice.call(框.querySelectorAll('div,span,li'))
        .filter((e) => e.children.length === 0 && 净2(e.innerText) === 净2(nm))[0];
      if (叶 && 叶.scrollIntoView) 叶.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    })( DESCRIBE )
    """.replace("DESCRIBE", json.dumps(str(名))))
    页器.等(0.4)


def 插入at(页器, 名):
    """在输入框里 @ 一个人：敲 @ → 逐字筛 → 行滚进面板 → 点中；以「框里多出 at 段」为准。"""
    前 = 框里at数(页器)
    净 = _净空

    def 找():
        列表 = 找at面板(页器)
        if not 列表 or not 列表.get("行们"):
            return None
        中 = next((x for x in 列表["行们"] if x.get("名") == 名), None)
        return {"列表": 列表, "中": 中}

    def 摆好():
        页器.打字逐字("@", 延时=0.12)
        页器.等(1.1)
        现 = None
        for _ in range(10):
            现 = 找()
            if 现:
                break
            页器.等(0.4)
        if not 现:
            return None
        for ch in str(名):
            if 现 and 现.get("中"):
                break
            页器.打字逐字(ch, 延时=0.11)
            页器.等(0.7)
            现 = 找()
        return 现

    现 = 摆好()
    if not 现:
        return {"ok": False, "说明": "敲了 @ 没弹成员面板（私信不支持 @，只有群里弹）"}

    for _试 in range(3):
        if not 现:
            现 = 摆好()
        if not 现:
            break
        _滚到眼前(页器, 名)
        现 = 找()
        if 现 and 现.get("中"):
            页器.点(现["中"]["x"], 现["中"]["y"])
            页器.等(0.9)
        if 框里at数(页器) > 前:
            return _收工(页器, 名, 前, True)
        # 坐标点空 → DOM 上真派发三次事件
        页器.求值(r"""
        ((nm) => {
          const 净2 = (s) => String(s||'').replace(/\s+/g,'').trim();
          const 框 = Array.prototype.slice.call(document.querySelectorAll('[class*="mentionContainer" i], [class*="Mention"]'))
            .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 120 && r.height > 40; }).pop();
          if (!框) return;
          const 叶 = Array.prototype.slice.call(框.querySelectorAll('div,span,li'))
            .filter((e) => e.children.length === 0 && 净2(e.innerText) === 净2(nm))[0];
          if (!叶) return;
          for (const 点 of [叶, 叶.parentElement, 叶.parentElement && 叶.parentElement.parentElement]) {
            if (!点) continue;
            for (const 型 of ['mousedown','mouseup','click'])
              点.dispatchEvent(new MouseEvent(型, { bubbles: true, cancelable: true, view: window }));
          }
        })( DESCRIBE )
        """.replace("DESCRIBE", json.dumps(str(名))))
        页器.等(0.9)
        if 框里at数(页器) > 前:
            return _收工(页器, 名, 前, True)
        现 = None

    没找到 = (not 现) and (not 找())
    清空框(页器)
    return {"ok": False, "at段": 框里at数(页器),
            "说明": ("成员面板里找不到叫「%s」的人（可能不在这一页名单里）" % 名) if 没找到
                    else ("点了「%s」但框里没出现 at 段" % 名)}


def _收工(页器, 名, 前, 成):
    文 = 页器.求值("(() => { const e = document.querySelector('[data-发用框=\"1\"]'); return e ? String(e.innerText||'').replace(/\\u200b/g,'') : ''; })()") or ""
    数 = 框里at数(页器)
    好 = 成 and 数 > 前 and 净字(文).find(净字("@" + str(名))) >= 0
    return {"ok": 好, "at段": 数, "框里": 文,
            "说明": "" if 好 else ("at 段有了但框里名字对不上（框里是「%s」）" % 文)}


def 光标到末尾(页器):
    try:
        页器.按键("End", "End", 35)
    except Exception:                                             # noqa: BLE001
        pass
    页器.等(0.2)
    页器.求值(r"""
    (() => { const e = document.querySelector('[data-发用框="1"]'); if (!e) return; try { e.focus(); } catch(x){}
      const r = document.createRange(); r.selectNodeContents(e); r.collapse(false);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); })()
    """)
    页器.等(0.2)
    return 页器.求值("(() => { const e = document.querySelector('[data-发用框=\"1\"]'); return e ? String(e.innerText||'').replace(/\\u200b/g,'') : ''; })()") or ""


def 清空框(页器):
    页器.组合键(["Control"], "KeyA", "KeyA", 65)
    页器.按键("Backspace", "Backspace", 8)
    页器.等(0.3)


_JS找输入框 = r"""
(() => {
  const 框们 = Array.prototype.slice.call(document.querySelectorAll('[contenteditable="true"], textarea'))
    .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 80 && r.height > 10; });
  if (!框们.length) return null;
  框们.forEach((e) => e.removeAttribute('data-发用框'));
  const 选 = 框们.sort((a,b) => { const ra=a.getBoundingClientRect(), rb=b.getBoundingClientRect();
    return (rb.bottom-ra.bottom) || (rb.width-ra.width); })[0];
  选.setAttribute('data-发用框','1');
  const r = 选.getBoundingClientRect();
  return { x: Math.round(r.x+r.width/2), y: Math.round(r.y+r.height/2) };
})()
"""
_JS框内文 = r"""(() => { const e = document.querySelector('[data-发用框="1"]') || document.querySelector('[contenteditable="true"], textarea'); return e ? String(e.innerText||e.value||'') : ''; })()"""
_JS箱剩 = r"""(() => { const e = document.querySelector('[data-发用框="1"]') || document.querySelector('[contenteditable="true"], textarea'); return (e ? String(e.innerText||e.value||'') : '').replace(/[\u200b\s]/g,'').length; })()"""

# 选完图片后底部出现「发送（N）」待发附件按钮；用文字定位它，别猜 class（抖音改版频繁）
_JS找待发发送钮 = r"""
(() => {
  const 钮们 = Array.prototype.slice.call(document.querySelectorAll('button,[role=button],div[class*="Send"],div[class*="send"]'));
  const 钮 = 钮们.find((e) => {
    const t = String(e.innerText || '').replace(/\s+/g, '');
    return /^发送[（(]\d+[)）]$/.test(t);
  });
  if (!钮) return null;
  const r = 钮.getBoundingClientRect();
  if (r.width < 10 || r.height < 10) return null;
  return { x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2),
           文: String(钮.innerText||'').trim(), 禁用: !!钮.disabled };
})()
"""


def 发图片(页器, 图片们):
    """往当前会话的输入框塞一张/多张图并点「发送（N）」。

    抖音网页私信选图后**不会自动发**，底部出现「发送（N）」待发按钮（实测 32×32 PNG
    setFileInputFiles 后 1 秒内出现「发送（1）」+「取消」）。所以：
      ① DOM.setFileInputFiles → 触发前端上传；
      ② 轮询等「发送（N）」出现，确认图片已进待发区；
      ③ 点「发送（N）」真发。
    返回 {ok, 说明, 待发}。
    """
    图片们 = [str(p) for p in (图片们 or ()) if p]
    if not 图片们:
        return {"ok": False, "说明": "没给图片路径"}
    try:
        页器.上传文件("input.semi-upload-hidden-input", 图片们)
    except Exception as e:                                       # noqa: BLE001
        return {"ok": False, "说明": "图片塞不进上传控件：%s" % e}
    钮 = None
    for _ in range(15):
        time.sleep(0.5)
        钮 = 页器.求值(_JS找待发发送钮)
        if 钮 and not 钮.get("禁用"):
            break
    if not 钮:
        return {"ok": False, "说明": "上传后没出现「发送（N）」按钮（上传没成／页面改版／风控）"}
    if 钮.get("禁用"):
        return {"ok": False, "说明": "「%s」按钮一直灰着（图片还没传完）" % 钮.get("文")}
    页器.点(钮["x"], 钮["y"])
    页器.等(1.0)
    # 待发按钮消失才算真提交了
    残余 = 页器.求值(_JS找待发发送钮)
    return {"ok": not 残余, "待发": 钮.get("文"),
            "说明": "" if not 残余 else "点了「%s」但待发条还在（可能没发出去）" % 钮.get("文")}


def 发(页器, 到, 文字, 提到=(), 只试=False, 图片=()):
    """点开会话→(可选@)→打字→上传图片→回车/点发送→回读确认。支持 @提及/只试(群聊)。"""
    开 = 打开会话(页器, 到)
    if 开["状态"] != "开了":
        return {"ok": False, "模式": "发", "发出": False, "状态": 开["状态"], "说明": 开.get("说明"),
                "候选": ["%s｜%s" % (c.get("昵称"), c.get("sec_uid") or "无 id") for c in (开.get("表") or [])[:12]]}
    前 = 读消息(页器)
    标题 = 右栏标题(页器)
    if _基名(标题) != _基名(开["人"].get("昵称")):
        return {"ok": False, "模式": "发", "发出": False,
                "说明": "打字前核对失败：右栏是「%s」，不是「%s」，已中止" % (标题 or "空", 开["人"].get("昵称"))}
    位 = 页器.求值(_JS找输入框)
    if not 位:
        return {"ok": False, "模式": "发", "发出": False, "说明": "找不到输入框（页面可能改版了）"}
    页器.点(位["x"], 位["y"])
    页器.等(0.4)
    提到 = list(提到 or ())
    提到结果, 提到们成 = [], []
    for 名 in 提到:
        一 = 插入at(页器, 名)
        提到结果.append({"名": 名, **一})
        if not 一.get("ok"):
            break
        提到们成.append(名)
        页器.等(0.3)
    提到后框里 = ""
    if 提到们成:
        提到后框里 = 光标到末尾(页器)
    正文前缀 = ""
    if 提到 and len(提到们成) != len(提到):
        清空框(页器)
        页器.点(位["x"], 位["y"])
        页器.等(0.5)
        提到们成 = []
        正文前缀 = "".join("@" + str(n) + " " for n in 提到)
    提到失败 = [n for n in 提到 if n not in 提到们成] if (提到 and len(提到们成) != len(提到)) else []
    正文 = 正文前缀 + str(文字)
    图片们 = [str(p) for p in (图片 or ()) if p]
    有图 = bool(图片们)
    段们 = 正文.split("\n")
    if 净字(正文):
        for i, 段 in enumerate(段们):
            if i:
                页器.组合键(["Shift"], "Enter", "Enter", 13)
                页器.等(0.15)
            if 段:
                页器.打字(段)
        页器.等(0.8)
    进了 = str(页器.求值(_JS框内文) or "")
    if not 进了.strip() and not 有图:
        return {"ok": False, "模式": "发", "发出": False, "说明": "正文没进输入框（可能被风控拦了）"}
    if 只试:
        at数 = 框里at数(页器)
        箱 = 页器.求值(r"""(() => { const e = document.querySelector('[data-发用框="1"]'); if (!e) return {文:'',html:'',at段们:[]};
          return { 文: String(e.innerText||'').replace(/\u200b/g,''), html: String(e.innerHTML||'').slice(0,600),
            at段们: [...e.querySelectorAll('[data-apm-action="输入框@"]')].map((x)=>String(x.innerText||'').trim()) }; })()""") or {}
        清空框(页器)
        return {"ok": (at数 >= len(提到们成)) if 提到 else True, "模式": "发", "发出": False, "只试": True,
                "到": 开["人"].get("昵称"), "sec_uid": 开["人"].get("sec_uid"), "at段": at数,
                "框里": 箱.get("文"), "提到后框里": 提到后框里, "框html": 箱.get("html"), "at段们": 箱.get("at段们"),
                "图片数": len(图片们),
                "提到": ({"成了": 提到们成, "退回纯文字": bool(正文前缀), "明细": 提到结果} if 提到 else None),
                "说明": "只试：摆好了没按回车（框里已清空，图片也没上传）"}
    if 提到们成 and 净字(正文):
        框文 = 页器.求值("(() => { const e = document.querySelector('[data-发用框=\"1\"]'); return e ? String(e.innerText||'').replace(/\\u200b/g,'') : ''; })()") or ""
        该开头 = "".join("@" + str(n) for n in 提到们成)
        if not 净字(框文).startswith(净字(该开头)):
            清空框(页器)
            return {"ok": False, "模式": "发", "发出": False, "框里": 框文,
                    "说明": "@ 没在开头（该是「%s…」，实际「%s」）—— 这条没发" % (该开头, 框文)}
    if 找at面板(页器):
        try:
            页器.按键("Escape", "Escape", 27)
        except Exception:                                         # noqa: BLE001
            pass
        页器.等(0.4)

    # 文字与图片分两步发、各自回读：图文一起上传时「发送（N）」按钮是否带走正文
    # 未在真机验证，分步发最稳（文字在前、图在后，也符合聊天习惯）。
    def 算(表):
        return len([m for m in 表 if m.get("谁") == "me" and m.get("文字") and _紧(m["文字"]).endswith(_紧(文字))])

    def 算图(表):
        return len([m for m in 表 if m.get("谁") == "me" and m.get("有图")])

    前数 = 算(前)
    图前 = 算图(前)
    后数 = 前数
    文字回了 = None
    if 净字(正文):
        页器.回车()
        后数 = 算(读消息(页器))
        for _ in range(8):
            if 后数 > 前数:
                break
            页器.等(1)
            后数 = 算(读消息(页器))
        文字回了 = 后数 > 前数
        页器.等(0.5)

    图片结果, 图成了 = {}, True
    if 有图:
        图片结果 = 发图片(页器, 图片们)
        if 图片结果.get("ok"):
            图后 = 算图(读消息(页器))
            for _ in range(10):
                if 图后 > 图前:
                    break
                页器.等(1)
                图后 = 算图(读消息(页器))
            图片结果["回读"] = 图后 > 图前
            图片结果["我发的图之前"] = 图前
            图片结果["我发的图之后"] = 图后
            图成了 = 图片结果["回读"]
        else:
            图成了 = False

    箱里还剩 = int(页器.求值(_JS箱剩) or 0)
    文字成了 = (文字回了 is None or (文字回了 and 箱里还剩 == 0))
    回了 = (文字回了 is None or 文字回了) and (not 有图 or bool(图片结果.get("回读")))
    成了 = 文字成了 and 图成了
    说明 = []
    if 文字回了 is False:
        说明.append("文字回读没在「我发的」里找到——可能没发出去")
    if 有图:
        说明.append(("图片回读到了（我发的图+%d）" % max(0, 图片结果.get("我发的图之后", 0) - 图前))
                    if 图成了 else ("图片没发成：%s" % (图片结果.get("说明") or "回读没看到新图")))
    if not 说明:
        说明.append("回读到了这条（我发的条数+1，输入框也空了）")
    说明.append("（@没全成，退回纯文字了）" if 正文前缀 else "")
    return {"ok": 成了, "模式": "发", "发出": 成了, "到": 开["人"].get("昵称"), "sec_uid": 开["人"].get("sec_uid"),
            "靠": 开.get("靠"), "长度": len(str(文字)), "图片数": len(图片们),
            "回读": 回了, "我发的之前": 前数, "我发的之后": 后数,
            "图片": (图片结果 or None),
            "提到": ({"成了": 提到们成, "没成": 提到失败, "明细": 提到结果, "退回纯文字": bool(正文前缀)} if 提到 else None),
            "输入框剩余": 箱里还剩,
            "说明": "".join(说明)}


def 桥(资料目录, 模式, 到="", 文字="", cookie文件="", 等列表秒=25, 提到=(), 只试=False, 图片=()):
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
                    "已登录": 有登录, "个数": 0, "browser": 页器.浏览器路径}
        if 模式 == "列":
            表 = 列会话(页器)
            return {"ok": True, "模式": "列", "个数": len(表), "browser": 页器.浏览器路径,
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
            答 = 发(页器, 到, 文字, 提到=提到, 只试=只试, 图片=图片)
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
    a.add_argument("--图片", default="", help="要一起发的本地图片路径，多个用逗号分隔")
    o = a.parse_args(argv)
    模式 = "列" if o.列 else "读" if o.读 else "发"
    图们 = [x for x in o.图片.replace("，", ",").split(",") if x.strip()]
    答 = 桥(o.profile, 模式, 到=o.到, 文字=o.文字, cookie文件=o.cookie, 等列表秒=o.等列表, 图片=图们)
    print(json.dumps(答, ensure_ascii=False, indent=1))
    sys.exit(0 if 答.get("ok") else 1)


if __name__ == "__main__":
    main()


def _净空(文本):
    """净空处理。"""
    return str(文本 or "").strip()
