//! onebot端.rs —— OneBot 侧对具体连接的最小契约（对应 Python 服务端.py 的 `OneBot端`）
//!
//! 具体连接（QQ / 哔哩哔哩 / 抖音 的 协议端）实现 [`协议端`] 这个 trait：
//!   · `投递` 直接用（所有事件都是「一句话 + 若干段」，与平台无关）
//!   · `处理动作` 必须自己实现（那是平台专属的知识）
//!   · 帧、通道、HTTP、投递、事件流水、计数 全部复用，接第二个平台时这一行都不用改。
//!
//! 协议版本 决定往机器人推哪一代事件格式：
//!   "12"  推 OneBot 12 事件（默认）；"11" 回落原样推 OneBot 11。
//! 动作侧不用这个开关：11 和 12 的名字同时都认，谁发谁选代。
//!
//! 结果在 Rust 侧统一用 [`serde_json::Value`] 承载 OneBot 结果对象
//! （{"status","retcode","message","data"}），跟 Python dict 一一对应。

use std::path::PathBuf;
use std::sync::atomic::{AtomicI64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

use serde_json::{json, Value};

use crate::logging;
use crate::v12;

// ---------------------------------------------------------------- 自家流水
// 协议端自己也留一份「投给机器人的事件」，连接控制台的「聊天记录」读这份。
// **不去读 机器/日志/events.jsonl**：那是机器人自己的流水，样本和日志各归各家。
//
// 日志根与 Python 侧 层路径.日志根 同一处（<Bot>/连接/数据/账号/<平台>/<uin>/日志 的公共祖先
// 由平台端给出；这里只兜一个默认）。可由 ONEBOT_日志根 环境变量覆盖，便于和 Python 侧对齐。
fn 流水路() -> PathBuf {
    let 根 = std::env::var("ONEBOT_日志根")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("日志"));
    根.join("事件流水.jsonl")
}

const 流水上限: u64 = 8 * 1024 * 1024;

static 流水锁: Mutex<()> = Mutex::new(());

/// 把一条投递出去的事件按行落到 日志/事件流水.jsonl（格式与机器人侧一致）。
pub fn 记流水(事件: &Value, 体: &str) {
    use std::io::Write;
    let 路 = 流水路();
    if let Some(dir) = 路.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let 行 = json!({
        "ts": chrono::Local::now().format("%Y-%m-%d %H:%M:%S").to_string(),
        "type": format!("{}/{}",
            事件.get("post_type").and_then(|v| v.as_str()).unwrap_or(""),
            事件.get("message_type").and_then(|v| v.as_str())
                .or_else(|| 事件.get("meta_event_type").and_then(|v| v.as_str()))
                .or_else(|| 事件.get("notice_type").and_then(|v| v.as_str()))
                .unwrap_or("")),
        "mid": 事件.get("message_id").cloned().unwrap_or(Value::Null),
        "uid": 事件.get("user_id").cloned().unwrap_or(Value::Null),
        "gid": 事件.get("group_id").cloned().unwrap_or(Value::Null),
        "self": 事件.get("self_id").cloned().unwrap_or(Value::Null),
        "body": 体,
    });
    let _守 = 流水锁.lock().unwrap_or_else(|e| e.into_inner());
    // 超限滚动：.1 备份
    if 流水上限 != 0 {
        if let Ok(md) = std::fs::metadata(&路) {
            if md.len() > 流水上限 {
                let 旧 = 路.with_extension("jsonl.1");
                let _ = std::fs::remove_file(&旧);
                let _ = std::fs::rename(&路, &旧);
            }
        }
    }
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(&路) {
        if let Ok(s) = serde_json::to_string(&行) {
            let _ = writeln!(f, "{}", s);
        }
    }
}

// ---------------------------------------------------------------- 计数
#[derive(Default)]
pub struct 计数表 {
    收包: AtomicI64,
    发包: AtomicI64,
    事件: AtomicI64,
    收到字节: AtomicI64,
    发出字节: AtomicI64,
}

impl 计数表 {
    pub fn 加(&self, 键: &str, 量: i64, 字节: i64) {
        let (计, 字) = match 键 {
            "收包" => (&self.收包, &self.收到字节),
            "发包" => (&self.发包, &self.发出字节),
            "事件" => (&self.事件, &self.收到字节), // 事件字节归到收到（近似）
            _ => return,
        };
        计.fetch_add(量, Ordering::Relaxed);
        if 字节 != 0 {
            字.fetch_add(字节, Ordering::Relaxed);
        }
    }

    pub fn 快照(&self) -> Value {
        json!({
            "收包": self.收包.load(Ordering::Relaxed),
            "发包": self.发包.load(Ordering::Relaxed),
            "事件": self.事件.load(Ordering::Relaxed),
            "收到字节": self.收到字节.load(Ordering::Relaxed),
            "发出字节": self.发出字节.load(Ordering::Relaxed),
        })
    }
}

/// 进程内共享一份计数。
pub fn 计数() -> &'static 计数表 {
    static P: OnceLock<计数表> = OnceLock::new();
    P.get_or_init(计数表::default)
}

// ---------------------------------------------------------------- 投递通道
/// 本机回环投递的 HTTP 客户端：绝不走系统代理（桌面 http_proxy 常把 127.0.0.1 塞进代理，
/// 代理回 502，事件全丢）。reqwest 默认不读环境代理，这里再显式关一次保险。
fn 本机直连() -> reqwest::Client {
    static C: OnceLock<reqwest::Client> = OnceLock::new();
    C.get_or_init(|| {
        reqwest::Client::builder()
            .no_proxy()
            .timeout(std::time::Duration::from_secs(8))
            .build()
            .unwrap_or_default()
    })
    .clone()
}

/// 事件广播总线（WS 广播用；这里给个钩子，网络层可挂监听）。
pub struct 总线 {
    监听: Mutex<Vec<Box<dyn Fn(&str) + Send>>>,
}

impl 总线 {
    fn 新建() -> Self {
        Self { 监听: Mutex::new(Vec::new()) }
    }
    pub fn 挂(&self, f: Box<dyn Fn(&str) + Send>) {
        self.监听.lock().unwrap_or_else(|e| e.into_inner()).push(f);
    }
    pub fn 广播(&self, 文本: &str) {
        for f in self.监听.lock().unwrap_or_else(|e| e.into_inner()).iter() {
            f(文本);
        }
    }
}

pub fn 总线() -> &'static 总线 {
    static P: OnceLock<总线> = OnceLock::new();
    P.get_or_init(总线::新建)
}

// ---------------------------------------------------------------- 协议端契约
/// 具体连接（平台协议端）实现这个 trait。对应 Python 侧「继承 `OneBot端` 并实现 `处理动作`」。
pub trait 协议端: Send + Sync {
    /// 这个连接是哪个平台（12 事件的 self.platform 用它）。
    fn 平台(&self) -> &str {
        "qq"
    }
    /// 往机器人推哪一代事件格式："12"（默认）或 "11"。
    fn 协议版本(&self) -> &str {
        "12"
    }
    /// 投递到哪（机器人 HTTP 入口）。""/"off"/"none"/"-" = 不投（只供接口不喂机器人）。
    fn 投递地址(&self) -> Option<&str>;
    /// 把 OneBot 的 action 翻译成这个平台的动作，返回 OneBot 结果对象。
    /// 对应 Python 的 `处理动作`，必须实现。
    fn 处理动作(&self, action: &str, params: &Value) -> Value;

    /// 把一条事件抛给机器人（HTTP 投递 + 记流水 + WS 广播）。默认实现，直接复用。
    fn 投递(&self, 事件: &Value) {
        let 地 = self.投递地址().unwrap_or("").trim().to_lowercase();
        if 地.is_empty() || 地 == "off" || 地 == "none" || 地 == "-" {
            return;
        }
        let 体 = serde_json::to_string(事件).unwrap_or_else(|_| "{}".into());
        let 发 = if self.协议版本().trim() != "11" {
            serde_json::to_string(&v12::转事件(事件, Some(self.平台())))
                .unwrap_or_else(|_| "{}".into())
        } else {
            体.clone()
        };

        // 1. HTTP 投递（POST 给机器人）—— 本机直连、不走代理
        let 地址 = self.投递地址().unwrap().to_string();
        let 体字节 = 发.clone();
        let rt = tokio::runtime::Handle::try_current();
        let 送 = match rt {
            Ok(h) => {
                // 已在 tokio runtime 里：阻塞等会死锁，spawn 后不等（事件投递本就是尽力送达）
                h.spawn(async move {
                    let _ = 本机直连()
                        .post(&地址)
                        .header("Content-Type", "application/json")
                        .body(体字节)
                        .send()
                        .await;
                });
                true
            }
            Err(_) => {
                // 不在 runtime：临时开一个单次 runtime 送出去
                let (tx, rx) = std::sync::mpsc::channel();
                std::thread::spawn(move || {
                    let rt2 = tokio::runtime::Builder::new_current_thread()
                        .enable_all()
                        .build();
                    let ok = match rt2 {
                        Ok(rt) => rt.block_on(async {
                            本机直连()
                                .post(&地址)
                                .header("Content-Type", "application/json")
                                .body(体字节)
                                .send()
                                .await
                                .is_ok()
                        }),
                        Err(_) => false,
                    };
                    let _ = tx.send(ok);
                });
                rx.recv().unwrap_or(false)
            }
        };
        if 送 {
            计数().加("事件", 1, 0);
            记流水(事件, &体); // 流水一律记 11 的原形：控制台按一套字段看
        } else {
            logging::打(logging::日志级别::错误, "投递事件失败", None);
        }

        // 2. WS 广播（推给所有已连接的 WS 客户端）
        总线().广播(&发);
    }
}

// ---------------------------------------------------------------- 便捷包装
/// 把一个 [`协议端`] 装进 Arc，供动作服务持有。
pub type 端 = Arc<dyn 协议端>;

/// 构造 OneBot 结果对象（失败）。与 Python `{"status":"failed","retcode":…}` 对齐。
pub fn 失败结果(码: i32, 信息: &str) -> Value {
    json!({"status": "failed", "retcode": 码, "message": 信息, "data": null})
}
