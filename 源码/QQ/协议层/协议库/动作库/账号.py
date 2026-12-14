#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""account.py —— QQ 账号/资料/凭据动作（Python 常变层）。

状态/凭据类走 Rust 原语（不变）；签名/资料/点赞等造包在 Python 编排（常变）。
"""

from 解树 import 树
import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def 取状态(原, params):
    """get_status：载荷健康 + 账号 + 计数。"""
    时刻 = int(原.调("启动时刻") or 0)
    import time
    # 真实登录态：以前硬编码 True，跟心跳(钩.登录态) 对不上，排查时互相矛盾
    登录 = {}
    try:
        登录 = 原.调("登录态") or {}
    except Exception:                              # noqa: BLE001
        登录 = {}
    在线 = bool(登录.get("loggedIn")) if 登录 else True
    # 计数：收发包（从钩子或协议端拿，拿不到就 0）
    计数 = {}
    try:
        计数 = 原.调("计数") or {}
    except Exception:
        pass
    if not isinstance(计数, dict):
        计数 = {}
    return _好({
        "online": 在线, "good": True, "status": "ok",
        "loggedIn": 在线,
        "app_name": "qq-protocol", "app_version": "py-actions",
        "账号": 原.调("取自己账号"),
        "昵称": 原.调("昵称"),
        "消息源": 原.调("消息源"),
        "uptime": int(time.time()) - 时刻,
        "健康": 在线,
        "日志级别": "常规",
        "最后收包": 0,
        "计数": {"收包": 计数.get("收包", 0),
                  "发包": 计数.get("发包", 0),
                  "收到字节": 计数.get("收到字节", 0)},
    })


def 取登录信息(原, params):
    """get_login_info：user_id + nickname。"""
    return _好({"user_id": int(原.调("取自己账号") or 0), "nickname": 原.调("昵称")})


def 取自己资料(原, params):
    """get_self_info —— 登录账号资料（OneBot v11）。

    走 0xfe1_2 取自己详细资料，取不到就回退登录基础信息。字段名对齐 OneBot。
    """
    自己 = int(原.调("取自己账号") or 0)
    基础 = {"user_id": 自己, "nickname": 原.调("昵称") or ""}
    try:
        uid = 原.调("取uid", {"uin": 自己}) or ""
        if not uid:
            return _好(基础)
        体 = 造.拼(造.字节段(1, 文本=uid))
        包 = 造.构造Oidb(0xfe1, 2, 体, 1)
        r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
        if r.get("业务码", 0) == 0:
            资料 = _线转字典(原, r.get("正文_hex", "")) or {}
            # 把常见资料字段并进基础，缺的保留基础值
            for k in ("nickname", "sex", "age", "level", "city", "country",
                      "province", "sign", "生日", "性别", "年龄", "等级", "签名"):
                if k in 资料 and 资料[k] not in (None, ""):
                    基础[k] = 资料[k]
    except Exception:                                            # noqa: BLE001
        pass  # 取详细资料失败不致命，回退基础信息
    return _好(基础)


def 取版本信息(原, params):
    """get_version_info。"""
    return _好({"app_name": "qq-protocol", "app_version": "py-actions",
                "protocol_version": "v11", "app_full_name": "QQ 协议端（Python 动作层）"})


def 取cookie(原, params):
    """get_cookies：某域名的 cookie 串（凭据逻辑在 Rust 原语）。"""
    域名 = params.get("domain") or params.get("域名") or ""
    r = 原.调("换cookie罐", {"域名": 域名})
    罐 = r.get("罐") or {}
    if not 罐:
        return _错(1404, "拿不到 %s 的 cookie" % 域名)
    串 = r.get("串") or ""
    return _好({"cookies": 串})


def 取令牌(原, params):
    """get_csrf_token / get_bkn：算 g_tk。"""
    域名 = params.get("domain") or params.get("域名") or ""
    r = 原.调("换cookie罐", {"域名": 域名})
    罐 = r.get("罐") or {}
    skey = 罐.get("skey") or ""
    if not skey:
        return _错(1404, "没有 skey")
    return _好({"token": 原.调("算令牌", {"skey": skey})})


def 取凭据(原, params):
    """get_credentials：cookie + csrf + bkn + 客户端密钥。"""
    域名 = params.get("domain") or params.get("域名") or ""
    r = 原.调("换cookie罐", {"域名": 域名})
    罐 = r.get("罐") or {}
    if not 罐:
        return _错(1404, "拿不到凭据")
    skey = 罐.get("skey") or ""
    pskey = 罐.get("p_skey") or ""
    密 = 原.调("客户端密钥") or [None, None]
    return _好({
        "cookies": r.get("串"), "csrf": 原.调("算令牌", {"skey": skey}),
        "bkn_p": 原.调("算令牌", {"skey": pskey}),
        "键号": 密[0], "密钥": 密[1],
    })


def 设个性签名(原, params):
    """set_self_longnick：改个性签名。"""
    内容 = params.get("long_nick", params.get("longnick", params.get("content"))) or ""
    if not 内容:
        return _错(1400, "缺 content")
    体 = 造.拼(造.字节段(1, 文本=内容))
    return 造.发解析(原, 0x8A, 0, 体)


def 点赞(原, params):
    """send_like：点赞。"""
    目标 = params.get("user_id") or 0
    次数 = int(params.get("times") or 1)
    if not 目标:
        return _错(1400, "缺 user_id")
    uid = 原.调("查uid", {"uin": 目标}) or ""
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 目标)
    包 = 造.构造点赞(uid, 次数)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def _获赞uid(原, 号):
    """user_id → uid；号为空取自己。对应 Rust 取uid/取自己账号。"""
    自己 = int(原.调("取自己账号") or 0)
    目标 = 号 if 号 else 自己
    uid = 原.调("取uid", {"uin": 目标}) or ""
    return 目标, uid, (目标 == 自己)


def 取获赞(原, params):
    """get_profile_like：名片获赞 GetLike 0x7ed（自己 sub=13 / 别人 sub=12）。"""
    号 = int(params.get("user_id") or 0)
    _, uid, 查自己 = _获赞uid(原, 号)
    if not uid:
        return _错(1400, "不知道这个人的 uid")
    start = int(params.get("start") or 0)
    count = int(params.get("count") or 10)
    包 = 造.构造取获赞(uid, start, count, 查自己)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "获赞查询被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    return _好(根)


def 获赞列表(原, params):
    """get_like_list：0xfd5_13/0xfd5_12，摊平成 [{user_id,uid,times,time}]。"""
    号 = int(params.get("user_id") or 0)
    _, uid, 查自己 = _获赞uid(原, 号)
    if not uid:
        return _错(1400, "不知道这个人的 uid")
    start = int(params.get("start") or 0)
    count = int(params.get("count") or 100)
    包 = 造.构造取获赞(uid, start, count, 查自己)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0, "裸": True})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码"), "获赞列表被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    # 摊平：#4 正文 → #1[] 按天分桶 → #4[] 明细 {#1 uid,#2 次数,#3 时间}
    名单 = []
    正文 = 根.取子(4)
    if 正文:
        for 桶 in 正文.重复(1):
            if not isinstance(桶, 树):
                continue
            for 明 in 桶.重复(4):
                if not isinstance(明, 树):
                    continue
                名单.append({
                    "uid": 明.取string(1) or "",
                    "times": 明.取varint(2) or 0,
                    "time": 明.取varint(3) or 0,
                })
    return _好(名单)




# ================================================================ 账号剩余域（对应 Rust actions/account.rs 缺口）

def 账号清单(原, _params):
    """get_account_list。"""
    自己 = 原.调("取自己账号") or ""
    昵 = 原.调("昵称") or ""
    return _好([{"标签": 昵, "uin": 自己, "本协议端": True}])


def 退出登录(原, params):
    """logout —— 跑 宿主层/退出.sh。"""
    import subprocess
    目标 = params.get("account") or (原.调("取自己账号") or "")
    if not 目标:
        return _错(1400, "不知道要退哪个号：协议端还没学到自己的账号，请传 account")
    忘掉 = bool(params.get("forget") if params.get("forget") is not None else True)
    命令 = ["sh", "/home/Rinagi/Downloads/Bot/连接/QQ/宿主层/退出.sh", str(目标)]
    if 忘掉:
        命令.append("--清登录")
    try:
        出 = subprocess.run(命令, capture_output=True, text=True)
    except Exception as e:                                        # noqa: BLE001
        return _错(1500, "退出脚本跑不起来：%s" % e)
    码 = 出.returncode
    输出 = (出.stdout + 出.stderr).strip().split("\n")
    return {"status": "ok" if 码 == 0 else "failed",
            "retcode": 0 if 码 == 0 else 1500,
            "message": "" if 码 == 0 else "退出没干净，看 data.输出",
            "data": {"account": 目标, "输出": 输出}}


def 解密钥匙(原, params):
    """request_decrypt_key —— 0xcde_2。"""
    salt = params.get("db_salt") or ""
    if not salt:
        return _错(1400, "request_decrypt_key 要 db_salt")
    info = 造.拼(造.字节段(1, 文本=salt))
    段 = [造.字节段(2, 数据=info)]
    sd = params.get("session_data")
    if sd:
        try:
            段.append(造.字节段(10, 数据=bytes.fromhex(sd)))
        except Exception:                                         # noqa: BLE001
            pass
    包 = 造.构造Oidb(0xcde, 2, 造.拼(*段), 0)
    return 原.调("发包解析", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})


def 设资料(原, params):
    """set_qq_profile —— 0x112a_2。串表 nickname/personal_note、整表 sex。"""
    自己 = int(原.调("取自己账号") or 0)
    if not 自己:
        return _错(1500, "还不知道自己的账号")
    串表 = []
    for 号, 名 in ((20002, "nickname"), (102, "personal_note")):
        if 名 in params and params.get(名) is not None:
            值 = str(params.get(名))
            条 = 造.拼(造.变长(1, 号), 造.字节段(2, 文本=值))
            串表.append(造.字节段(2, 数据=条))
    整表 = []
    if params.get("sex") is not None:
        条 = 造.拼(造.变长(1, 31000), 造.变长(2, params.get("sex") or 0))
        整表.append(造.字节段(3, 数据=条))
    if not 串表 and not 整表:
        return _错(1400, "set_qq_profile 没给任何可改的字段")
    体 = 造.拼(造.变长(1, 自己), *串表, *整表)
    包 = 造.构造Oidb(0x112a, 2, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({"user_id": params.get("user_id"),
                    "nickname": params.get("nickname"),
                    "personal_note": params.get("personal_note")})
    return _错(r.get("业务码", 1), "设资料被拒：%s" % r.get("文案"))


def 设头像(原, params):
    """set_qq_avatar —— highway 上传（cmdId=90）。"""
    路 = params.get("file") or params.get("path") or params.get("image") or ""
    if not 路:
        return _错(1400, "缺 file")
    import 高速通道
    try:
        数据 = 高速通道._readfile(路)
    except Exception as e:                                        # noqa: BLE001
        return _错(1404, "读不到图片：%s" % e)
    ok, 结果 = 高速通道.分片上传(原, 数据, 90)     # cmdId=90 头像
    if not ok:
        return _错(1500, "上传头像失败：%s" % 结果)
    return _好({"uploaded": True, "字节": 结果.get("字节")})


def 设输入状态(原, params):
    """set_input_status —— 构造输入状态。"""
    类 = params.get("chat_type") or 1
    事件 = params.get("event") or 0
    if 类 not in (1, 2) or 事件 not in (0, 1, 2):
        return _错(1400, "chat_type 要 1/2，event 要 0/1/2")
    目标 = params.get("user_id") or 0
    uid = 原.调("取uid", {"uin": 目标}) or ""
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % 目标)
    _包 = 造.构造输入状态(uid, 类, 事件)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) == 0:
        return _好({})
    return _错(r.get("业务码", 1), "设输入状态被拒：%s" % r.get("文案"))


def 取陌生人资料(原, params):
    """get_stranger_info / oidb_fetch_user_profile —— 0xfe1_2。"""
    uin = params.get("user_id") or 0
    if not uin:
        return _错(1400, "缺 user_id")
    uid = 原.调("取uid", {"uin": uin}) or ""
    if not uid:
        return _错(1404, "还不知道 user_id=%s 的 uid" % uin)
    包 = 造.构造取陌生人资料(uid) if hasattr(造, "构造取陌生人资料") else None
    if 包 is None:
        # 0xfe1_2 取资料：body = {1: uid}
        体 = 造.拼(造.字节段(1, 文本=uid))
        包 = 造.构造Oidb(0xfe1, 2, 体, 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "0xfe1_2 取资料失败：%s" % r.get("文案"))
    return _好(_线转字典(原, r.get("正文_hex", "")))


def 点赞或戳一戳(原, params):
    """send_like / group_poke / friend_poke —— 点赞(构造点赞) 或 戳一戳(构造戳一戳)。"""
    动作名 = params.get("_action") or "send_like"
    目标 = params.get("user_id") or 0
    if not 目标:
        return _错(1400, "缺 user_id")
    if 动作名 in ("group_poke", "friend_poke") or "poke" in 动作名:
        if 动作名 == "group_poke" and not params.get("group_id"):
            return _错(1400, "group_poke 要 group_id")
        _包 = 造.构造戳一戳(目标, params.get("group_id"))
    else:
        uid = _获赞uid(原, 目标)[1] or ""   # _获赞uid 返回 (目标, uid, 是否自己) 元组
        if not uid:
            return _错(1404, "还不知道 user_id=%s 的 uid" % 目标)
        次数 = params.get("count") or params.get("times") or 1
        _包 = 造.构造点赞(uid, 次数)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"],
                        "超时": 8.0, "裸": True})
    return _好({"result": r.get("业务码", 0)})


def _线转字典(原, 正文_hex):
    try:
        from 协议核心 import 线消息转字典
        return 线消息转字典(造.解包(正文_hex))
    except Exception:                                            # noqa: BLE001
        return {}


# ================================================================ 注册（OneBot 标准名 + 别名）
动作表 = {
    "get_status": 取状态,
    "get_login_info": 取登录信息,
    "get_self_info": 取自己资料,
    "get_version_info": 取版本信息,
    "get_version": 取版本信息,
    "get_cookies": 取cookie,
    "get_cookies_str": 取cookie,
    "get_csrf_token": 取令牌,
    "get_csrfToken": 取令牌,
    "get_credentials": 取凭据,
    "get_web_credentials": 取凭据,
    "set_self_longnick": 设个性签名,
    "send_like": 点赞或戳一戳,
    "group_poke": 点赞或戳一戳,
    "friend_poke": 点赞或戳一戳,
    "get_profile_like": 取获赞,
    "get_like_list": 获赞列表,
    "get_account_list": 账号清单,
    "logout": 退出登录,
    "request_decrypt_key": 解密钥匙,
    "set_qq_profile": 设资料,
    "set_qq_avatar": 设头像,
    "set_input_status": 设输入状态,
    "get_stranger_info": 取陌生人资料,
    "oidb_fetch_user_profile": 取陌生人资料,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    p = dict(params or {})
    p.setdefault("_action", action)
    return fn(原, p)
