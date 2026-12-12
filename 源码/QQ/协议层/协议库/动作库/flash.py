#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""flash.py —— QQ 闪传文件域（Python 常变层）。

对照 Rust actions/flash.rs。闪传走 0x93d2/0x93d3/0x93d4/0x9407/0x9427，
标识用 filesetUuid（hex 串）而不是 fileId。0x93d4 的 inner 那几个字段不能省。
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


def 闪传列表(原, params):
    """list_filesets / oidb_list_filesets —— ListFilesets 0x93d2_1。"""
    field1 = params.get("field1") or 3
    field2 = params.get("field2") or ""
    field3 = params.get("field3") or 10
    体 = 造.拼(造.变长(1, field1), 造.字节段(2, 文本=field2), 造.变长(3, field3))
    包 = 造.构造Oidb(0x93d2, 1, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "闪传列表被拒：%s" % r.get("文案"))
    根 = 造.解包(r.get("正文_hex", ""))
    条们 = []
    for f in 根.全部字段():
        if f.get("字段号") == 1:
            条们.append(_线转字典(f.get("值") or ""))
    return _好({"list": 条们, "原始": _线转字典(r.get("正文_hex", ""))})


def 闪传详情(原, params):
    """get_fileset_detail / get_fileset_info / oidb_get_fileset_detail —— 0x93d3_1。"""
    uuid = params.get("fileset_uuid") or params.get("uuid") or ""
    if not uuid:
        return _错(1400, "闪传详情缺 fileset_uuid")
    field2 = params.get("field2") or 0
    体 = 造.拼(造.字节段(1, 文本=uuid), 造.变长(2, field2))
    包 = 造.构造Oidb(0x93d3, 1, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "闪传详情被拒：%s" % r.get("文案"))
    return _好(_线转字典(r.get("正文_hex", "")))


def _摊下载信息(正文_hex):
    """0x93d4 应答摊成 [{fileset_uuid, file_uuid, index, size, ...}]。"""
    根 = 造.解包(正文_hex)
    出 = []
    for f in (根.全部字段() if 根 else []):
        if f.get("字段号") != 1:
            continue
        组 = 造.解包(f.get("值") or "")
        for g in (组.全部字段() if 组 else []):
            if g.get("字段号") != 3:
                continue
            信息 = 造.解包(g.get("值") or "")
            if not 信息:
                continue
            出.append({
                "fileset_uuid": 信息.取string(1) or "",
                "file_uuid": 信息.取string(2) or "",
                "index": 信息.取varint(5) or 0,
                "size": 信息.取varint(11) or 0,
            })
    return 出


def 文件集下载信息(原, params):
    """get_download_url / get_flash_download_url / oidb_get_download_url —— 0x93d4_1。"""
    uuid = params.get("fileset_uuid") or params.get("uuid") or ""
    if not uuid:
        return _错(1400, "文件集下载信息缺 fileset_uuid")
    内5 = 造.变长(1, 0)
    内6 = 造.拼(造.变长(1, 0), 造.变长(2, 0))
    内 = 造.拼(造.字节段(1, 数据=b""), 造.变长(2, 1), 造.变长(3, 18),
               造.字节段(4, 数据=b""), 造.字节段(5, 数据=内5), 造.字节段(6, 数据=内6))
    体 = 造.拼(造.字节段(1, 文本=uuid), 造.字节段(2, 数据=内), 造.变长(3, 7), 造.变长(4, 1))
    包 = 造.构造Oidb(0x93d4, 1, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "文件集下载信息被拒：%s" % r.get("文案"))
    return _好(_摊下载信息(r.get("正文_hex", "")))


def 删闪传文件(原, params):
    """delete_flash_file —— 0x9407_1。"""
    uuid = params.get("fileset_uuid") or params.get("uuid") or ""
    if not uuid:
        return _错(1400, "删闪传文件缺 fileset_uuid")
    体 = 造.拼(造.字节段(1, 文本=uuid), 造.字节段(2, 数据=b""), 造.变长(3, 7))
    包 = 造.构造Oidb(0x9407, 1, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "删闪传被拒：%s" % r.get("文案"))
    return _好({"fileset_uuid": uuid, "deleted": True})


def 改闪传文件(原, params):
    """rename_flash_file —— 0x9427_0。"""
    uuid = params.get("fileset_uuid") or params.get("uuid") or ""
    新名 = params.get("new_name") or params.get("newName") or ""
    if not uuid or not 新名:
        return _错(1400, "改闪传文件缺 fileset_uuid / new_name")
    name = 造.拼(造.字节段(1, 文本=新名), 造.字节段(2, 文本=新名))
    内3 = 造.变长(1, 0)
    体 = 造.拼(造.字节段(1, 文本=uuid), 造.字节段(2, 数据=name), 造.字节段(3, 数据=内3))
    包 = 造.构造Oidb(0x9427, 0, 体, 0)
    r = 原.调("发包", {"cmd": 包["cmd"], "body_hex": 包["body_hex"], "超时": 8.0})
    if r.get("业务码", 0) != 0:
        return _错(r.get("业务码", 1), "改闪传被拒：%s" % r.get("文案"))
    return _好({"fileset_uuid": uuid, "new_name": 新名})


# ================================================================ 注册（OneBot 标准名 + 别名）
动作表 = {
    "list_filesets": 闪传列表,
    "oidb_list_filesets": 闪传列表,
    "get_fileset_detail": 闪传详情,
    "get_fileset_info": 闪传详情,
    "oidb_get_fileset_detail": 闪传详情,
    "get_download_url": 文件集下载信息,
    "get_flash_download_url": 文件集下载信息,
    "oidb_get_download_url": 文件集下载信息,
    "delete_flash_file": 删闪传文件,
    "rename_flash_file": 改闪传文件,
}


def 处理(原, action, params):
    fn = 动作表.get(action)
    if not fn:
        return None
    return fn(原, params or {})
