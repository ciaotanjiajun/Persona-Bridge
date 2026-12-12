//! 动作后端.rs —— 把 action 转发给「外接协议端」（B站/抖音的 Python 协议层）
//!
//! 架构：OneBot 共用层在 Rust（HTTP/token/路由/12翻译/投递），但 B 站 / 抖音的协议层仍是
//! Python（平台规则总变、逆向签名/HTTP 用 Python 顺手）。本模块就是那根跨语言的线：
//! Rust 收到一个 action → 连到 Python `动作worker` 监听的本地端点 → 发一行 JSON
//! {"action","params"} → 读一行 JSON 结果 → 回给调用方。
//!
//! 一行一答、绝不混流；连接断了自动重连。QQ 不用这个（QQ 协议层本身是 Rust，直调）。

use std::sync::{Arc, Mutex, OnceLock};

use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpStream;

use crate::logging;

/// 一个 Python 动作后端（一个平台进程 = 一个端点）。
pub struct 动作后端 {
    端点: String, // "127.0.0.1:12345"
}

impl 动作后端 {
    pub fn 新建(端点: &str) -> Arc<Self> {
        Arc::new(Self {
            端点: 端点.to_string(),
        })
    }

    /// 转发一个 action，返回 OneBot 结果对象。
    pub async fn 调(&self, action: &str, params: &Value) -> Value {
        let 请求 = json!({"action": action, "params": params});
        let 行 = match serde_json::to_string(&请求) {
            Ok(s) => s + "\n",
            Err(e) => return 失败(1500, &format!("请求序列化失败：{}", e)),
        };

        // 连 → 发 → 读一行 → 断。一条连接一次往返，简单稳（这些动作不高频）。
        let mut 连 = match TcpStream::connect(&self.端点).await {
            Ok(c) => c,
            Err(e) => return 失败(1500, &format!("连不上动作后端 {}：{}", self.端点, e)),
        };

        let 结果 = async {
            let (读半, mut 写半) = 连.into_split();
            写半.write_all(行.as_bytes()).await.map_err(|e| e.to_string())?;
            写半.flush().await.map_err(|e| e.to_string())?;
            let mut 读 = BufReader::new(读半);
            let mut 答行 = String::new();
            let n = 读.read_line(&mut 答行).await.map_err(|e| e.to_string())?;
            if n == 0 {
                return Err("动作后端关了连接".to_string());
            }
            serde_json::from_str::<Value>(答行.trim()).map_err(|e| format!("回包不是 JSON：{}", e))
        }
        .await;

        match 结果 {
            Ok(v) => v,
            Err(e) => {
                logging::打(logging::日志级别::错误, &format!("动作后端调用失败：{}", e), None);
                失败(1500, &e)
            }
        }
    }
}

fn 失败(码: i32, 信息: &str) -> Value {
    json!({"status": "failed", "retcode": 码, "message": 信息, "data": null})
}

/// 平台名 → 后端端点 的登记表（启动入口写入，动作服务按平台取）。
static 后端表: OnceLock<Mutex<std::collections::HashMap<String, Arc<动作后端>>>> =
    OnceLock::new();

pub fn 挂后端(平台名: &str, 端点: &str) {
    let 表 = 后端表.get_or_init(|| Mutex::new(std::collections::HashMap::new()));
    表.lock().unwrap_or_else(|e| e.into_inner())
        .insert(平台名.to_string(), 动作后端::新建(端点));
}

pub fn 取后端(平台名: &str) -> Option<Arc<动作后端>> {
    let 表 = 后端表.get_or_init(|| Mutex::new(std::collections::HashMap::new()));
    表.lock().unwrap_or_else(|e| e.into_inner()).get(平台名).cloned()
}
