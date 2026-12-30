#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cdp.py —— 纯 Python 的 Chrome DevTools Protocol 客户端（替代 node/puppeteer）。

为什么有这份
-------------------------------------------------------------------------------
抖音的「登录 / 发私信 / 认人 / 刷视频」要走浏览器（网页版没有能直接用的 HTTP 口）。
原实现用 node + puppeteer 驱动浏览器，本机还得单独放一份 node（便携包 150MB）。
但 puppeteer 本质上只是「CDP 的驱动」——而 CDP 就是 WebSocket + JSON。
Python 这边 `websockets` 已经装了，于是这一份把 puppeteer 的活全接下：
起浏览器、连 DevTools WebSocket、发 CDP 命令、读 cookie、点鼠标、截图、喂网络回执。

设计原则
-------------------------------------------------------------------------------
· **零 node、零 puppeteer**：只用 `/usr/bin/python3` + `websockets` + 标准库。
· **先用系统浏览器**（deepin 自带那份），找不到才自己找 puppeteer 自带的 Chromium
  （通常没有；真没有就如实报错，不假装）。
· 同步接口（websockets.sync），调用方当普通函数用，不碰 asyncio。

用法
-------------------------------------------------------------------------------
    from cdp import 浏览器
    with 浏览器(资料目录="/path/profile", headless=True) as 页:
        print(页.求值("document.title"))
        print(页.取cookie())

对照：本模块 = 找浏览器.mjs + puppeteer.launch + page.evaluate/mouse/screenshot/cookies。
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

# 本机 CDP 端口直连：别被系统/环境代理（如 127.0.0.1:38845）截走
try:
    from direct import 直连 as _直连
except ImportError:                       # 直接跑本文件时 OneBot 还没进 sys.path
    import sys as _sys
    _b = os.path.dirname(os.path.abspath(__file__))
    while _b != os.path.dirname(_b) and not os.path.isfile(os.path.join(_b, "OneBot", "direct.py")):
        _b = os.path.dirname(_b)
    _sys.path.insert(0, os.path.join(_b, "OneBot"))
    from direct import 直连 as _直连

try:
    from websockets.sync.client import connect as _ws_connect
except Exception:                                                # noqa: BLE001
    _ws_connect = None


# ================================================================ 找浏览器（照 找浏览器.mjs）
def _玲珑的浏览器():
    """玲珑装的那几个版本里挑最新的一份（路径 /var/lib/linglong/layers/<哈希>/files/share/browser/browser）。"""
    根 = "/var/lib/linglong/layers"
    try:
        层们 = [os.path.join(根, n) for n in os.listdir(根)]
    except OSError:
        return []
    有 = []
    for 层 in 层们:
        if not os.path.isdir(层):
            continue
        可执行 = os.path.join(层, "files/share/browser/browser")
        if os.path.exists(可执行):
            try:
                时 = os.stat(可执行).st_mtime
            except OSError:
                时 = 0
            有.append((时, 可执行))
    有.sort(reverse=True)                                        # mtime 最新优先
    return [x[1] for x in 有]


def 候选们():
    """系统里所有「能当浏览器用」的可执行文件，按平台给候选（照 找浏览器.mjs）。"""
    if os.name == "nt":
        return [
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                         "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(x86)", r"C:\Program Files (x86)"),
                         "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""),
                         "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                         "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    if sys.platform == "darwin":
        return [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    return _玲珑的浏览器() + [
        "/opt/apps/org.deepin.browser/files/share/browser/browser",
        "/usr/bin/deepin-browser",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/microsoft-edge",
        "/usr/bin/microsoft-edge-stable",
        "/usr/bin/brave-browser",
        "/opt/google/chrome/chrome",
        "/snap/bin/chromium",
    ]


def 找浏览器():
    """挑一个浏览器。返回 (路径, 说明)。路径空串 = 没找到系统浏览器。

    环境变量 DOUYIN_BROWSER 优先级最高（人想指定别的就设它）。
    """
    指定 = str(os.environ.get("DOUYIN_BROWSER") or "").strip()
    if 指定:
        if os.path.isfile(指定):
            return 指定, "按 DOUYIN_BROWSER 指定的"
        return "", "DOUYIN_BROWSER 指的路径不存在：" + 指定
    for 路 in 候选们():
        try:
            if os.path.isfile(路):
                return 路, "系统浏览器"
        except OSError:
            continue
    # PATH 上现成的浏览器（Win/macOS/Linux 通用兜底）
    for 名 in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        找到 = shutil.which(名)
        if 找到:
            return 找到, "PATH 上的浏览器"
    return "", "没找到系统浏览器"


# ================================================================ 启动参数（照 启动选项）
def 启动参数(headless, 资料目录, 宽=1440, 高=900, 端口=None):
    """起浏览器要带的参数（照 启动选项）。返回 (可执行, 参数list, 挑了)。

    · --no-sandbox：玲珑那份浏览器在沙箱外跑时自带 sandbox 常起不来（本机自用、自己的 profile，可接受）。
    · --disable-ipv6：抖音走 IPv6 会被中途掐断（TLS unexpected eof），强制 IPv4。
    """
    可执行, 说明 = 找浏览器()
    if not 可执行:
        raise RuntimeError("没找到系统浏览器：" + 说明)
    参 = [可执行]
    if not headless:
        参.append("--start-maximized")
    参 += [
        "--no-first-run", "--no-default-browser-check",
        "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
        "--disable-blink-features=AutomationControlled",
        "--disable-ipv6", "--enable-features=HappyEyeballsV3",
        "--user-data-dir=" + 资料目录,
    ]
    if headless:
        参.append("--headless=new")
        参.append("--window-size=%d,%d" % (宽, 高))
    if 端口:
        参.append("--remote-debugging-port=%d" % 端口)
    return 可执行, 参, (可执行, 说明)


def _空闲端口():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ================================================================ CDP 客户端
class 浏览器:
    """一个浏览器实例 + 一个页面会话。with 语句用，退出自动关浏览器。

    对应 puppeteer.launch + browser.pages()[0] + page。
    """

    def __init__(self, 资料目录, headless=True, 宽=1440, 高=900, 超时=60, UA=None):
        self.资料目录 = 资料目录
        self.端口 = _空闲端口()
        self._id = 0
        self._事件s = []          # 捕获的 CDP 事件（网络请求/响应回执）
        self._抓 = set()          # 要捕获的事件 method 名
        self._ws = None
        self._进程 = None
        os.makedirs(资料目录, exist_ok=True)
        if _ws_connect is None:
            raise RuntimeError("没有 websockets 库（websockets.sync.client）—— 装：pip install websockets")
        可执行, 参, (路径, 说明) = 启动参数(headless, 资料目录, 宽, 高, self.端口)
        self.浏览器路径 = 路径
        self.浏览器说明 = 说明
        self._日志 = tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False)
        环境 = dict(os.environ)
        if os.name == "posix" and "DISPLAY" not in 环境 and sys.platform != "darwin":
            环境["DISPLAY"] = ":0"   # Linux X11 显示；Win/macOS 不设
        self._进程 = subprocess.Popen(
            参, stdout=self._日志, stderr=subprocess.STDOUT, env=环境)
        self._等就绪(超时)
        # 连页面 WebSocket
        页面 = self._页面们()
        if not 页面:
            # 没有页面就新建一个
            self._新建页面()
            页面 = self._页面们()
        self._ws = _ws_connect(页面[0]["webSocketDebuggerUrl"], max_size=None,
                               open_timeout=15)
        self.命令("Page.enable")
        self.命令("Runtime.enable")
        if headless:
            # 关键：无头下必须设 device metrics，否则 getBoundingClientRect 坐标
            # 跟 Input.dispatchMouseEvent 点击坐标对不齐 → 点击点偏 → 写接口不触发。
            # （puppeteer 的 defaultViewport 底层就是这个；之前只设 --window-size 不够。）
            try:
                self.命令("Emulation.setDeviceMetricsOverride", {
                    "width": int(宽), "height": int(高), "deviceScaleFactor": 1, "mobile": False})
            except Exception:                                # noqa: BLE001
                pass
        if UA:
            self.命令("Network.enable")
            self.命令("Network.setUserAgentOverride", {"userAgent": UA})

    # ---- 起/连 ----
    def _等就绪(self, 超时):
        截止 = time.time() + 超时
        while time.time() < 截止:
            if self._进程.poll() is not None:
                self._日志.flush()
                with open(self._日志.name, encoding="utf-8", errors="replace") as _f: tail = _f.read()[-400:]
                raise RuntimeError("浏览器起不来（进程退了）：" + tail)
            try:
                _直连.open("http://127.0.0.1:%d/json/version" % self.端口, timeout=1)
                return
            except Exception:                                    # noqa: BLE001
                time.sleep(0.3)
        raise RuntimeError("浏览器 CDP 端口 %d 等 %.0fs 没就绪" % (self.端口, 超时))

    def _页面们(self):
        try:
            全 = json.load(_直连.open("http://127.0.0.1:%d/json" % self.端口, timeout=3))
        except Exception:                                        # noqa: BLE001
            return []
        return [t for t in 全 if t.get("type") == "page"]

    def _新建页面(self, url="about:blank"):
        try:
            _直连.open(
                "http://127.0.0.1:%d/json/new?%s" % (self.端口, url),
                data=b"", timeout=5)
        except Exception:                                        # noqa: BLE001
            pass

    # ---- CDP 命令 ----
    def 命令(self, method, params=None):
        self._id += 1
        mid = self._id
        self._ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            消 = json.loads(self._ws.recv())
            if 消.get("id") == mid:
                if "error" in 消:
                    raise RuntimeError("%s 失败：%s" % (method, 消["error"]))
                return 消.get("result")
            m = 消.get("method")
            if m in self._抓:
                self._事件s.append(消)

    # ---- 高层封装（对应 puppeteer 的 page.*）----
    def 导航(self, url, 到超时=60):
        """page.goto：导航并等 load（domcontentloaded 级别即可）。"""
        self.命令("Page.navigate", {"url": url})
        截止 = time.time() + 到超时
        while time.time() < 截止:
            try:
                r = self.命令("Runtime.evaluate", {
                    "expression": "document.readyState", "returnByValue": True})
                if r.get("result", {}).get("value") in ("interactive", "complete"):
                    return True
            except Exception:                                    # noqa: BLE001
                pass
            time.sleep(0.3)
        return False

    def 求值(self, 表达式, awaitPromise=True, 到超时=None):
        """page.evaluate：在页面里跑 JS，返回 returnByValue 的结果。"""
        参 = {"expression": 表达式, "returnByValue": True, "awaitPromise": awaitPromise}
        if 到超时:
            参["timeout"] = int(到超时 * 1000)
        r = self.命令("Runtime.evaluate", 参)
        结果 = r.get("result", {})
        if r.get("exceptionDetails"):
            raise RuntimeError("JS 异常：%s" % json.dumps(r.get("exceptionDetails"), ensure_ascii=False)[:300])
        return 结果.get("value")

    def 点(self, x, y):
        """page.mouse.click：真鼠标点（按下+抬起）。"""
        self.命令("Input.dispatchMouseEvent", {"type": "mousePressed", "x": int(x), "y": int(y),
                                              "button": "left", "clickCount": 1})
        self.命令("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": int(x), "y": int(y),
                                              "button": "left", "clickCount": 1})

    def 移(self, x, y, 步=6):
        """page.mouse.move：分几步移到 (x,y)（hover 出菜单用）。"""
        for i in range(1, int(步) + 1):
            self.命令("Input.dispatchMouseEvent", {"type": "mouseMoved",
                                                  "x": int(x * i / 步), "y": int(y * i / 步)})

    def 回车(self):
        """page.keyboard.press('Enter')。"""
        self.按键("Enter", "Enter", 13)

    def 打字逐字(self, 文本, 延时=0.08):
        """page.keyboard.type：逐字敲（发 char 事件）—— 触发 @ 成员面板等靠键盘事件的地方用。"""
        import time as _t
        for ch in str(文本):
            self.命令("Input.dispatchKeyEvent", {"type": "char", "text": ch, "unmodifiedText": ch})
            if 延时:
                _t.sleep(float(延时))

    def 组合键(self, 修饰键们, key, code=None, vk=0):
        """组合键（如 Shift+Enter / Ctrl+A）。修饰键们 例：['Shift'] 或 ['Control']。"""
        mod = 0
        for m in 修饰键们:
            mod |= {"Alt": 1, "Control": 2, "Meta": 4, "Shift": 8}.get(m, 0)
        for m in 修饰键们:
            self.命令("Input.dispatchKeyEvent", {"type": "keyDown", "key": m,
                 "code": m + "Left", "windowsVirtualKeyCode": 16 if m == "Shift" else (17 if m == "Control" else 0),
                 "modifiers": mod})
        self.命令("Input.dispatchKeyEvent", {"type": "keyDown", "key": key, "code": code or key,
                                            "windowsVirtualKeyCode": int(vk), "modifiers": mod})
        self.命令("Input.dispatchKeyEvent", {"type": "keyUp", "key": key, "code": code or key,
                                            "windowsVirtualKeyCode": int(vk), "modifiers": mod})
        for m in 修饰键们:
            self.命令("Input.dispatchKeyEvent", {"type": "keyUp", "key": m,
                 "code": m + "Left", "windowsVirtualKeyCode": 16 if m == "Shift" else (17 if m == "Control" else 0)})

    def 按键(self, key, code=None, vk=0):
        """page.keyboard.press(key)：按一下某个键（ArrowDown/Escape/Enter…）。"""
        for t in ("keyDown", "keyUp"):
            self.命令("Input.dispatchKeyEvent", {"type": t, "key": key, "code": code or key,
                                                "windowsVirtualKeyCode": int(vk),
                                                "nativeVirtualKeyCode": int(vk)})

    def 打字(self, 文本):
        """往当前焦点输入文本（Input.insertText，等价 puppeteer 的 page.keyboard.type 的插入）。"""
        self.命令("Input.insertText", {"text": 文本})

    def 上传文件(self, 选择器, 文件们):
        """往匹配选择器的 <input type=file> 塞本地文件（DOM.setFileInputFiles）。

        抖音私信页的上传控件是隐藏的 input[type=file]（semi-upload-hidden-input，
        multiple），直接 setFileInputFiles 会触发前端的 change → 上传 → 出现「发送(N)」
        待发附件按钮。文件们传绝对路径列表。返回 nodeId 便于排查。
        """
        import os
        文件们 = [os.path.abspath(str(f)) for f in (文件们 or ()) if f]
        if not 文件们:
            return None
        self.命令("DOM.enable")
        doc = self.命令("DOM.getDocument", {"depth": -1})
        q = self.命令("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": 选择器})
        node = q.get("nodeId")
        if not node:
            raise RuntimeError("找不到上传控件 %s（页面可能改版了）" % 选择器)
        self.命令("DOM.setFileInputFiles", {"nodeId": node, "files": 文件们})
        return node

    def 滚(self, x=640, y=400, dy=800):
        self.命令("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y,
                                              "deltaX": 0, "deltaY": dy})

    def 截屏(self, 路径, 类型="png", 质量=None, 裁剪=None):
        """page.screenshot：整页或区域(裁剪={x,y,width,height})截图。类型 png/jpeg。"""
        import base64
        参 = {"format": 类型}
        if 类型 == "jpeg" and 质量:
            参["quality"] = int(质量)
        if 裁剪:
            参["clip"] = {"x": 裁剪["x"], "y": 裁剪["y"],
                         "width": 裁剪["width"], "height": 裁剪["height"], "scale": 1}
        r = self.命令("Page.captureScreenshot", 参)
        with open(路径, "wb") as f:
            f.write(base64.b64decode(r.get("data") or ""))
        return 路径

    def 取cookie(self):
        """**整个 cookie 库**的 cookie（浏览器级 Storage.getCookies，跟当前在哪一页无关）。"""
        r = self.命令("Storage.getCookies")
        return r.get("cookies") or []

    def 设cookie(self, cookies):
        self.命令("Storage.setCookies", {"cookies": cookies})

    def 设cookie逐条(self, 名, 值, 域, url=None, 到=None):
        """逐条 Network.setCookie（puppeteer browser.setCookie 底层就是这个）。
        实测 CDP Storage.setCookies 偶发「静默不落地」，逐条 Network.setCookie 更可靠。"""
        p = {"name": 名, "value": str(值), "domain": 域, "path": "/",
             "secure": True, "httpOnly": True, "sameSite": "Lax"}
        if url:
            p["url"] = url
            p.pop("domain", None)
        if 到:
            p["expires"] = int(到)
        return self.命令("Network.setCookie", p)

    def 等(self, 秒):
        time.sleep(秒)

    def 抓网络(self):
        """开网络事件捕获（请求/响应），供 点赞/评论 等写操作核接口回执。"""
        self._抓 = {"Network.requestWillBeSent", "Network.responseReceived"}
        self._事件s = []
        self.命令("Network.enable")

    def 泵(self):
        """把 WS 里已缓冲的事件读进 _事件s（发个轻量命令顺带 drain 一下）。"""
        try:
            self.命令("Runtime.evaluate", {"expression": "1", "returnByValue": True})
        except Exception:                                        # noqa: BLE001
            pass
        return self._事件s

    def 取事件(self):
        出 = self._事件s
        self._事件s = []
        return 出

    def 响应体(self, requestId):
        try:
            r = self.命令("Network.getResponseBody", {"requestId": requestId})
        except Exception:                                        # noqa: BLE001
            return ""
        b = r.get("body") or ""
        if r.get("base64Encoded"):
            import base64
            try:
                return base64.b64decode(b).decode("utf-8", "replace")
            except Exception:                                    # noqa: BLE001
                return ""
        return b

    # ---- 收尾 ----
    def 关(self):
        try:
            if self._ws:
                self._ws.close()
        except Exception:                                        # noqa: BLE001
            pass
        self._ws = None
        try:
            if self._进程 and self._进程.poll() is None:
                self._进程.terminate()
                try:
                    self._进程.wait(timeout=5)
                except Exception:                                # noqa: BLE001
                    self._进程.kill()
        except Exception:                                        # noqa: BLE001
            pass
        try:
            self._日志.close()
            os.unlink(self._日志.name)
        except Exception:                                        # noqa: BLE001
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.关()
        return False


if __name__ == "__main__":
    # 自检：起浏览器 → evaluate → 关
    prof = tempfile.mkdtemp(prefix="cdp自检_")
    with 浏览器(资料目录=prof, headless=True) as 页:
        print("浏览器：", 页.浏览器路径, "|", 页.浏览器说明)
        print("2+3 =", 页.求值("2+3"))
        print("UA =", 页.求值("navigator.userAgent"))
        print("cookie 库条数 =", len(页.取cookie()))
    shutil.rmtree(prof, ignore_errors=True)
    print("✅ cdp.py 自检通过")
