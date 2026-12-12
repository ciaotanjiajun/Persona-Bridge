//! 原语服务.rs —— 给 Python 动作层暴露 QQ 协议「原语」的本地服务
//!
//! 分层（2026-12-12 用户定：固定/不常变=Rust，扩展/常变=Python）：
//!   · 造包（40+ 构造Xxx）· 发包 · 解包（protobuf→JSON 树）· 状态 —— 这些跟 QQ 版本走、
//!     **几乎不变**，留在 Rust 编译层（本文件）。
//!   · 动作编排（加动作/改逻辑/组 JSON）—— **常变**，在 Python，经本服务调上面这些原语。
//!
//! 线协议：Python 连过来，一行 JSON 一个请求，一行 JSON 一个应答：
//!   请求 {"原语":"构造群列表","参数":{...}}   或  {"原语":"发包","参数":{"cmd":..,"body_hex":..}}
//!   应答 {"ok":true,"值":...}  /  {"ok":false,"错":"..."}
//! 二进制一律 hex 编码过线（发包体不大，hex 简单可靠）。

use std::sync::Arc;

use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::{TcpListener, TcpStream};

use crate::oidb;
use crate::protocol::协议端;
use crate::wire_format::线消息;

pub struct 原语服务 {
    端: Arc<协议端>,
    主机: String,
    端口: u16,
}

impl 原语服务 {
    pub fn 新建(端: Arc<协议端>, 主机: &str, 端口: u16) -> Arc<Self> {
        Arc::new(Self {
            端,
            主机: 主机.to_string(),
            端口,
        })
    }

    /// 起服务，返回实际端口（0 自动分配）。
    pub async fn 启动(self: Arc<Self>) -> std::io::Result<u16> {
        let 监听 = TcpListener::bind((self.主机.as_str(), self.端口)).await?;
        let 实 = 监听.local_addr()?.port();
        log::info!(
            "QQ 原语服务（给 Python 动作层）：{}:{}",
            self.主机, 实
        );
        tokio::spawn(async move {
            loop {
                let (流, _) = match 监听.accept().await {
                    Ok(x) => x,
                    Err(_) => continue,
                };
                let 我 = Arc::clone(&self);
                tokio::spawn(async move {
                    let _ = 我.陪一条(流).await;
                });
            }
        });
        Ok(实)
    }

    async fn 陪一条(&self, 流: TcpStream) -> std::io::Result<()> {
        let (读半, mut 写半) = 流.into_split();
        let mut 读 = BufReader::new(读半);
        let mut 行 = String::new();
        loop {
            行.clear();
            let n = 读.read_line(&mut 行).await?;
            if n == 0 {
                return Ok(());
            }
            let 答 = self.答一行(行.trim());
            let 出 = serde_json::to_string(&答).unwrap_or_else(|_| "{}".into()) + "\n";
            写半.write_all(出.as_bytes()).await?;
            写半.flush().await?;
        }
    }

    fn 答一行(&self, 行: &str) -> Value {
        let 请求: Value = match serde_json::from_str(行) {
            Ok(v) => v,
            Err(e) => return json!({"ok": false, "错": format!("请求不是 JSON：{}", e)}),
        };
        let 原语 = 请求.get("原语").and_then(|v| v.as_str()).unwrap_or("");
        let 参数 = 请求.get("参数").cloned().unwrap_or(json!({}));
        match self.执行(原语, &参数) {
            Ok(值) => json!({"ok": true, "值": 值}),
            Err(e) => json!({"ok": false, "错": e}),
        }
    }

    /// 分派各原语。返回 Err(错) 是失败。
    fn 执行(&self, 原语: &str, 参: &Value) -> Result<Value, String> {
        match 原语 {
            // 编解码（变长/字节段/构造Oidb/编码段/解包…）全在 Python 动作库的 造.py。
            // Rust 原语只剩「发包/收包 + 状态/持久化 + web 凭据」。

            // ---- 状态类（不变）----
            "取自己账号" => Ok(json!(self.端.取自己账号())),
            "取uid" => {
                let uin = num(参, "uin");
                Ok(self.端.编解码.lock().取uid(uin).map(|s| json!(s)).unwrap_or(Value::Null))
            }
            "查群名" => {
                let 群号 = num(参, "群号");
                let 名 = self.端.持久.as_ref().and_then(|p| p.查群名(群号)).unwrap_or_default();
                Ok(json!(名))
            }
            "查uid" => {
                let uin = num(参, "uin");
                Ok(self.端.持久.as_ref().and_then(|p| p.查uid(uin)).map(|s| json!(s)).unwrap_or(Value::Null))
            }
            "存uid" => {
                let uin = num(参, "uin");
                let uid = str(参, "uid");
                if let Some(p) = &self.端.持久 {
                    p.存uid(uin, uid);
                }
                Ok(Value::Null)
            }
            // ---- 持久化查询（Python 动作层查本地缓存/索引用；没有持久化回 Null）----
            "查消息" => {
                let mid = num(参, "mid");
                Ok(self.端.持久.as_ref().and_then(|p| p.查消息(mid)).unwrap_or(Value::Null))
            }
            "查索引" => {
                let mid = num(参, "mid");
                Ok(self.端.持久.as_ref().and_then(|p| p.查索引(mid)).unwrap_or(Value::Null))
            }
            "最新序号" => {
                let 群号 = num(参, "群号");
                Ok(json!(self.端.持久.as_ref().map(|p| p.最新序号(群号)).unwrap_or(0)))
            }
            "拉历史" => {
                let 群号 = 参.get("群号").and_then(|v| v.as_i64());
                let 私聊 = bool参(参, "私聊");
                let 发送者 = 参.get("发送者").and_then(|v| v.as_i64());
                let 条数 = num(参, "条数").max(1);
                let 倒序 = 参.get("倒序").and_then(|v| v.as_bool()).unwrap_or(true);
                let rows = self.端.持久.as_ref()
                    .map(|p| p.拉历史(群号, 私聊, 发送者, 条数, 倒序))
                    .unwrap_or_default();
                Ok(json!({"消息": rows, "条数": rows.len()}))
            }
            "持久统计" => {
                Ok(self.端.持久.as_ref().map(|p| p.统计()).unwrap_or(json!({})))
            }
            "全部uid" => {
                let 全 = self.端.持久.as_ref().map(|p| p.全部uid()).unwrap_or_default();
                let 表: Vec<Value> = 全.into_iter().map(|(uin, uid)| json!({"uin": uin, "uid": uid})).collect();
                Ok(json!({"映射": 表, "条数": 表.len()}))
            }
            "存群名" => {
                let 群号 = num(参, "群号");
                let 群名 = str(参, "群名");
                if let Some(p) = &self.端.持久 {
                    p.存群名(群号, &群名);
                }
                Ok(Value::Null)
            }
            "在线设备快照" => Ok(self.端.在线设备快照().unwrap_or(Value::Null)),
            "启动时刻" => Ok(json!(self.端.启动时刻())),
            "消息源" => Ok(json!(self.端.消息源())),
            "昵称" => Ok(json!(self.端.昵称.clone())),

            // ---- web 凭据（cookie/令牌/密钥，不变协议，留 Rust）----
            "换cookie罐" => {
                let 域名 = str(参, "域名");
                let (罐, 串, 调试) = crate::services::web_cred::换cookie罐(&self.端, 域名);
                Ok(json!({"罐": 罐.map(|m| json!(m)).unwrap_or(Value::Null), "串": 串, "调试": 调试}))
            }
            "算令牌" => {
                let skey = str(参, "skey");
                Ok(json!(crate::services::web_cred::算令牌(skey)))
            }
            "客户端密钥" => {
                Ok(crate::services::web_cred::客户端密钥(&self.端)
                    .map(|(a, b)| json!([a, b])).unwrap_or(Value::Null))
            }
            // 取网页：网页 CGI 传输原语（Python 侧网页类动作调：群公告/荣誉/精华列表/分享链接/ark…）。
            // 默认返回 {码, 数据}（data 解析成 JSON）。给 "原文":true 则返回 {码, 原文}（完整原始文本，给 regex 掏 HTML 用）。
            "取网页" => {
                let 址 = str(参, "址");
                let 体 = 参.get("体").and_then(|v| v.as_str());
                let 超时 = 参.get("超时").and_then(|v| v.as_u64()).unwrap_or(15);
                let 原文模式 = bool参(参, "原文");
                let mut 头 = std::collections::HashMap::new();
                if let Some(obj) = 参.get("头").and_then(|v| v.as_object()) {
                    for (k, v) in obj {
                        if let Some(s) = v.as_str() {
                            头.insert(k.clone(), s.to_string());
                        }
                    }
                }
                if 原文模式 {
                    let 文 = crate::services::web_cred::_取网页原文(址, &头, 超时);
                    return Ok(json!({"码": if 文.is_some() { 200 } else { 0 },
                                     "原文": 文.unwrap_or_default()}));
                }
                let (码, 数据) = crate::services::web_cred::取网页文本(址, 体, &头, 超时);
                Ok(json!({"码": 码, "数据": 数据}))
            }

            // ---- 发包解析：发包 + 解成 OneBot 结果（造包/解析一条龙，Python 直接拿结果）----
            "发包解析" => {
                let cmd = str(参, "cmd");
                let body = hex入(参, "body_hex")?;
                let 超时 = 参.get("超时").and_then(|v| v.as_f64()).unwrap_or(8.0);
                let 裸 = bool参(参, "裸");
                Ok(oidb::发包解析(&self.端, cmd, &body, 超时, 裸))
            }

            // ---- 发包：传 cmd + body_hex，回 业务码/正文_hex/文案 ----
            "发包" => {
                let cmd = str(参, "cmd");
                let body = hex入(参, "body_hex")?;
                let 超时 = 参.get("超时").and_then(|v| v.as_f64()).unwrap_or(8.0);
                let 裸 = bool参(参, "裸");
                let r = oidb::发包(&self.端, cmd, &body, 超时, 裸)
                    .map_err(|e| format!("发包失败：{}", e))?;
                Ok(json!({"业务码": r.业务码, "正文_hex": hex出(&r.正文), "文案": r.文案}))
            }

            _ => Err(format!("不认识的原语：{}", 原语)),
        }
    }
}

// ---------------------------------------------------------------- 小工具
fn num(参: &Value, 键: &str) -> i64 {
    参.get(键).and_then(|v| v.as_i64()).unwrap_or(0)
}
fn str<'a>(参: &'a Value, 键: &str) -> &'a str {
    参.get(键).and_then(|v| v.as_str()).unwrap_or("")
}
fn bool参(参: &Value, 键: &str) -> bool {
    参.get(键).and_then(|v| v.as_bool()).unwrap_or(false)
}
fn hex入(参: &Value, 键: &str) -> Result<Vec<u8>, String> {
    let s = str(参, 键);
    if s.is_empty() {
        return Ok(Vec::new());
    }
    hex::decode(s).map_err(|e| format!("{} 不是合法 hex：{}", 键, e))
}
fn hex出(b: &[u8]) -> String {
    hex::encode(b)
}
