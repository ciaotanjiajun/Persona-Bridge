"""本机/直连 HTTP 的唯一定义（协议端共用）：不走系统代理，可选 IPv4-only。

桌面环境里 http_proxy 常被写成 127.0.0.1:xxxx，回环/本机投递走代理只会 502；
部分平台的出站还要求只连 IPv4。所有协议端共用这一份，不再各写一个 opener。
"""

import urllib.request

直连 = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def 直连_opener(*handlers):
    """带额外 handler 的直连 opener（如仅 IPv4 的 HTTPSHandler）。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), *handlers)


def 发送POST(地址, 数据, 超时=8, opener=None):
    """向本机回环地址 POST 一段 bytes，返回响应体。默认用直连 opener。"""
    req = urllib.request.Request(
        地址, data=数据,
        headers={"Content-Type": "application/json"}, method="POST")
    with (opener or 直连).open(req, timeout=超时) as r:
        return r.read()
