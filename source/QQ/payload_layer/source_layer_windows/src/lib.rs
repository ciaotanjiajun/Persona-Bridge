//! QQ 载荷层 · Windows 版（QQNT 9.9.36-53722 wrapper.node x64）
//!
//! 跟 Linux 版 `源码层` 同构的 Rust cdylib：注入 QQ 主进程后自启动 →
//! 挂钩 wrapper.node 三个函数（发包 / 响应收包 / 推送收包）→ 起命名管道服务
//! （\\.\pipe\qqhook-control-<pid> / \\.\pipe\qqhook-recv-<pid>）→ 和协议端说 QHP1 帧。
//!
//! 模块：
//!   · win.rs   Win32 FFI + VirtualQuery 安全读 + libc++ std::string 读
//!   · hook.rs  x64 内联挂钩（E9 + 跳板 + 近页中继）、3 个 naked stub、真发包
//!   · pipe.rs  QHP1 帧编解码 + 命名管道服务端
//!   · lib.rs   构造入口 / 日志 / 钩子处理入口 / 导出符号
//!
//! 构建：`构建.ps1`（rustc 1.100.1 + x86_64-pc-windows-gnu std/rust-mingw + rust-lld，零 crate 依赖）

#![allow(non_snake_case, non_camel_case_types, non_upper_case_globals)]

pub mod win;
pub mod hook;
pub mod pipe;

use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::OnceLock;

pub const 版本: &str = "qqhook-rs-win/0.1.0";

// ——— Windows QQNT 9.9.36-53722 wrapper.node 三个钩子 RVA（相对模块基址）———
// 发包：MSFService::SendMsfRequest（锚串 "msf.SendMsfRequest"）
const RVA_发包: u64 = 0x754964;
// 响应收包：task_manager DidRecvResponseData（锚串 "MSF recv seq:"）
const RVA_收包: u64 = 0x1c14718;
// 推送收包：task_manager InternalPushTask（锚串 "MSF task pushed seq:{} ..."）
const RVA_推送: u64 = 0x1c12af8;

/// 三个目标函数入口序言：push rbp; push r15; push r14（+ push r13 起）
const 目标序言: [u8; 5] = [0x55, 0x41, 0x57, 0x41, 0x56];

static 构造已起: AtomicBool = AtomicBool::new(false);
static 静态_初始化中: AtomicBool = AtomicBool::new(false);
static 静态_已初始化: AtomicBool = AtomicBool::new(false);
static 已起钩: AtomicBool = AtomicBool::new(false);
static 已起服务: AtomicBool = AtomicBool::new(false);

static 发包计数: AtomicUsize = AtomicUsize::new(0);
static 收包计数: AtomicUsize = AtomicUsize::new(0);
static 推送计数: AtomicUsize = AtomicUsize::new(0);

/// 进程内单例互斥量句柄（CreateMutexW 返回，故意不关闭，随进程存活）
static 进程锁句柄: AtomicUsize = AtomicUsize::new(0);

// ============ 日志 ============

fn 日志路径() -> &'static std::path::PathBuf {
    static 路: OnceLock<std::path::PathBuf> = OnceLock::new();
    路.get_or_init(|| {
        if let Ok(p) = std::env::var("QQHOOK_LOG") {
            if !p.is_empty() {
                return std::path::PathBuf::from(p);
            }
        }
        // 默认：DLL 同目录 qqhook.log
        let mut buf = [0u16; 1024];
        let w = win::宽串("qqhook.dll");
        let h = unsafe { win::GetModuleHandleW(w.as_ptr()) };
        let n = unsafe { win::GetModuleFileNameW(h, buf.as_mut_ptr(), buf.len() as u32) } as usize;
        let mut p = std::path::PathBuf::from(win::宽转串(&buf[..n.min(buf.len())]));
        p.pop();
        p.push("qqhook.log");
        p
    })
}

pub fn 日志(句: &str) {
    use std::io::Write;
    let 行 = format!("[{}][qqhook-win] {}\n", win::时刻串(), 句);
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(日志路径())
    {
        let _ = f.write_all(行.as_bytes());
    }
    let w: Vec<u16> = format!("[qqhook-win] {}\0", 句).encode_utf16().collect();
    unsafe { win::OutputDebugStringW(w.as_ptr()) };
}

/// 节流日志：每类前 20 条必写，之后每 `每n` 条写 1 条
pub fn 日志_节流(句: &str, 类: &str, 每n: usize) {
    use std::collections::HashMap;
    use std::sync::Mutex;
    static 表: OnceLock<Mutex<HashMap<String, usize>>> = OnceLock::new();
    let 映射 = 表.get_or_init(|| Mutex::new(HashMap::new()));
    let n = {
        let mut g = match 映射.lock() {
            Ok(g) => g,
            Err(_) => return,
        };
        let e = g.entry(类.to_string()).or_insert(0);
        *e += 1;
        *e
    };
    if n <= 20 || (每n > 0 && n % 每n == 0) {
        日志(句);
    }
}

// ============ 构造入口（.CRT$XCU 静态初始化器，LoadLibrary 时跑） ============

fn 是QQ主进程() -> bool {
    if std::env::var("QQHOOK_FORCE").ok().as_deref() == Some("1") {
        return true;
    }
    let 命令行 = win::命令行();
    if 命令行.contains("--type=") || 命令行.contains("renderer") || 命令行.contains("gpu-process") {
        return false;
    }
    let exe = win::当前exe路径().to_ascii_lowercase();
    exe.ends_with("qq.exe")
}

#[used]
#[link_section = ".CRT$XCU"]
static 构造登记: unsafe extern "system" fn() = 载荷构造;

unsafe extern "system" fn 载荷构造() {
    if !是QQ主进程() {
        return;
    }
    if 构造已起.swap(true, Ordering::SeqCst) {
        return;
    }
    let _ = std::thread::Builder::new()
        .name("qqhook-init".into())
        .spawn(初始化线程);
}

/// 进程级单例：同名互斥量，防同一 QQ 进程被塞进多份载荷
fn 占进程锁() -> bool {
    let 名 = win::宽串(&format!("Local\\qqhook-win-lock-{}", std::process::id()));
    let h = unsafe { win::CreateMutexW(std::ptr::null(), 0, 名.as_ptr()) };
    if h.is_null() {
        return true; // 拿不到互斥量不阻塞载荷主流程
    }
    let 已存在 = unsafe { win::GetLastError() } == win::ERROR_ALREADY_EXISTS;
    if 已存在 {
        unsafe { win::CloseHandle(h) };
        return false;
    }
    进程锁句柄.store(h as usize, Ordering::SeqCst);
    true
}

fn 初始化线程() {
    日志(&format!("载荷已载入 pid={} 版本={}", std::process::id(), 版本));
    if !占进程锁() {
        日志("进程锁已被占（本进程已有载荷在跑），本份退出");
        return;
    }
    for i in 0..100u32 {
        let r = qqhook_rs_init();
        if r == 0 {
            日志(&format!("qqhook_rs_init 第 {} 次成功", i + 1));
            return;
        }
        if i == 0 || i % 10 == 0 {
            日志(&format!("qqhook_rs_init 第 {} 次返回 {}（等 wrapper.node 加载）", i + 1, r));
        }
        std::thread::sleep(std::time::Duration::from_millis(100));
    }
    日志("qqhook_rs_init 重试 100 次仍失败，放弃");
}

// ============ 钩子处理入口（由 naked stub 以 Windows x64 ABI 调入） ============

unsafe extern "system" fn 发包_处理入口(service: u64, cmd: u64, body: u64, _trace: u64, _completion: u64) {
    let _ = std::panic::catch_unwind(|| {
        // 捕获 service（主动发包用）
        if service > 0x10000 {
            let _ = hook::发包服务址.compare_exchange(0, service, Ordering::SeqCst, Ordering::SeqCst);
        }
        let n = 发包计数.fetch_add(1, Ordering::SeqCst) + 1;
        if n <= 10 || n % 200 == 0 {
            let cmd_str = if cmd == 0 { String::new() } else { win::读stdstring(cmd) };
            let (begin, end) = if body == 0 {
                (0, 0)
            } else {
                (
                    win::读u64(body).unwrap_or(0),
                    win::读u64(body + 8).unwrap_or(0),
                )
            };
            let 长 = if end > begin && end - begin <= 0x40000 { end - begin } else { 0 };
            日志(&format!(
                "截获发包 #{} service=0x{:x} cmd={} body_len={}",
                n, service, cmd_str, 长
            ));
        }
    });
}

unsafe extern "system" fn 收包_处理入口(this: u64, a1: u64, a2: u64, a3: u64, _a4: u64) {
    let _ = std::panic::catch_unwind(|| {
        let _ = (this, a2);
        收包计数.fetch_add(1, Ordering::SeqCst);
        if a1 == 0 {
            return;
        }
        // packet = *(a1)（slot 指针解一层）
        let packet = win::读u64(a1).unwrap_or(0);
        if packet == 0 {
            return;
        }
        // 响应包结构：+0x18 seq(u64)、+0x20 cmd(libc++ string)、+0x38 vec_ptr→{begin,end}、+0x40 err
        let seq = win::读u64(packet + 0x18).unwrap_or(0);
        let cmd = win::读stdstring(packet + 0x20);
        let vec_ptr = win::读u64(packet + 0x38).unwrap_or(0);
        let (begin, end) = if vec_ptr > 0x10000 {
            (
                win::读u64(vec_ptr).unwrap_or(0),
                win::读u64(vec_ptr + 8).unwrap_or(0),
            )
        } else {
            (0, 0)
        };
        let body = if begin != 0 && end > begin && end - begin <= 0x40000 {
            win::安全读(begin, (end - begin) as usize).unwrap_or_default()
        } else {
            Vec::new()
        };
        let n = 收包计数.load(Ordering::SeqCst);
        if n <= 30 || n % 500 == 0 {
            日志(&format!(
                "截获响应收包 #{} seq={} cmd={} body_len={} err3={} packet=0x{:x}",
                n, seq, cmd, body.len(), a3, packet
            ));
        }
        let 推cmd = if cmd.is_empty() {
            "trpc.msg.olpush.OlPushService.MsgPush"
        } else {
            cmd.as_str()
        };
        pipe::推收包带序(推cmd, &body, seq as u32);
    });
}

unsafe extern "system" fn 推送_处理入口(this: u64, slot: u64, _a2: u64, _a3: u64, _a4: u64) {
    let _ = std::panic::catch_unwind(|| {
        let _ = this;
        let n = 推送计数.fetch_add(1, Ordering::SeqCst) + 1;
        if slot == 0 {
            return;
        }
        let packet = win::读u64(slot).unwrap_or(0);
        if packet == 0 {
            return;
        }
        // 推送包结构（反汇编 0x1c12af8 推得）：C=*(packet)；cmd=C+0(string)；body=*(C+0x20)→{begin,end}；
        // seq=packet+0x58；packet+0x38 是另一 string（日志 uin 类字段）
        let ctx = win::读u64(packet).unwrap_or(0);
        let seq = win::读u64(packet + 0x58).unwrap_or(0);
        let cmd = if ctx != 0 { win::读stdstring(ctx) } else { String::new() };
        let vec_ptr = if ctx != 0 {
            win::读u64(ctx + 0x20).unwrap_or(0)
        } else {
            0
        };
        let (begin, end) = if vec_ptr > 0x10000 {
            (
                win::读u64(vec_ptr).unwrap_or(0),
                win::读u64(vec_ptr + 8).unwrap_or(0),
            )
        } else {
            (0, 0)
        };
        let body = if begin != 0 && end > begin && end - begin <= 0x40000 {
            win::安全读(begin, (end - begin) as usize).unwrap_or_default()
        } else {
            Vec::new()
        };
        if n <= 30 || n % 500 == 0 {
            let 头 = if ctx != 0 {
                win::安全读(ctx, 0x40)
                    .map(|b| b.iter().take(48).map(|x| format!("{:02x}", x)).collect::<String>())
                    .unwrap_or_default()
            } else {
                String::new()
            };
            let 尾 = win::安全读(packet, 0x80)
                .map(|b| b.iter().take(0x70).map(|x| format!("{:02x}", x)).collect::<String>())
                .unwrap_or_default();
            日志(&format!(
                "截获推送收包 #{} seq={} cmd={} body_len={} packet=0x{:x} ctx=0x{:x} ctx48={} packet70={}",
                n, seq, cmd, body.len(), packet, ctx, 头, 尾
            ));
        }
        let 推cmd = if cmd.is_empty() {
            "trpc.msg.olpush.OlPushService.MsgPush"
        } else {
            cmd.as_str()
        };
        pipe::推收包带序(推cmd, &body, seq as u32);
    });
}

// ============ 初始化 ============

fn 执行初始化() -> i32 {
    // 1) wrapper.node 基址
    let mut 基址 = win::模块基址("wrapper.node");
    if 基址 == 0 {
        基址 = win::模块基址_扫描("wrapper.node");
    }
    if 基址 == 0 {
        return 1; // 还没加载，等重试
    }
    // 2) 校验三个入口序言（QQ 升级后 RVA 变了会在这里明确失败，不瞎挂）
    let mut 目标 = [0u64; 3];
    for (i, rva) in [RVA_发包, RVA_收包, RVA_推送].iter().enumerate() {
        let 址 = 基址 + rva;
        match win::安全读(址, 目标序言.len()) {
            Some(b) if b.as_slice() == 目标序言 => 目标[i] = 址,
            Some(b) => 日志(&format!(
                "入口校验失败 base=0x{:x} rva=0x{:x} 实际字节={:02x?}（QQ 版本变了？）",
                rva, rva, b
            )),
            None => 日志(&format!("入口读失败 base=0x{:x} rva=0x{:x}", 基址, rva)),
        }
    }
    if 目标[0] == 0 {
        日志(&format!("发包入口校验失败 base=0x{:x}，放弃", 基址));
        return 2;
    }
    // 3) 装钩
    {
        if let Err(e) = hook::装发包钩(目标[0], 发包_处理入口, hook::on_send入口 as usize as u64) {
            日志(&format!("装发包钩失败: {}", e.0));
            return 2;
        }
        if 目标[1] != 0 {
            if let Err(e) = hook::装收包钩(目标[1], 收包_处理入口, hook::on_recv入口 as usize as u64) {
                日志(&format!("装收包钩失败: {}", e.0));
            }
        } else {
            日志("收包(响应)入口未校验通过，跳过");
        }
        if 目标[2] != 0 {
            if let Err(e) = hook::装推送钩(目标[2], 推送_处理入口, hook::on_push入口 as usize as u64) {
                日志(&format!("装推送钩失败: {}", e.0));
            }
        } else {
            日志("收包(推送)入口未校验通过，跳过");
        }
    }
    日志(&format!(
        "钩子安装完成 base=0x{:x} 发包=0x{:x} 收包=0x{:x} 推送=0x{:x}",
        基址, 目标[0], 目标[1], 目标[2]
    ));
    // 4) 管道服务（只起一次）
    if !已起服务.swap(true, Ordering::SeqCst) {
        pipe::服务线程();
        日志(&format!(
            "命名管道服务已起: \\\\.\\pipe\\qqhook-control-{} / \\\\.\\pipe\\qqhook-recv-{}",
            std::process::id(),
            std::process::id()
        ));
    }
    0
}

#[no_mangle]
pub extern "C" fn qqhook_rs_init() -> i32 {
    if 静态_已初始化.load(Ordering::Acquire) {
        return 0;
    }
    if 静态_初始化中.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire).is_err() {
        return 3;
    }
    let r = 执行初始化();
    静态_初始化中.store(false, Ordering::Release);
    if r == 0 {
        静态_已初始化.store(true, Ordering::Release);
        已起钩.store(true, Ordering::Release);
    }
    r
}

// ============ 导出符号（沿用 Linux 版命名） ============

#[no_mangle]
pub extern "C" fn qqhook_start_dynamic() -> i32 {
    if 已起钩.load(Ordering::SeqCst) {
        return 0;
    }
    let r = qqhook_rs_init();
    if r == 0 {
        已起钩.store(true, Ordering::SeqCst);
    }
    r
}

#[no_mangle]
pub extern "C" fn qqhook_stop_dynamic() -> i32 {
    match hook::全局卸() {
        Ok(_) => {
            已起钩.store(false, Ordering::SeqCst);
            静态_已初始化.store(false, Ordering::SeqCst);
            0
        }
        Err(_) => 1,
    }
}

#[no_mangle]
pub extern "C" fn qqhook_unload_dynamic() -> i32 {
    let r = qqhook_stop_dynamic();
    已起钩.store(false, Ordering::SeqCst);
    静态_已初始化.store(false, Ordering::SeqCst);
    r
}

#[no_mangle]
pub extern "C" fn qqhook_is_loaded() -> i32 {
    if 已起钩.load(Ordering::SeqCst) {
        1
    } else {
        0
    }
}

#[no_mangle]
pub extern "C" fn qqhook_rs_send_count() -> usize {
    发包计数.load(Ordering::SeqCst)
}

#[no_mangle]
pub extern "C" fn qqhook_rs_recv_count() -> usize {
    收包计数.load(Ordering::SeqCst) + 推送计数.load(Ordering::SeqCst)
}

#[no_mangle]
pub extern "C" fn qqhook_rs_push_count() -> usize {
    推送计数.load(Ordering::SeqCst)
}

#[no_mangle]
pub extern "C" fn qqhook_windows_version() -> u32 {
    0x0100
}
