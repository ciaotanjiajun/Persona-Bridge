//! onebot桥.rs —— 把 QQ 的 `协议端` 适配成统一 OneBot 骨架里的「平台协议端」
//!
//! 统一骨架（onebot crate 的 `onebot端::协议端` trait + `动作服务`）是三平台共用的那层；
//! QQ 自己的 `协议端` 已经实现了 `处理动作`（actions/ 注册表，9000+ 行）、`投递`、事件队列。
//! 这个桥只做转发：把 trait 的几个钩子指到 QQ `协议端` 的成熟实现上，一行不改 QQ 的业务。
//!
//! 于是 main.rs 可以拿 `onebot::动作服务` 顶掉重复的 `service::动作服务`——
//! 「接第二个平台时 OneBot 这一行都不用改」在这里兑现。

use std::sync::Arc;

use onebot::onebot端::协议端 as 统一协议端;
use serde_json::Value;

use crate::protocol::协议端 as QQ协议端;

/// 把一个 action 转发给 Python 动作库（动作入口.py），返回结果。
/// 返回 None = Python 动作层没起 / 没这个动作（让调用方走 Rust 兜底）。
fn 转发Python动作(action: &str, params: &Value) -> Option<Value> {
    use std::io::{BufRead, BufReader, Write};
    use std::net::TcpStream;

    let 端点 = std::env::var("QQ_ACTION_WORKER").unwrap_or_else(|_| "127.0.0.1:3031".into());
    let mut 流 = TcpStream::connect(&端点).ok()?;
    流.set_read_timeout(Some(std::time::Duration::from_secs(20))).ok()?;
    let 请求 = serde_json::json!({"action": action, "params": params});
    let 行 = serde_json::to_string(&请求).ok()? + "\n";
    流.write_all(行.as_bytes()).ok()?;
    流.flush().ok()?;
    let mut 答 = String::new();
    let mut 读 = BufReader::new(流);
    读.read_line(&mut 答).ok()?;
    let 回: Value = serde_json::from_str(答.trim()).ok()?;
    // {"__未翻__": true} = Python 没这个动作 → 返回 None 让 Rust 兜底
    if 回.get("__未翻__").and_then(|v| v.as_bool()).unwrap_or(false) {
        return None;
    }
    Some(回)
}

/// QQ 平台协议端：包一层 QQ `协议端`，实现统一 trait。
pub struct QQ桥 {
    内: Arc<QQ协议端>,
}

impl QQ桥 {
    pub fn 新建(内: Arc<QQ协议端>) -> Arc<Self> {
        Arc::new(Self { 内 })
    }

    /// 取出内层 QQ 协议端（要调 QQ 专属方法时用）。
    pub fn 内(&self) -> Arc<QQ协议端> {
        Arc::clone(&self.内)
    }
}

impl 统一协议端 for QQ桥 {
    fn 平台(&self) -> &str {
        "qq"
    }

    fn 协议版本(&self) -> &str {
        if self.内.协议版本.trim() == "11" {
            "11"
        } else {
            "12"
        }
    }

    fn 投递地址(&self) -> Option<&str> {
        Some(self.内.投递地址.as_str())
    }

    fn 处理动作(&self, action: &str, params: &Value) -> Value {
        // 1. 先问 Python 动作库（常变层，加动作/改逻辑都在那，改完重启就生效）。
        //    经本地 socket 转发到 动作库/动作入口.py（跟 OneBot 动作后端同款线协议）。
        if let Some(回) = 转发Python动作(action, params) {
            return 回;
        }
        // 2. Python 没这个动作（或 Python 动作层没起）→ 走 Rust actions 兜底（渐进翻译）。
        self.内.处理动作(action, params)
    }

    /// 投递走 QQ 自己那套（事件队列 + 独立发送循环 POST 到机器人），
    /// 不用统一骨架的默认 HTTP 投递 —— 否则一条事件会被投两遍。
    fn 投递(&self, 事件: &Value) {
        self.内.投递(事件.clone());
    }
}
