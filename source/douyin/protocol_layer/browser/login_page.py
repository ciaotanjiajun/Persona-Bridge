#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""登录页.py —— 抖音扫码登录（纯 Python CDP 版，替代 扫码登录.mjs + node/puppeteer）。

原 扫码登录.mjs 用 node+puppeteer 驱动浏览器：开固定 profile 的有头浏览器、人扫码、
从 CDP 读 cookie、钉成持久 cookie。这一份用 cdp.py 把同样的活做掉，**不碰 node**。

用法（一般由 协议库/扫码登录.py 调，也可直接手敲）
    python3 登录页.py --profile <dir> [--截图 png] [--等 秒] [--只读]
输出：一行 JSON（同 扫码登录.mjs 的 `说()`）。

登录态正本 = <账号目录>/浏览器资料/（固定 profile，反复登录复用）；
导出的 cookie = 给协议端轮询用的一次快照。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp                                                        # noqa: E402

# 登录态要看的那几格（照 扫码登录.mjs 要的键）
要的键 = ["sessionid", "sessionid_ss", "sid_guard", "ttwid", "msToken",
          "passport_csrf_token", "passport_csrf_token_default", "odin_tt", "uid_tt", "sid_tt"]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

# 找「登录」按钮的坐标：文字正好是「登录」且面积最小的可见元素，返回其中心。
_JS找登录 = r"""
(() => {
  const 字 = (el) => (el.innerText || el.textContent || '').trim();
  const 可见 = (el) => {
    if (!el || el.offsetParent === null) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const 候选 = Array.from(document.querySelectorAll('button, [role="button"], a, div, span'))
    .filter((el) => 可见(el) && 字(el) === '登录');
  if (!候选.length) return null;
  候选.sort((a, b) => {
    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
    return ra.width * ra.height - rb.width * rb.height;
  });
  const r = 候选[0].getBoundingClientRect();
  return { x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) };
})()
"""

_JS有扫码 = "((document.body && document.body.innerText) || '').includes('扫码登录')"


def _属于抖音域(域):
    return bool(域) and 域.replace(".", "", 1).endswith("douyin.com")


def 读cookie(页):
    """从整个 cookie 库读登录态（浏览器级 Storage.getCookies）。返回 {name: value}。"""
    出 = {}
    for c in 页.取cookie():
        域 = str(c.get("domain") or "").lstrip(".")
        if _属于抖音域(域) and c.get("name") in 要的键:
            出[c["name"]] = c.get("value")
    return 出


def 钉住(页):
    """把这几个 cookie 改成 30 天后过期的持久 cookie（sessionid 是会话 cookie，不落盘下次就没了）。"""
    到 = int(time.time()) + 30 * 86400
    改 = []
    for c in 页.取cookie():
        域 = str(c.get("domain") or "").lstrip(".")
        if not _属于抖音域(域):
            continue
        if c.get("name") not in 要的键:
            continue
        改.append({
            "name": c["name"], "value": c.get("value"),
            "domain": c.get("domain"), "path": c.get("path") or "/",
            "secure": bool(c.get("secure")), "httpOnly": bool(c.get("httpOnly")),
            "sameSite": c.get("sameSite") if c.get("sameSite") in ("Strict", "None") else "Lax",
            "expires": 到,
        })
    if not 改:
        return 0
    页.设cookie(改)
    return len(改)


def 点登录(页):
    """找「登录」按钮、真鼠标点、看弹层开没开，最多 3 轮。返回 True=弹层开了。"""
    for _ in range(3):
        位 = 页.求值(_JS找登录)
        if not 位:
            return False
        页.点(位["x"], 位["y"])
        页.等(1.5)
        if 页.求值(_JS有扫码):
            return True
    return False


def 扫码(资料目录, 等秒=300, 截图="", 只读=False):
    """主流程。返回 dict（同 扫码登录.mjs 的输出）。"""
    if not 资料目录:
        return {"ok": False, "说明": "缺 --profile（浏览器资料目录）"}
    try:
        # 扫码那一次要能看见窗口；--只读 只捞 cookie，走无头。
        with cdp.浏览器(资料目录=资料目录, headless=只读, UA=UA) as 页:
            print("[登录] 用哪个浏览器：" + (页.浏览器路径 or "（自带）") + "｜" + 页.浏览器说明,
                  file=sys.stderr, flush=True)
            cookie = 读cookie(页)
            if not cookie.get("sessionid"):
                if 只读:
                    return {"ok": False, "已登录": False, "cookie": cookie,
                            "browser": 页.浏览器路径 or "（自带）",
                            "说明": "profile 里没有 sessionid（这个资料目录还没登录过）"}
                页.导航("https://www.douyin.com/", 到超时=60)
                页.等(2.5)
                if not 页.求值(_JS有扫码):
                    if not 点登录(页):
                        print("[登录] 点了 3 次都没打开登录弹层（页面可能改版，人在窗口里点一下）",
                              file=sys.stderr, flush=True)
                if 截图:
                    页.截屏(截图)
                截止 = time.time() + 等秒
                while time.time() < 截止 and not cookie.get("sessionid"):
                    页.等(2)
                    cookie = 读cookie(页)
            if cookie.get("sessionid"):
                昵称 = ""
                try:
                    回 = 页.求值(
                        "fetch('/aweme/v1/web/user/profile/self/?device_platform=webapp&aid=6383',"
                        "{credentials:'include'}).then(r=>r.json())",
                        awaitPromise=True, 到超时=15)
                    if isinstance(回, dict):
                        昵称 = str((回.get("user") or {}).get("nickname") or "")
                except Exception:                                # noqa: BLE001
                    pass
                try:
                    钉 = 钉住(页)
                except Exception as e:                            # noqa: BLE001
                    print("[登录] 钉持久 cookie 没成功（不影响这次写入）：" + str(e),
                          file=sys.stderr, flush=True)
                    钉 = 0
                # 关窗前（with 退出会关浏览器）返回结果
                return {"ok": True, "已登录": True, "昵称": 昵称, "cookie": cookie,
                        "截图": 截图 or "", "持久化": 钉,
                        "browser": 页.浏览器路径 or "（自带）", "说明": "拿到登录态（sessionid 在）"}
            return {"ok": False, "已登录": False, "cookie": cookie, "截图": 截图 or "",
                    "browser": 页.浏览器路径 or "（自带）",
                    "说明": (("等了 %d 秒还没扫上（或卡在验证码）" % 等秒) if 等秒
                             else "没扫（没给 --等 秒数）")}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "已登录": False,
                "说明": "浏览器那一步出错：" + str(e)[:200]}


def main(argv=None):
    a = argparse.ArgumentParser(description="抖音扫码登录（纯 Python CDP）")
    a.add_argument("--profile", required=True, help="浏览器资料目录")
    a.add_argument("--截图", default="", help="把登录页截成 PNG 存这儿")
    a.add_argument("--等", type=int, default=0, help="等扫码多少秒（默认 0，只读模式用）")
    a.add_argument("--只读", action="store_true", help="不开页面，只从 profile 里抓现有 cookie")
    o = a.parse_args(argv)
    答 = 扫码(o.profile, 等秒=(0 if o.只读 else o.等), 截图=o.截图, 只读=o.只读)
    print(json.dumps(答, ensure_ascii=False, indent=1))
    sys.exit(0 if 答.get("ok") else 1)


if __name__ == "__main__":
    main()
