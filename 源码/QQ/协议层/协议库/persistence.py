#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""persistence.py —— SQLite 持久层（Python 常变层，A1 彻底派）。

对照 Rust persistence.rs。表：uid表 / 消息索引 / 消息历史 / 请求表 / 群名表。
库位置：连接/账号/<平台>/<uin>/运行时/协议端.db（一个号一个库，WAL 读写不锁）。
A1：持久层全 Python（sqlite3），不走编译物。
"""

import os
import sqlite3
import threading
import time


def now():
    return time.time()


class 持久化:
    def __init__(self, 账号目录):
        self._锁 = threading.Lock()
        路 = os.path.join(账号目录, "协议端.db") if 账号目录 else ""
        self.db = self._建库(路) if 路 else None

    def _建库(self, 路):
        try:
            os.makedirs(os.path.dirname(路), exist_ok=True)
            conn = sqlite3.connect(路, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            self._建表(conn)
            return conn
        except Exception as e:                                    # noqa: BLE001
            print("[持久层] SQLite 初始化失败：%s" % e, flush=True)
            return None

    def _建表(self, conn):
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS uid表 (uin INTEGER PRIMARY KEY, uid TEXT NOT NULL, 更新 REAL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS 消息索引 (mid INTEGER PRIMARY KEY, 群号 INTEGER, 序号 INTEGER DEFAULT 0,
                发送者 INTEGER, 时间 INTEGER DEFAULT 0, 私聊 INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS 消息历史 (mid INTEGER PRIMARY KEY, 群号 INTEGER, 私聊 INTEGER DEFAULT 0,
                发送者 INTEGER, 时间 INTEGER DEFAULT 0, 内容 TEXT, 消息类型 TEXT DEFAULT 'message');
            CREATE TABLE IF NOT EXISTS 请求表 (flag TEXT PRIMARY KEY, kind TEXT NOT NULL, sub_type TEXT DEFAULT '',
                user_id INTEGER DEFAULT 0, group_id INTEGER DEFAULT 0, comment TEXT DEFAULT '',
                time INTEGER DEFAULT 0, 状态 TEXT DEFAULT 'pending',
                event_type INTEGER DEFAULT 0, operate_trans_info TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS 群名表 (群号 INTEGER PRIMARY KEY, 群名 TEXT, 更新 REAL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS idx_历史_群号 ON 消息历史(群号);
            CREATE INDEX IF NOT EXISTS idx_历史_时间 ON 消息历史(时间);
            CREATE TABLE IF NOT EXISTS 邀请卡片表 (群号 INTEGER PRIMARY KEY, seq INTEGER, 更新 REAL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS idx_请求_状态 ON 请求表(状态);
        """)
        # 老库补列（ALTER TABLE 不支持 IF NOT EXISTS，捕获异常静默跳过）
        for 列, 型 in (("event_type", "INTEGER DEFAULT 0"), ("operate_trans_info", "TEXT DEFAULT ''")):
            try:
                conn.execute("ALTER TABLE 请求表 ADD COLUMN %s %s" % (列, 型))
            except Exception:
                pass
        conn.commit()

    # ------------------------------------------------ 群名
    def 存群名(self, 群号, 群名):
        if not 群号 or not 群名:
            return
        with self._锁:
            if self.db:
                self.db.execute("INSERT OR REPLACE INTO 群名表(群号,群名,更新) VALUES(?,?,?)",
                                (群号, 群名, now()))
                self.db.commit()

    def 查群名(self, 群号):
        with self._锁:
            if not self.db:
                return None
            cur = self.db.execute("SELECT 群名 FROM 群名表 WHERE 群号=?", (群号,))
            row = cur.fetchone()
            return row[0] if row else None

    # ------------------------------------------------ uid
    def 存uid(self, uin, uid):
        if not uin or not uid:
            return
        with self._锁:
            if self.db:
                self.db.execute("INSERT OR REPLACE INTO uid表(uin,uid,更新) VALUES(?,?,?)",
                                (uin, uid, now()))
                self.db.commit()

    def 查uid(self, uin):
        with self._锁:
            if not self.db:
                return None
            cur = self.db.execute("SELECT uid FROM uid表 WHERE uin=?", (uin,))
            row = cur.fetchone()
            return row[0] if row else None

    def 查uin(self, uid):
        with self._锁:
            if not self.db:
                return None
            cur = self.db.execute("SELECT uin FROM uid表 WHERE uid=?", (uid,))
            row = cur.fetchone()
            return row[0] if row else None

    def 全部uid(self):
        with self._锁:
            if not self.db:
                return []
            cur = self.db.execute("SELECT uin,uid FROM uid表")
            return [(r[0], r[1]) for r in cur.fetchall()]

    # ------------------------------------------------ 索引
    def 存索引(self, mid, 群号, 序号, 发送者, 时间, 私聊):
        with self._锁:
            if self.db:
                self.db.execute("INSERT OR REPLACE INTO 消息索引(mid,群号,序号,发送者,时间,私聊) VALUES(?,?,?,?,?,?)",
                                (mid, 群号, 序号, 发送者, 时间, 1 if 私聊 else 0))
                self.db.commit()

    def 查索引(self, mid):
        with self._锁:
            if not self.db:
                return None
            cur = self.db.execute("SELECT 群号,序号,发送者,时间,私聊 FROM 消息索引 WHERE mid=?", (mid,))
            r = cur.fetchone()
            if not r:
                return None
            return {"群号": r[0], "序号": r[1], "发送者": r[2], "时间": r[3], "私聊": bool(r[4])}

    def 最新序号(self, 群号):
        with self._锁:
            if not self.db:
                return 0
            cur = self.db.execute("SELECT MAX(序号) FROM 消息索引 WHERE 群号=?", (群号,))
            r = cur.fetchone()
            return r[0] or 0

    # ------------------------------------------------ 消息
    def 存消息(self, mid, 群号, 发送者, 时间, 内容, 私聊, 消息类型):
        with self._锁:
            if self.db:
                self.db.execute("INSERT OR REPLACE INTO 消息历史(mid,群号,私聊,发送者,时间,内容,消息类型) VALUES(?,?,?,?,?,?,?)",
                                (mid, 群号, 1 if 私聊 else 0, 发送者, 时间, 内容, 消息类型 or "message"))
                self.db.commit()

    def 查消息(self, mid):
        with self._锁:
            if not self.db:
                return None
            cur = self.db.execute("SELECT 群号,私聊,发送者,时间,内容,消息类型 FROM 消息历史 WHERE mid=?", (mid,))
            r = cur.fetchone()
            if not r:
                return None
            return {"群号": r[0], "私聊": bool(r[1]), "发送者": r[2], "时间": r[3],
                    "内容": r[4], "消息类型": r[5]}

    def 拉历史(self, 群号, 私聊, 发送者, 条数, 倒序=True):
        条数 = max(1, 条数 or 1)
        条件 = ["私聊 = ?"]
        参 = [1 if 私聊 else 0]
        if 群号:
            条件.append("群号 = ?")
            参.append(群号)
        if 发送者:
            条件.append("发送者 = ?")
            参.append(发送者)
        方向 = "DESC" if 倒序 else "ASC"
        sql = "SELECT mid,群号,私聊,发送者,时间,内容,消息类型 FROM 消息历史 WHERE %s ORDER BY 时间 %s LIMIT ?" % (
            " AND ".join(条件), 方向)
        参.append(条数)
        with self._锁:
            if not self.db:
                return []
            cur = self.db.execute(sql, 参)
            return [{"mid": r[0], "群号": r[1], "私聊": bool(r[2]), "发送者": r[3],
                     "时间": r[4], "内容": r[5], "消息类型": r[6]} for r in cur.fetchall()]

    def 统计(self):
        with self._锁:
            if not self.db:
                return {}
            出 = {}
            for 表 in ("uid表", "消息索引", "消息历史", "请求表", "群名表"):
                cur = self.db.execute("SELECT COUNT(*) FROM %s" % 表)
                出[表] = cur.fetchone()[0]
            return 出

    # ------------------------------------------------ 请求
    def 存请求(self, flag, kind, sub_type, user_id, group_id, comment, 时间, event_type=0, operate_trans_info=""):
        if not flag:
            return
        with self._锁:
            if self.db:
                self.db.execute("INSERT OR REPLACE INTO 请求表(flag,kind,sub_type,user_id,group_id,comment,time,状态,event_type,operate_trans_info) VALUES(?,?,?,?,?,?,?, 'pending', ?, ?)",
                                (flag, kind or "", sub_type or "", user_id, group_id, comment or "", 时间 or now(), event_type or 0, operate_trans_info or ""))
                self.db.commit()

    def 查请求(self, kind, 状态, 条数):
        条数 = 条数 or 50
        with self._锁:
            if not self.db:
                return []
            if kind:
                cur = self.db.execute(
                    "SELECT flag,kind,sub_type,user_id,group_id,comment,time,event_type,operate_trans_info FROM 请求表 WHERE 状态=? AND kind=? ORDER BY time DESC LIMIT ?",
                    (状态, kind, 条数))
            else:
                cur = self.db.execute(
                    "SELECT flag,kind,sub_type,user_id,group_id,comment,time,event_type,operate_trans_info FROM 请求表 WHERE 状态=? ORDER BY time DESC LIMIT ?",
                    (状态, 条数))
            return [{"flag": r[0], "kind": r[1], "sub_type": r[2], "user_id": r[3],
                     "group_id": r[4], "comment": r[5], "time": r[6],
                     "event_type": r[7], "operate_trans_info": r[8]} for r in cur.fetchall()]

    def 清请求(self, flag, 状态):
        if not flag:
            return
        with self._锁:
            if self.db:
                self.db.execute("UPDATE 请求表 SET 状态=? WHERE flag=?", (状态, flag))
                self.db.commit()

    # ------------------------------------------------ 邀请卡片（群号 → 真实审批 msgseq）
    def 存邀请卡片(self, 群号, seq):
        """卡片 msgseq 落盘：协议端重启后仍能同意待处理的群邀请。"""
        if not 群号 or not seq:
            return
        with self._锁:
            if self.db:
                self.db.execute("INSERT OR REPLACE INTO 邀请卡片表(群号,seq,更新) VALUES(?,?,?)",
                                (int(群号), int(seq), now()))
                self.db.commit()

    def 取邀请卡片序号(self, 群号):
        with self._锁:
            if not self.db:
                return 0
            cur = self.db.execute("SELECT seq FROM 邀请卡片表 WHERE 群号=?", (int(群号 or 0),))
            row = cur.fetchone()
            return int(row[0]) if row and row[0] else 0

    def 清邀请卡片(self, 群号):
        with self._锁:
            if self.db:
                self.db.execute("DELETE FROM 邀请卡片表 WHERE 群号=?", (int(群号 or 0),))
                self.db.commit()

    def 关闭(self):
        with self._锁:
            if self.db:
                self.db.close()
                self.db = None
