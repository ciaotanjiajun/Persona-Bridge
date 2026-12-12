#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""group_file.py —— QQ 群文件域（Python 常变层）。

对照 Rust actions/group_file.rs。0x6d8（数/空间/列表）/ 0x6d9（发布/转存）/ 0x6d6（上传申请）/
0x6d7（链接/删/改名/移动）/ 0x6d5（目录）/ 0x9060（分享）/ 38524（标签）/ 38004（待办）。
"""

import 造


def _好(data):
    return {"status": "ok", "retcode": 0, "message": "success", "data": data}


def _错(码, 话, data=None):
    return {"status": "failed", "retcode": int(码), "message": 话, "data": data}


def _线转字典(正文_hex):
    try:
        from 协议核心 import 线消息转字典
        return 线消息转字典(造.解包(正文_hex))
    except Exception:                                            # noqa: BLE001
        return {}


def 群文件数(原, params):
    """get_group_file_count —— 0x6d8_2（1752_2）。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    bus_id = params.get("bus_id") or 102
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.变长(3, bus_id))
    包 = 造.构造Oidb(1752, 2, 造.字节段(3, 数据=内), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    子 = 造.解包(next((f.get("值") for f in 根.全部字段() if f.get("字段号") == 3), "") or "")
    if not 子:
        return _错(1500, "回包解析失败")
    return _好({"count": 子.取varint(4) or 0, "limit": 子.取varint(6) or 0})


def 群文件空间(原, params):
    """get_group_file_system_info —— 0x6d8_3。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7))
    包 = 造.构造Oidb(1752, 3, 造.字节段(4, 数据=内), 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    子 = 造.解包(next((f.get("值") for f in 根.全部字段() if f.get("字段号") == 4), "") or "")
    if not 子:
        return _错(1500, "回包解析失败")
    return _好({"total": 子.取varint(4) or 0, "used": 子.取varint(5) or 0})


def 群文件列表(原, params):
    """get_group_files / get_group_files_by_folder / get_group_root_files —— 0x6d8_1。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    目录 = params.get("folder") or params.get("folder_id") or "/"
    每页 = params.get("count") or 20
    起点 = params.get("start") or 0
    文件们 = []
    当前 = 起点
    while True:
        内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.字节段(3, 文本=目录),
                  造.变长(5, 每页), 造.变长(9, 1), 造.变长(13, 当前), 造.变长(17, 2))
        包 = 造.构造Oidb(1752, 1, 造.字节段(2, 数据=内), 1)
        r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
        if r.get("业务码", 0) != 0:
            return _错(r.get("业务码", 1), r.get("文案"))
        根 = 造.解包(r.get("正文_hex", ""))
        这批 = [ _线转字典(f.get("值") or "") for f in 根.全部字段() if f.get("字段号") == 2 ]
        文件们.extend(这批)
        if len(这批) < 每页 or 当前 >= 10000:
            break
        当前 += 每页
    return _好(文件们)


def 群文件链接(原, params):
    """get_group_file_url —— 0x6d7_2（1750_2）。"""
    群号 = params.get("group_id") or 0
    文件id = params.get("file_id") or ""
    if not 群号 or not 文件id:
        return _错(1400, "缺 group_id / file_id")
    bus_id = params.get("bus_id") or 102
    url_type = params.get("url_type") or 0
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.变长(3, bus_id),
               造.字节段(4, 文本=文件id), 造.变长(6, url_type))
    包 = 造.构造Oidb(1750, 2, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    子 = 造.解包(next((f.get("值") for f in 根.全部字段() if f.get("字段号") == 3), "") or "")
    if not 子:
        return _错(1500, "回包里没有下载信息")
    dns = 子.取string(5) or 子.取string(4) or ""
    路径 = 子.取string(6) or 子.取string(2) or ""
    if not dns or not 路径:
        return _错(1500, "缺域名或路径")
    return _好({"url": "https://%s%s" % (dns, 路径), "域名": dns, "路径": 路径})


def 删群文件(原, params):
    """delete_group_file —— 0x6d7_3。"""
    群号 = params.get("group_id") or 0
    文件id = params.get("file_id") or ""
    if not 群号 or not 文件id:
        return _错(1400, "缺 group_id / file_id")
    bus_id = params.get("bus_id") or 102
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.变长(3, bus_id), 造.字节段(4, 文本=文件id))
    包 = 造.构造Oidb(1750, 3, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 改名群文件(原, params):
    """rename_group_file —— 0x6d7_4。"""
    群号 = params.get("group_id") or 0
    文件id = params.get("file_id") or ""
    新名 = params.get("new_name") or params.get("name") or ""
    if not 群号 or not 文件id or not 新名:
        return _错(1400, "缺 group_id / file_id / new_name")
    bus_id = params.get("bus_id") or 102
    父 = params.get("parent") or "/"
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.变长(3, bus_id), 造.字节段(4, 文本=文件id),
               造.字节段(5, 文本=新名), 造.字节段(6, 文本=父))
    包 = 造.构造Oidb(1750, 4, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 移动群文件(原, params):
    """move_group_file —— 0x6d7_5。"""
    群号 = params.get("group_id") or 0
    文件id = params.get("file_id") or ""
    目标 = params.get("target") or params.get("folder") or ""
    if not 群号 or not 文件id or not 目标:
        return _错(1400, "缺 group_id / file_id / target")
    bus_id = params.get("bus_id") or 102
    父 = params.get("parent") or "/"
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.变长(3, bus_id), 造.字节段(4, 文本=文件id),
               造.字节段(5, 文本=目标), 造.字节段(6, 文本=父))
    包 = 造.构造Oidb(1750, 5, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 建群目录(原, params):
    """create_group_file_folder —— 0x6d5_0（1751_0）。"""
    群号 = params.get("group_id") or 0
    名字 = params.get("name") or params.get("folder_name") or ""
    if not 群号 or not 名字:
        return _错(1400, "缺 group_id / name")
    父 = params.get("parent") or "/"
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.字节段(3, 文本=名字), 造.字节段(4, 文本=父))
    包 = 造.构造Oidb(1751, 0, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 删群目录(原, params):
    """delete_group_file_folder —— 0x6d5_1。"""
    群号 = params.get("group_id") or 0
    目录id = params.get("folder_id") or ""
    if not 群号 or not 目录id:
        return _错(1400, "缺 group_id / folder_id")
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.字节段(3, 文本=目录id))
    包 = 造.构造Oidb(1751, 1, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 目录改名(原, params):
    """rename_group_file_folder —— 0x6d5_2。"""
    群号 = params.get("group_id") or 0
    目录id = params.get("folder_id") or ""
    新名 = params.get("new_name") or ""
    if not 群号 or not 目录id or not 新名:
        return _错(1400, "缺 group_id / folder_id / new_name")
    内 = 造.拼(造.变长(1, 群号), 造.变长(2, 7), 造.字节段(3, 文本=目录id), 造.字节段(4, 文本=新名))
    包 = 造.构造Oidb(1751, 2, 造.字节段(1, 数据=内), 1)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 群分享链接(原, params):
    """get_group_share_link —— 0x9060_3。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    _包 = 造.构造群分享链接(群号)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "群分享链接被拒：%s" % r.get("文案"))
    from query import 转字典
    return _好({"结构": 转字典(r.get("正文_hex", ""), 0), "字节数": len(bytes.fromhex(r.get("正文_hex", "")))})


def 群标签(原, params):
    """get_group_tags —— 38524_0。"""
    群类型 = params.get("group_class") or 0
    _包 = 造.构造群标签(群类型)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "群标签被拒：%s" % r.get("文案"))
    from query import 转字典
    return _好({"结构": 转字典(r.get("正文_hex", ""), 0), "字节数": len(bytes.fromhex(r.get("正文_hex", "")))})


def 群待办(原, params):
    """get_group_todo_list —— 0x9474_0。"""
    群号 = params.get("group_id") or 0
    if not 群号:
        return _错(1400, "缺 group_id")
    _包 = 造.构造群待办(群号)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "群待办被拒：%s" % r.get("文案"))
    from query import 转字典
    return _好({"结构": 转字典(r.get("正文_hex", ""), 0), "字节数": len(bytes.fromhex(r.get("正文_hex", "")))})


def 发布群文件(原, params):
    """publish_group_file —— 0x6d9_4（把已上传文件发成群里文件气泡）。"""
    群号 = params.get("group_id") or 0
    文件id = params.get("file_id") or ""
    if not 群号 or not 文件id:
        return _错(1400, "缺 group_id / file_id")
    bus_id = params.get("bus_id") or params.get("busi_type") or 102
    _包 = 造.构造发布群文件(群号, 文件id, bus_id)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 10.0})
    return _好({}) if r.get("业务码", 0) == 0 else _错(r.get("业务码", 1), r.get("文案"))


def 转存群文件(原, params):
    """trans_group_file —— 0x6d9_0（临时→永久）。"""
    群号 = params.get("group_id") or 0
    文件id = params.get("file_id") or ""
    if not 群号 or not 文件id:
        return _错(1400, "缺 group_id / file_id")
    app_id = params.get("app_id") or 7
    bus_id = params.get("bus_id") or 102
    _包 = 造.构造转存群文件(群号, 文件id, app_id, bus_id)
    r = 原.调("发包", {"cmd": _包["cmd"], "body_hex": _包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    进 = 造.解包(next((f.get("值") for f in 根.全部字段() if f.get("字段号") == 1), "") or "")
    码 = 进.取varint(1) if 进 else 0
    说明 = 进.取string(2) if 进 else ""
    return _好({"码": 码, "说明": 说明})


def 上传群文件(原, params):
    """upload_group_file —— 三步：0x6d6_0 申请 → highway 71 传字节 → 0x6d9_4 收尾。

    # TODO 翻译缺口：highway 71 分块传字节，需 highway 上传原语。申请/收尾已在 造.py。
    """
    return _错(1500, "未实现：上传群文件（highway 上传原语未接）")


# ================================================================ 注册（OneBot 标准名 + 别名）
动作表 = {
    "get_group_file_count": 群文件数,
    "get_group_file_system_info": 群文件空间,
    "get_group_files": 群文件列表,
    "get_group_files_by_folder": 群文件列表,
    "get_group_root_files": 群文件列表,
    "q_raw_files": 群文件列表,
    "get_group_file_url": 群文件链接,
    "q_raw_file_url": 群文件链接,
    "delete_group_file": 删群文件,
    "rename_group_file": 改名群文件,
    "move_group_file": 移动群文件,
    "create_group_file_folder": 建群目录,
    "delete_group_file_folder": 删群目录,
    "rename_group_file_folder": 目录改名,
    "get_group_share_link": 群分享链接,
    "q_raw_share_link": 群分享链接,
    "get_group_tags": 群标签,
    "q_raw_tags": 群标签,
    "get_group_todo_list": 群待办,
    "q_raw_todo": 群待办,
    "publish_group_file": 发布群文件,
    "oidb_publish_group_file": 发布群文件,
    "trans_group_file": 转存群文件,
    "oidb_trans_group_file": 转存群文件,
    "upload_group_file": 上传群文件,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
