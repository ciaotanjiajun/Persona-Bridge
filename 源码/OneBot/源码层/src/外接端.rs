//! 外接端.rs —— 一个「平台协议端」，它的 `处理动作` 全部转发给外接的 Python 协议层。
//!
//! B 站 / 抖音：平台知识在 Python（`协议端.py` 的 `处理动作`），OneBot 共用层在 Rust。
//! 这个 `外接端` 就是两者之间的适配器——实现统一 trait，但 `处理动作` 不自己算，
//! 而是经 [`动作后端`] 转发给 Python worker。事件投递也走统一骨架（HTTP 给机器人）。
//!
//! 于是三平台在 Rust 侧是同一个 trait、同一份 `动作服务`：
//!   QQ     → QQ桥（协议层本身是 Rust，直调）
//!   B站/抖音 → 外接端（协议层是 Python，转发）

use std::sync::Arc;

use serde_json::Value;

use crate::onebot端::协议端;
use crate::动作后端::动作后端;

pub struct 外接端 {
    平台名: String,
    投递址: String,
    协议版本: String,
    后端: Arc<动作后端>,
}

impl 外接端 {
    pub fn 新建(
        平台名: &str,
        投递址: &str,
        协议版本: &str,
        后端: Arc<动作后端>,
    ) -> Arc<Self> {
        Arc::new(Self {
            平台名: 平台名.to_string(),
            投递址: 投递址.to_string(),
            协议版本: 协议版本.to_string(),
            后端,
        })
    }
}

impl 协议端 for 外接端 {
    fn 平台(&self) -> &str {
        &self.平台名
    }
    fn 协议版本(&self) -> &str {
        &self.协议版本
    }
    fn 投递地址(&self) -> Option<&str> {
        Some(&self.投递址)
    }

    /// 转发给 Python 协议层；Python 不在时同步等不到结果会回失败（不会卡死整个 HTTP）。
    fn 处理动作(&self, action: &str, params: &Value) -> Value {
        // 这里是同步签名（统一 trait 约定），但转发要 await。开一次单次 runtime 送过去。
        let 后端 = Arc::clone(&self.后端);
        let action = action.to_string();
        let params = params.clone();
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let rt = tokio::runtime::Builder::new_current_thread()
                .enable_all()
                .build();
            let 回 = match rt {
                Ok(rt) => rt.block_on(后端.调(&action, &params)),
                Err(e) => serde_json::json!({"status":"failed","retcode":1500,
                    "message":format!("运行时起不来：{}", e),"data":null}),
            };
            let _ = tx.send(回);
        });
        rx.recv().unwrap_or_else(|_| serde_json::json!({
            "status": "failed", "retcode": 1500,
            "message": "动作后端没回话", "data": null
        }))
    }

    // 投递走统一骨架的默认 HTTP 投递（Python 侧不再自己投，避免双投）。
    // 若想让 Python 自己投，把这里覆盖成转发即可；默认统一走 Rust。
}
