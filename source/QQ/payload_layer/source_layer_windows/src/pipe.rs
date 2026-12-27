//! QHP1 帧（与协议端 帧会话.py 逐字节一致）+ Windows 命名管道服务端
//!
//! 帧 = 40 字节头 + cmd + msg + body（全小端）
//! 管道名（与协议端 OneBot/服务端.py 约定一致）：
//!   \\.\pipe\qqhook-control-<pid>  控制：协议端发 op=2 发请求 → 载荷真发包 → 回 op=3 应答
//!   \\.\pipe\qqhook-recv-<pid>     接收：载荷把收包（op=6 帧，request_id=seq）推给协议端
//! pid = QQ 主进程 pid（= std::process::id()）。

use crate::win::*;
use std::collections::VecDeque;
use std::sync::{Condvar, Mutex};

/// QHP1 帧魔数
pub const MAGIC: u32 = 0x31504851;
/// 帧头长度
pub const 帧头长: usize = 40;

pub mod op {
    pub const 发请求: u16 = 2;
    pub const 发请求旧: u16 = 1;
    pub const 发应答: u16 = 3;
    pub const 收包: u16 = 6;
    pub const 登录态: u16 = 7;
    pub const 回执: u16 = 21;
}

/// 单帧体上限（防损坏长度把内存打爆）
const 体上限: usize = 8 * 1024 * 1024;

#[derive(Debug, Clone, Copy)]
pub struct 帧头 {
    pub magic: u32,
    pub version: u16,
    pub op: u16,
    pub request_id: u32,
    pub status: i32,
    pub flags: u32,
    pub cmd_len: u32,
    pub msg_len: u32,
    pub body_len: u32,
    pub value0: u64,
}

#[derive(Debug, Clone)]
pub struct 帧 {
    pub 头: 帧头,
    pub cmd: Vec<u8>,
    pub msg: Vec<u8>,
    pub body: Vec<u8>,
}

impl 帧头 {
    pub fn new(op: u16, request_id: u32) -> Self {
        Self {
            magic: MAGIC,
            version: 1,
            op,
            request_id,
            status: 0,
            flags: 0,
            cmd_len: 0,
            msg_len: 0,
            body_len: 0,
            value0: 0,
        }
    }
}

impl 帧 {
    pub fn new(op: u16, request_id: u32) -> Self {
        Self {
            头: 帧头::new(op, request_id),
            cmd: Vec::new(),
            msg: Vec::new(),
            body: Vec::new(),
        }
    }

    pub fn 编码(&self) -> Vec<u8> {
        let mut r = Vec::with_capacity(帧头长 + self.cmd.len() + self.msg.len() + self.body.len());
        r.extend_from_slice(&self.头.magic.to_le_bytes());
        r.extend_from_slice(&self.头.version.to_le_bytes());
        r.extend_from_slice(&self.头.op.to_le_bytes());
        r.extend_from_slice(&self.头.request_id.to_le_bytes());
        r.extend_from_slice(&self.头.status.to_le_bytes());
        r.extend_from_slice(&self.头.flags.to_le_bytes());
        r.extend_from_slice(&self.头.cmd_len.to_le_bytes());
        r.extend_from_slice(&self.头.msg_len.to_le_bytes());
        r.extend_from_slice(&self.头.body_len.to_le_bytes());
        r.extend_from_slice(&self.头.value0.to_le_bytes());
        r.extend_from_slice(&self.cmd);
        r.extend_from_slice(&self.msg);
        r.extend_from_slice(&self.body);
        r
    }

    pub fn 解码(data: &[u8]) -> Result<Self, String> {
        if data.len() < 帧头长 {
            return Err("数据不足".to_string());
        }
        let magic = u32::from_le_bytes([data[0], data[1], data[2], data[3]]);
        if magic != MAGIC {
            return Err("无效的 magic".to_string());
        }
        let 头 = 帧头 {
            magic,
            version: u16::from_le_bytes([data[4], data[5]]),
            op: u16::from_le_bytes([data[6], data[7]]),
            request_id: u32::from_le_bytes([data[8], data[9], data[10], data[11]]),
            status: i32::from_le_bytes([data[12], data[13], data[14], data[15]]),
            flags: u32::from_le_bytes([data[16], data[17], data[18], data[19]]),
            cmd_len: u32::from_le_bytes([data[20], data[21], data[22], data[23]]),
            msg_len: u32::from_le_bytes([data[24], data[25], data[26], data[27]]),
            body_len: u32::from_le_bytes([data[28], data[29], data[30], data[31]]),
            value0: u64::from_le_bytes([
                data[32], data[33], data[34], data[35], data[36], data[37], data[38], data[39],
            ]),
        };
        let (c, m, b) = (头.cmd_len as usize, 头.msg_len as usize, 头.body_len as usize);
        if c + m + b > 体上限 || data.len() < 帧头长 + c + m + b {
            return Err("数据不足".to_string());
        }
        Ok(Self {
            头,
            cmd: data[帧头长..帧头长 + c].to_vec(),
            msg: data[帧头长 + c..帧头长 + c + m].to_vec(),
            body: data[帧头长 + c + m..帧头长 + c + m + b].to_vec(),
        })
    }

    pub fn 命令名(&self) -> String {
        String::from_utf8_lossy(&self.cmd).to_string()
    }

    pub fn 设命令(&mut self, cmd: &str) {
        self.cmd = cmd.as_bytes().to_vec();
        self.头.cmd_len = self.cmd.len() as u32;
    }

    pub fn 设正文(&mut self, body: &[u8]) {
        self.body = body.to_vec();
        self.头.body_len = self.body.len() as u32;
    }
}

// ============ 管道读写原语 ============

fn 写全部(h: u64, data: &[u8]) -> Result<(), u32> {
    let mut off = 0usize;
    while off < data.len() {
        let mut 写 = 0u32;
        let n = (data.len() - off).min(0x100000) as u32;
        let ok = unsafe {
            WriteFile(
                h as HANDLE,
                data[off..].as_ptr() as *const _,
                n,
                &mut 写,
                std::ptr::null_mut(),
            )
        };
        if ok == 0 {
            return Err(unsafe { GetLastError() });
        }
        if 写 == 0 {
            return Err(0);
        }
        off += 写 as usize;
    }
    Ok(())
}

fn 读满(h: u64, buf: &mut [u8]) -> Result<(), u32> {
    let mut off = 0usize;
    while off < buf.len() {
        let mut 读 = 0u32;
        let n = (buf.len() - off).min(0x100000) as u32;
        let ok = unsafe {
            ReadFile(
                h as HANDLE,
                buf[off..].as_mut_ptr() as *mut _,
                n,
                &mut 读,
                std::ptr::null_mut(),
            )
        };
        if ok == 0 {
            return Err(unsafe { GetLastError() });
        }
        if 读 == 0 {
            return Err(0); // 对端关闭
        }
        off += 读 as usize;
    }
    Ok(())
}

fn 读一帧(h: u64) -> Result<帧, u32> {
    let mut 头字节 = [0u8; 帧头长];
    读满(h, &mut 头字节)?;
    let magic = u32::from_le_bytes([头字节[0], 头字节[1], 头字节[2], 头字节[3]]);
    if magic != MAGIC {
        return Err(0xFFFF_0001);
    }
    let cmd_len = u32::from_le_bytes([头字节[20], 头字节[21], 头字节[22], 头字节[23]]) as usize;
    let msg_len = u32::from_le_bytes([头字节[24], 头字节[25], 头字节[26], 头字节[27]]) as usize;
    let body_len = u32::from_le_bytes([头字节[28], 头字节[29], 头字节[30], 头字节[31]]) as usize;
    let 体长 = cmd_len + msg_len + body_len;
    if 体长 > 体上限 {
        return Err(0xFFFF_0002);
    }
    let mut 全 = Vec::with_capacity(帧头长 + 体长);
    全.extend_from_slice(&头字节);
    全.resize(帧头长 + 体长, 0);
    读满(h, &mut 全[帧头长..])?;
    帧::解码(&全).map_err(|_| 0xFFFF_0003)
}

// ============ recv 推送通道 ============

/// 当前 recv 管道句柄（协议端连上后存这里；0 = 无连接）
static RECV连接: Mutex<u64> = Mutex::new(0);
/// 待推送帧队列（收包钩子线程只入队不阻塞；独立线程写管道）
static 推队列: Mutex<VecDeque<Vec<u8>>> = Mutex::new(VecDeque::new());
static 推队列信号: Condvar = Condvar::new();

/// 推一帧收包（cmd=命令名，body=包体，seq 填进帧 request_id）。非阻塞，没连接时由发送线程丢弃。
pub fn 推收包带序(cmd: &str, body: &[u8], seq: u32) {
    let mut f = 帧::new(op::收包, seq);
    f.设命令(cmd);
    f.设正文(body);
    let bytes = f.编码();
    if let Ok(mut q) = 推队列.lock() {
        if q.len() >= 4096 {
            q.pop_front(); // 协议端长期不读时丢最旧，防无界堆积
        }
        q.push_back(bytes);
        推队列信号.notify_one();
    }
}

fn 推送线程() {
    loop {
        let bytes = {
            let mut q = match 推队列.lock() {
                Ok(g) => g,
                Err(_) => return,
            };
            while q.is_empty() {
                q = match 推队列信号.wait(q) {
                    Ok(g) => g,
                    Err(_) => return,
                };
            }
            q.pop_front().unwrap_or_default()
        };
        if bytes.is_empty() {
            continue;
        }
        let h = match RECV连接.lock() {
            Ok(g) => *g,
            Err(_) => 0,
        };
        if h == 0 {
            continue; // 没连上 → 丢
        }
        if 写全部(h, &bytes).is_err() {
            if let Ok(mut g) = RECV连接.lock() {
                if *g == h {
                    *g = 0;
                    unsafe { CloseHandle(h as HANDLE) };
                }
            }
        }
    }
}

fn 接收管道线程() {
    let 名 = 宽串(&format!(r"\\.\pipe\qqhook-recv-{}", std::process::id()));
    loop {
        let h = unsafe {
            CreateNamedPipeW(
                名.as_ptr(),
                PIPE_ACCESS_DUPLEX,
                PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT,
                1,
                65536,
                65536,
                0,
                std::ptr::null(),
            )
        };
        if h == INVALID_HANDLE_VALUE || h.is_null() {
            crate::日志("recv 管道创建失败，稍后重试");
            std::thread::sleep(std::time::Duration::from_millis(500));
            continue;
        }
        let ok = unsafe { ConnectNamedPipe(h, std::ptr::null_mut()) };
        if ok == 0 {
            let e = unsafe { GetLastError() };
            if e != ERROR_PIPE_CONNECTED {
                unsafe { CloseHandle(h) };
                std::thread::sleep(std::time::Duration::from_millis(200));
                continue;
            }
        }
        crate::日志("recv 管道：协议端已连接");
        if let Ok(mut g) = RECV连接.lock() {
            *g = h as u64;
        }
        // 等断开：写线程写失败会置 0 并关句柄；或 PeekNamedPipe 报错说明对端关了
        loop {
            std::thread::sleep(std::time::Duration::from_millis(300));
            let 现 = RECV连接.lock().map(|g| *g).unwrap_or(0);
            if 现 != h as u64 {
                break; // 写线程已关句柄
            }
            let mut avail = 0u32;
            let ok = unsafe {
                PeekNamedPipe(
                    h,
                    std::ptr::null_mut(),
                    0,
                    std::ptr::null_mut(),
                    &mut avail,
                    std::ptr::null_mut(),
                )
            };
            if ok == 0 {
                if let Ok(mut g) = RECV连接.lock() {
                    if *g == h as u64 {
                        *g = 0;
                        unsafe { CloseHandle(h) };
                    }
                }
                break;
            }
        }
        crate::日志("recv 管道：协议端断开，等待重连");
        std::thread::sleep(std::time::Duration::from_millis(100));
    }
}

// ============ control 服务线程 ============

fn 处理控制帧(h: u64, f: &帧) {
    match f.头.op {
        op::发请求 | op::发请求旧 => {
            let cmd = String::from_utf8_lossy(&f.cmd).to_string();
            let ok = unsafe { crate::hook::真发包(0, &cmd, &f.body) };
            crate::日志_节流(
                &format!("control 发请求 id={} cmd={} body_len={} -> 真发 {}", f.头.request_id, cmd, f.body.len(), if ok { "成功" } else { "失败(无service/未挂钩)" }),
                "发请求",
                20,
            );
            let mut 确认 = 帧::new(op::发应答, f.头.request_id);
            确认.头.status = if ok { 0 } else { -1 };
            确认.设命令(&cmd);
            let _ = 写全部(h, &确认.编码());
        }
        _ => {}
    }
}

/// 起管道服务：control 主循环 + recv 接收线程 + 推送发送线程（只调一次）
pub fn 服务线程() {
    std::thread::Builder::new()
        .name("qqhook-push".into())
        .spawn(推送线程)
        .ok();
    std::thread::Builder::new()
        .name("qqhook-recv".into())
        .spawn(接收管道线程)
        .ok();
    std::thread::Builder::new()
        .name("qqhook-ctrl".into())
        .spawn(|| {
            let 名 = 宽串(&format!(r"\\.\pipe\qqhook-control-{}", std::process::id()));
            loop {
                let h = unsafe {
                    CreateNamedPipeW(
                        名.as_ptr(),
                        PIPE_ACCESS_DUPLEX,
                        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT,
                        1,
                        65536,
                        65536,
                        0,
                        std::ptr::null(),
                    )
                };
                if h == INVALID_HANDLE_VALUE || h.is_null() {
                    crate::日志("control 管道创建失败，稍后重试");
                    std::thread::sleep(std::time::Duration::from_millis(500));
                    continue;
                }
                let ok = unsafe { ConnectNamedPipe(h, std::ptr::null_mut()) };
                if ok == 0 {
                    let e = unsafe { GetLastError() };
                    if e != ERROR_PIPE_CONNECTED {
                        unsafe { CloseHandle(h) };
                        std::thread::sleep(std::time::Duration::from_millis(200));
                        continue;
                    }
                }
                crate::日志("control 管道：协议端已连接");
                loop {
                    match 读一帧(h as u64) {
                        Ok(f) => 处理控制帧(h as u64, &f),
                        Err(e) => {
                            crate::日志(&format!("control 管道读帧结束 err=0x{:x}", e));
                            break;
                        }
                    }
                }
                unsafe {
                    DisconnectNamedPipe(h);
                    CloseHandle(h);
                }
                crate::日志("control 管道：协议端断开，等待重连");
                std::thread::sleep(std::time::Duration::from_millis(100));
            }
        })
        .ok();
}
