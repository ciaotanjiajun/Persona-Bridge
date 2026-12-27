#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""登录态页.py —— 把 账号信息.yaml 里那份已验证有效的 cookie 注进浏览器资料（纯 Python CDP 版）。

替代 注登录态.mjs + node/puppeteer。为什么需要：浏览器那条路（点赞/收藏/评论/弹幕）走的是
profile，若 profile 没登录（游客），前端乐观变蓝服务端照样丢。所以起一次浏览器、把 yaml 的
cookie 逐条注进 profile、读回验一下、再用 profile/self 核是否真登录。

⚠️ CDP `Storage.setCookies` 偶发「静默不落地」（原 mjs 踩过：构造 9 条写进 0 条）。这里用
puppeteer 同款的 `Network.setCookie`（逐条、带 url）——更可靠。

用法（一般由 浏览器登录态.py 调，不手敲）：
    python3 登录态页.py --profile <dir> --cookie <json文件> [--有头]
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


def 注入(资料目录, cookie路, 有头=False):
    """把 cookie 注进 profile，返回结果 dict（同 注登录态.mjs 的 `说()`）。"""
    结果 = {"ok": False, "browser": "", "写入": [], "login": None, "说明": ""}
    if not 资料目录 or not cookie路:
        return {**结果, "说明": "缺 --profile 或 --cookie"}
    try:
        with open(cookie路, encoding="utf-8") as f:
            原始 = json.load(f) or {}
    except Exception as e:                                        # noqa: BLE001
        return {**结果, "说明": "读 cookie 文件失败：" + str(e)}
    到 = int(time.time()) + 30 * 86400
    try:
        页器 = cdp.浏览器(资料目录=资料目录, headless=not 有头, UA=UA)
    except Exception as e:                                        # noqa: BLE001
        return {**结果, "说明": "浏览器起不来：" + str(e)[:200]}
    结果["浏览器"] = 页器.浏览器路径
    try:
        页器.命令("Network.enable")
        页器.导航("https://www.douyin.com/", 到超时=60)
        页器.等(2.5)
        # 逐条 Network.setCookie（puppeteer browser.setCookie 底层）—— 用 url 形式逐条写两域
        for 名, 值 in 原始.items():
            if not 值:
                continue
            for 域url in ("https://www.douyin.com/", "https://douyin.com/"):
                try:
                    r = 页器.设cookie逐条(名, 值, "www.douyin.com", url=域url, 到=到)
                    行 = 名 + "@" + 域url
                    if isinstance(r, dict) and r.get("success") is False:
                        行 += " ✗" + str(r.get("error") or "")[:50]
                    结果["写入"].append(行)
                except Exception as e:                            # noqa: BLE001
                    结果["写入"].append(名 + "@" + 域url + " ✗ " + str(e)[:50])
        # 读回验：库里到底有没有 sessionid 等
        现有 = 页器.取cookie()
        结果["读回"] = [c.get("name") + "@" + str(c.get("domain"))
                       for c in 现有 if c.get("name") in
                       ("sessionid", "sessionid_ss", "sid_tt", "uid_tt", "odin_tt")]
        页器.导航("https://www.douyin.com/", 到超时=60)
        页器.等(4)
        登 = 页器.求值(
            "fetch('/aweme/v1/web/user/profile/self/?device_platform=webapp&aid=6383',{credentials:'include'})"
            ".then(r=>r.json()).then(j=>({status_code:j.status_code,"
            "昵称:j.user&&j.user.nickname,uid:j.user&&j.user.uid}))"
            ".catch(e=>({错:String(e).slice(0,120)}))",
            awaitPromise=True, 到超时=20)
        结果["登录"] = 登 if isinstance(登, dict) else {"错": "非字典"}
        _码 = 结果["登录"].get("status_code")
        结果["ok"] = (_码 is not None and int(_码) == 0 and bool(结果["登录"].get("uid")))
        结果["说明"] = ("已登录：" + str(结果["登录"].get("昵称"))) if 结果["ok"] else \
            ("注了 cookie 还是未登录（status_code=%s）" % 结果["登录"].get("status_code"))
    except Exception as e:                                        # noqa: BLE001
        结果["说明"] = str(e)[:200]
    finally:
        页器.关()
    return 结果


def main(argv=None):
    a = argparse.ArgumentParser(description="注登录态进浏览器资料（纯 Python CDP）")
    a.add_argument("--profile", required=True)
    a.add_argument("--cookie", required=True)
    a.add_argument("--有头", action="store_true")
    o = a.parse_args(argv)
    答 = 注入(o.profile, o.cookie, 有头=o.有头)
    print(json.dumps(答, ensure_ascii=False, indent=1))
    sys.exit(0 if 答.get("ok") else 1)


if __name__ == "__main__":
    main()
