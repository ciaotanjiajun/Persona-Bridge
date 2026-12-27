//! 动作服务.rs —— OneBot 11/12 HTTP 服务端（token 鉴权 + action 路由）
//!
//! 对应 Python 服务端.py 的 `动作服务` 类。三平台共用这一份，谁都不用再写。
//!
//!   · GET  /status|get_status → get_status
//!   · POST /<action>          → 路由到 协议端.处理动作
//!   · Authorization: Bearer <token> 鉴权（token 为空则不校验）
//!   · 自动辨别 11 / 12 两代（路径前缀 / X-OneBot-Version 头 / 12 专有动作名 / detail_type）
//!
//! 实现用 tokio 原生 TcpListener 手写 HTTP/1.1（keep-alive），不额外引服务端框架。

use std::sync::Arc;

use serde_json::Value;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};

use crate::logging;
use crate::onebot端::{失败结果, 端};
use crate::v12;

pub struct 动作服务 {
    协议端: 端,
    主机: String,
    端口: u16,
    token: String,
}

impl 动作服务 {
    pub fn 新建(协议端: 端, 主机: &str, 端口: u16, token: &str) -> Self {
        Self {
            协议端,
            主机: 主机.to_string(),
            端口,
            token: token.to_string(),
        }
    }

    /// 起服务（绑定成功返回实际端口，便于 0 端口自动分配）。
    pub async fn 启动(self: Arc<Self>) -> std::io::Result<u16> {
        let 监听 = TcpListener::bind((self.主机.as_str(), self.端口)).await?;
        let 实端口 = 监听.local_addr()?.port();
        logging::打(
            logging::日志级别::常规,
            &format!("OneBot HTTP 动作服务：http://{}:{}", self.主机, 实端口),
            None,
        );
        tokio::spawn(async move {
            loop {
                let (流, _) = match 监听.accept().await {
                    Ok(x) => x,
                    Err(_) => continue,
                };
                let 我 = Arc::clone(&self);
                tokio::spawn(async move {
                    let _ = 我.服务一个连接(流).await;
                });
            }
        });
        Ok(实端口)
    }

    async fn 服务一个连接(&self, mut 流: TcpStream) -> std::io::Result<()> {
        let mut 缓: Vec<u8> = Vec::with_capacity(8192);
        loop {
            // 读到完整请求头（\r\n\r\n）
            let 头尾 = loop {
                if let Some(i) = find(&缓, b"\r\n\r\n") {
                    break i;
                }
                let mut 临时 = [0u8; 4096];
                let n = 流.read(&mut 临时).await?;
                if n == 0 {
                    return Ok(());
                }
                缓.extend_from_slice(&临时[..n]);
                if 缓.len() > 1024 * 1024 {
                    return Ok(()); // 头太大，掐
                }
            };

            let 头区 = String::from_utf8_lossy(&缓[..头尾]).to_string();
            let mut 行组 = 头区.split("\r\n");
            let 请求行 = 行组.next().unwrap_or("");
            let mut 部件 = 请求行.split_whitespace();
            let 方法 = 部件.next().unwrap_or("").to_string();
            let 路径 = 部件.next().unwrap_or("/").to_string();

            // 头字段
            let mut token头 = String::new();
            let mut 版本头 = String::new();
            let mut 长度 = 0usize;
            for h in 行组 {
                if let Some((k, v)) = h.split_once(':') {
                    let k = k.trim().to_lowercase();
                    let v = v.trim();
                    match k.as_str() {
                        "authorization" => token头 = v.to_string(),
                        "x-onebot-version" => 版本头 = v.to_string(),
                        "content-length" => 长度 = v.parse().unwrap_or(0),
                        _ => {}
                    }
                }
            }

            let 体起 = 头尾 + 4;
            while 缓.len() < 体起 + 长度 {
                let mut 临时 = [0u8; 4096];
                let n = 流.read(&mut 临时).await?;
                if n == 0 {
                    break;
                }
                缓.extend_from_slice(&临时[..n]);
            }
            let 体 = 缓[体起..体起.saturating_add(长度).min(缓.len())].to_vec();
            缓.drain(..体起 + 长度.min(缓.len().saturating_sub(体起)));

            let (码, 回) = self.路由(&方法, &路径, &token头, &版本头, &体);
            let 回体 = serde_json::to_string(&回).unwrap_or_else(|_| "{}".into());
            let 响应 = format!(
                "HTTP/1.1 {} {}\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: {}\r\nConnection: keep-alive\r\n\r\n",
                码, 状态短语(码), 回体.len()
            );
            流.write_all(响应.as_bytes()).await?;
            流.write_all(回体.as_bytes()).await?;
            流.flush().await?;
        }
    }

    fn 校验(&self, token头: &str) -> bool {
        if self.token.is_empty() {
            return true;
        }
        token头 == format!("Bearer {}", self.token)
    }

    fn 路由(&self, 方法: &str, 路径: &str, token头: &str, 版本头: &str, 体: &[u8]) -> (u16, Value) {
        if !self.校验(token头) {
            return (401, 失败结果(1403, "token 不对"));
        }
        let 纯路径 = 路径.trim_start_matches('/').split('?').next().unwrap_or("");

        if 方法.eq_ignore_ascii_case("GET") {
            if matches!(纯路径, "" | "status" | "get_status") {
                return (200, self.协议端.处理动作("get_status", &serde_json::json!({})));
            }
            return (404, 失败结果(1404, &format!("不认识的路径：{}", 纯路径)));
        }
        if !方法.eq_ignore_ascii_case("POST") {
            return (404, 失败结果(1404, &format!("不支持的方法：{}", 方法)));
        }

        let mut 参数: Value = match serde_json::from_slice(体) {
            Ok(v) => v,
            Err(_) => return (400, 失败结果(1400, "请求体不是 JSON")),
        };
        if !参数.is_object() {
            参数 = serde_json::json!({});
        }
        let 动作 = v12::动作名(纯路径, Some(&参数));
        if let Some(obj) = 参数.as_object_mut() {
            obj.remove("action");
        }
        // 请求体两种形状都认：{"action":..,"params":{...}}（标准）或 {"action":.., 直接平铺参数}。
        // 有 "params" 这层就把它摊上来，免得动作收到 {"params":{...}} 而不是真参数。
        if let Some(内) = 参数.get("params").cloned() {
            if let Some(内obj) = 内.as_object() {
                if let Some(obj) = 参数.as_object_mut() {
                    obj.remove("params");
                    for (k, v) in 内obj {
                        obj.insert(k.clone(), v.clone());
                    }
                }
            }
        }
        if 动作.is_empty() {
            return (400, 失败结果(1400, "没给 action"));
        }

        // 按 12 还是 11 处理（向下兼容：11 的老调用一条都不命中）
        let 十二 = v12::是十二(纯路径, Some(&参数), 版本头);
        if logging::要(logging::日志级别::详细, None) {
            let 短 = serde_json::to_string(&参数).unwrap_or_default();
            logging::打(
                logging::日志级别::详细,
                &format!(
                    "动作 {}{} 参数 {}{}",
                    动作,
                    if 十二 { "（12）" } else { "" },
                    &短[..短.len().min(300)],
                    if 短.len() > 300 { "…" } else { "" }
                ),
                None,
            );
        }

        let 结果 = if 十二 && 动作 == "get_supported_actions" {
            v12::转结果(
                &动作,
                &serde_json::json!({"status":"ok","retcode":0,"data":[]}),
                Some(self.协议端.平台()),
            )
        } else if 十二 {
            let (实动作, 实参) = v12::动作(&动作, Some(&参数));
            v12::转结果(
                &动作,
                &self.协议端.处理动作(&实动作, &实参),
                Some(self.协议端.平台()),
            )
        } else {
            self.协议端.处理动作(&动作, &参数)
        };

        if logging::要(logging::日志级别::追踪, None) {
            logging::打(
                logging::日志级别::追踪,
                &format!(
                    "动作 {} 回 status={} retcode={}",
                    动作,
                    结果.get("status").and_then(|v| v.as_str()).unwrap_or(""),
                    结果.get("retcode").cloned().unwrap_or(Value::Null)
                ),
                None,
            );
        }
        (200, 结果)
    }
}

fn find(hay: &[u8], needle: &[u8]) -> Option<usize> {
    hay.windows(needle.len()).position(|w| w == needle)
}

fn 状态短语(码: u16) -> &'static str {
    match 码 {
        200 => "OK",
        400 => "Bad Request",
        401 => "Unauthorized",
        404 => "Not Found",
        500 => "Internal Server Error",
        _ => "OK",
    }
}
