//! 动作转发.rs —— 把一个 action 转发给 Python 动作层（常变层）问一问。
//!
//! 分层（固定=编译/Rust，扩展=Python）：
//!   动作业务在 Python 动作库（动作入口.py，监听 QQ_ACTION_WORKER 端点，默认 127.0.0.1:3031）。
//!   翻好的动作 Python 接；没翻的 Python 回 {"__未翻__":true}，本文件返回 None 让 Rust 兜底。
//!
//! 线协议跟其它跨语言桥一致：一行一个 JSON 请求 {"action","params"}，一行一个 JSON 结果。
//! 阻塞 socket（std::net），因为 协议端.处理动作 是同步签名。

use std::io::{BufRead, BufReader, Write};
use std::net::TcpStream;
use std::time::Duration;

use serde_json::{json, Value};

/// 问 Python 动作层。返回 Some(结果) = Python 认领了这个动作；None = 连不上 / 没翻 / 超时，走 Rust 兜底。
pub fn 问Python(action: &str, params: &Value) -> Option<Value> {
    let 端点 = std::env::var("QQ_ACTION_WORKER")
        .unwrap_or_else(|_| "127.0.0.1:3031".to_string());

    let mut 套 = match TcpStream::connect(&端点) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("[动作转发] 连不上 Python 动作层 {}：{}", 端点, e);
            return None;
        }
    };
    let _ = 套.set_read_timeout(Some(Duration::from_secs(15)));
    let _ = 套.set_write_timeout(Some(Duration::from_secs(5)));

    let 请求行 = serde_json::to_string(&json!({"action": action, "params": params})).ok()?;
    if 套.write_all((请求行 + "\n").as_bytes()).is_err() {
        eprintln!("[动作转发] 写请求失败");
        return None;
    }

    let mut 读 = BufReader::new(套);
    let mut 答 = String::new();
    if 读.read_line(&mut 答).is_err() {
        eprintln!("[动作转发] 读回包失败");
        return None;
    }
    let 回: Value = serde_json::from_str(答.trim()).ok()?;
    if 回.get("__未翻__").and_then(|v| v.as_bool()) == Some(true) {
        return None;
    }
    Some(回)
}
