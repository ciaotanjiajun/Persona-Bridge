//! 内联挂钩（Windows x64）
//!
//! 与 Linux 版 hook.rs 同一思路，差异：
//!   · 改页保护用 VirtualProtect（RWX → 写 → 还原），刷指令缓存 FlushInstructionCache
//!   · 跳板页自带 14 字节绝对间接跳 `FF 25 00000000 <u64>` 跳回 目标+覆盖长
//!   · 目标 E9 rel32 若离回调 >±2GB，先在 目标±2GB 内申请近页中继（同样 FF25 绝对跳）
//!   · stub 按 Windows x64 ABI：前 4 参 rcx/rdx/r8/r9，第 5 参 [rsp+0x28]；
//!     保存 7 个易失寄存器 + rsp 对齐(0x98) + 6 个 xmm，调 Rust 处理入口，恢复后尾跳跳板
//!
//! 栈布局（R = 进入 stub 时的 rsp，R%16==8；pushfq + 7 个 push 后 sub rsp,0x98 → S = R-0xD8）：
//!   S+0x00..0x1F 影子空间   S+0x20 第5参槽   S+0x30..0x8F xmm0-5
//!   S+0x98 r11 / S+0xA0 r10 / S+0xA8 r9 / S+0xB0 r8 / S+0xB8 rdx / S+0xC0 rcx / S+0xC8 rax
//!   S+0xD0 flags / S+0xD8 ret / S+0x100 原第5参（原 [R+0x28]）

use crate::win::*;
use core::sync::atomic::{AtomicU64, Ordering};

#[derive(Debug)]
pub struct HookError(pub String);

const 跳转长: usize = 5;
const 最小覆盖: usize = 5;

pub type 处理入口 = unsafe extern "system" fn(u64, u64, u64, u64, u64);

/// 发包入口地址（= 钩子目标，主动发包 真发包 调它走完整钩子链）
pub static 发包入口址: AtomicU64 = AtomicU64::new(0);
/// 发包服务对象（钩子捕获 rcx=service，主动发包用）
pub static 发包服务址: AtomicU64 = AtomicU64::new(0);

static 跳板_发包: AtomicU64 = AtomicU64::new(0);
static 处理_发包: AtomicU64 = AtomicU64::new(0);
static 跳板_收包: AtomicU64 = AtomicU64::new(0);
static 处理_收包: AtomicU64 = AtomicU64::new(0);
static 跳板_推送: AtomicU64 = AtomicU64::new(0);
static 处理_推送: AtomicU64 = AtomicU64::new(0);

// ============ 三个 naked stub（同一模板） ============

#[unsafe(naked)]
pub unsafe extern "system" fn on_send入口() -> ! {
    core::arch::naked_asm!(
        "pushfq",
        "push rax", "push rcx", "push rdx", "push r8", "push r9", "push r10", "push r11",
        "sub rsp, 0x98",
        "movups [rsp + 0x30], xmm0",
        "movups [rsp + 0x40], xmm1",
        "movups [rsp + 0x50], xmm2",
        "movups [rsp + 0x60], xmm3",
        "movups [rsp + 0x70], xmm4",
        "movups [rsp + 0x80], xmm5",
        // 栈布局（sub 0x98 之后，rsp=S）：S+0x30..0x8F xmm0-5；S+0x98 r11 / 0xA0 r10 /
        // 0xA8 r9 / 0xB0 r8 / 0xB8 rdx / 0xC0 rcx / 0xC8 rax / 0xD0 flags / 0xD8 ret / 0x100 第5参
        "mov rcx, [rsp + 0xC0]",
        "mov rdx, [rsp + 0xB8]",
        "mov r8,  [rsp + 0xB0]",
        "mov r9,  [rsp + 0xA8]",
        "mov rax, [rsp + 0x100]",
        "mov [rsp + 0x20], rax",
        "mov rax, [rip + {处理}]",
        "call rax",
        "movups xmm0, [rsp + 0x30]",
        "movups xmm1, [rsp + 0x40]",
        "movups xmm2, [rsp + 0x50]",
        "movups xmm3, [rsp + 0x60]",
        "movups xmm4, [rsp + 0x70]",
        "movups xmm5, [rsp + 0x80]",
        "add rsp, 0x98",
        "pop r11", "pop r10", "pop r9", "pop r8", "pop rdx", "pop rcx", "pop rax",
        "popfq",
        "mov rax, [rip + {跳板}]",
        "jmp rax",
        处理 = sym 处理_发包,
        跳板 = sym 跳板_发包,
    );
}

#[unsafe(naked)]
pub unsafe extern "system" fn on_recv入口() -> ! {
    core::arch::naked_asm!(
        "pushfq",
        "push rax", "push rcx", "push rdx", "push r8", "push r9", "push r10", "push r11",
        "sub rsp, 0x98",
        "movups [rsp + 0x30], xmm0",
        "movups [rsp + 0x40], xmm1",
        "movups [rsp + 0x50], xmm2",
        "movups [rsp + 0x60], xmm3",
        "movups [rsp + 0x70], xmm4",
        "movups [rsp + 0x80], xmm5",
        // 栈布局（sub 0x98 之后，rsp=S）：S+0x30..0x8F xmm0-5；S+0x98 r11 / 0xA0 r10 /
        // 0xA8 r9 / 0xB0 r8 / 0xB8 rdx / 0xC0 rcx / 0xC8 rax / 0xD0 flags / 0xD8 ret / 0x100 第5参
        "mov rcx, [rsp + 0xC0]",
        "mov rdx, [rsp + 0xB8]",
        "mov r8,  [rsp + 0xB0]",
        "mov r9,  [rsp + 0xA8]",
        "mov rax, [rsp + 0x100]",
        "mov [rsp + 0x20], rax",
        "mov rax, [rip + {处理}]",
        "call rax",
        "movups xmm0, [rsp + 0x30]",
        "movups xmm1, [rsp + 0x40]",
        "movups xmm2, [rsp + 0x50]",
        "movups xmm3, [rsp + 0x60]",
        "movups xmm4, [rsp + 0x70]",
        "movups xmm5, [rsp + 0x80]",
        "add rsp, 0x98",
        "pop r11", "pop r10", "pop r9", "pop r8", "pop rdx", "pop rcx", "pop rax",
        "popfq",
        "mov rax, [rip + {跳板}]",
        "jmp rax",
        处理 = sym 处理_收包,
        跳板 = sym 跳板_收包,
    );
}

#[unsafe(naked)]
pub unsafe extern "system" fn on_push入口() -> ! {
    core::arch::naked_asm!(
        "pushfq",
        "push rax", "push rcx", "push rdx", "push r8", "push r9", "push r10", "push r11",
        "sub rsp, 0x98",
        "movups [rsp + 0x30], xmm0",
        "movups [rsp + 0x40], xmm1",
        "movups [rsp + 0x50], xmm2",
        "movups [rsp + 0x60], xmm3",
        "movups [rsp + 0x70], xmm4",
        "movups [rsp + 0x80], xmm5",
        // 栈布局（sub 0x98 之后，rsp=S）：S+0x30..0x8F xmm0-5；S+0x98 r11 / 0xA0 r10 /
        // 0xA8 r9 / 0xB0 r8 / 0xB8 rdx / 0xC0 rcx / 0xC8 rax / 0xD0 flags / 0xD8 ret / 0x100 第5参
        "mov rcx, [rsp + 0xC0]",
        "mov rdx, [rsp + 0xB8]",
        "mov r8,  [rsp + 0xB0]",
        "mov r9,  [rsp + 0xA8]",
        "mov rax, [rsp + 0x100]",
        "mov [rsp + 0x20], rax",
        "mov rax, [rip + {处理}]",
        "call rax",
        "movups xmm0, [rsp + 0x30]",
        "movups xmm1, [rsp + 0x40]",
        "movups xmm2, [rsp + 0x50]",
        "movups xmm3, [rsp + 0x60]",
        "movups xmm4, [rsp + 0x70]",
        "movups xmm5, [rsp + 0x80]",
        "add rsp, 0x98",
        "pop r11", "pop r10", "pop r9", "pop r8", "pop rdx", "pop rcx", "pop rax",
        "popfq",
        "mov rax, [rip + {跳板}]",
        "jmp rax",
        处理 = sym 处理_推送,
        跳板 = sym 跳板_推送,
    );
}

// ============ x86-64 指令长度解码（同 Linux hook.rs） ============

fn 指令边界长(代码: &[u8]) -> usize {
    let mut off = 0usize;
    while off < 最小覆盖 {
        if off >= 代码.len() {
            return off;
        }
        let l = 单指令长(&代码[off..]);
        if l == 0 {
            return off;
        }
        off += l;
    }
    off
}

fn 单指令长(码: &[u8]) -> usize {
    let mut at = 0usize;
    while let Some(&byte) = 码.get(at) {
        if matches!(byte, 0x66 | 0x67 | 0xf0 | 0xf2 | 0xf3 | 0x2e | 0x3e | 0x26 | 0x36 | 0x64 | 0x65) {
            at += 1;
        } else {
            break;
        }
    }
    let mut rex = 0u8;
    if let Some(&byte) = 码.get(at) {
        if (0x40..=0x4f).contains(&byte) {
            rex = byte;
            at += 1;
        }
    }
    let opcode = match 码.get(at) {
        Some(&o) => o,
        None => return 0,
    };
    at += 1;
    let modrm = |at: usize, 码: &[u8]| -> Option<usize> {
        let byte = *码.get(at)?;
        let mode = byte >> 6;
        let rm = byte & 7;
        let mut length = 1;
        if mode != 3 && rm == 4 {
            length += 1;
        }
        match mode {
            0 if rm == 5 => length += 4,
            1 => length += 1,
            2 => length += 4,
            _ => {}
        }
        Some(length)
    };
    match opcode {
        0x50..=0x5f | 0x90 | 0x98 | 0x99 | 0xc3 | 0xcc | 0xc9 | 0xf4 => at,
        0x0f => {
            let second = match 码.get(at) {
                Some(&b) => b,
                None => return 0,
            };
            at += 1;
            match second {
                0x1e | 0x1f | 0x57 | 0x10 | 0x11 => at + modrm(at, 码).unwrap_or(0),
                0x05 | 0x0b | 0x31 => at,
                _ => return 0,
            }
        }
        0xff | 0x89 | 0x8b | 0x8d | 0x85 | 0x84 | 0x01 | 0x03 | 0x29 | 0x2b | 0x39 | 0x3b | 0x31
        | 0x33 | 0x09 | 0x21 | 0x23 => at + modrm(at, 码).unwrap_or(0),
        0x83 => at + modrm(at, 码).unwrap_or(0) + 1,
        0x81 | 0xc7 | 0x05 | 0x0d | 0x25 | 0x2d | 0x35 | 0x3d => at + modrm(at, 码).unwrap_or(0) + 4,
        0xc6 | 0xb0..=0xb7 => at + modrm(at, 码).unwrap_or(0) + 1,
        0xe8 | 0xe9 => at + 4,
        0xeb => at + 1,
        0x68 => at + 4,
        0x6a => at + 1,
        0xa8 => at + 1,
        0xb8..=0xbf => at + if rex & 0x08 != 0 { 8 } else { 4 },
        _ => return 0,
    }
}

// ============ 安装 / 卸载 ============

struct 已装记录 {
    目标: u64,
    覆盖长: usize,
    原字节: Vec<u8>,
    跳板: u64,
    中继: u64,
}

static 已装表: std::sync::Mutex<Vec<已装记录>> = std::sync::Mutex::new(Vec::new());

fn 申请页(优先: u64) -> u64 {
    unsafe { VirtualAlloc(优先 as *mut _, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE) as u64 }
}

/// 在 目标 ±2GB 内找空闲 64K 粒度地址并分配一页（给 E9 rel32 做中继）
fn 申请近页(目标: u64) -> u64 {
    let 步 = 0x10000u64;
    let mut 游 = 目标.saturating_sub(0x7000_0000) & !0xFFFF;
    if 游 < 0x10000 {
        游 = 0x10000;
    }
    let 上 = 目标.saturating_add(0x7000_0000);
    while 游 < 上 {
        let mut mbi: MEMORY_BASIC_INFORMATION = unsafe { std::mem::zeroed() };
        let r = unsafe {
            VirtualQuery(
                游 as *const _,
                &mut mbi,
                std::mem::size_of::<MEMORY_BASIC_INFORMATION>(),
            )
        };
        if r == 0 {
            break;
        }
        if mbi.State == MEM_FREE && mbi.RegionSize >= 0x1000 {
            let p = 申请页(游);
            if p != 0 {
                return p;
            }
        }
        // 跳过整个已占用区域（步进对齐）
        let 下一 = (游 + 步).max((mbi.BaseAddress as u64).saturating_add(mbi.RegionSize as u64));
        游 = (下一 + 步 - 1) & !(步 - 1);
    }
    0
}

/// 往一页里写代码并改为 RX
unsafe fn 写代码页(址: u64, 内容: &[u8]) -> Result<(), HookError> {
    std::ptr::copy_nonoverlapping(内容.as_ptr(), 址 as *mut u8, 内容.len());
    let mut 旧 = 0u32;
    if VirtualProtect(址 as *mut _, 0x1000, PAGE_EXECUTE_READ, &mut 旧) == 0 {
        return Err(HookError(format!("VirtualProtect 代码页 0x{:x} 失败", 址)));
    }
    FlushInstructionCache(GetCurrentProcess(), 址 as *const _, 内容.len());
    Ok(())
}

/// 装一个内联钩：目标入口 → E9(回调)，跳板 = 原字节 + FF25 回 目标+覆盖长
unsafe fn 装钩(目标: u64, 回调: u64, 跳板槽: &AtomicU64) -> Result<(usize, Vec<u8>, u64, u64), HookError> {
    let 窗口 = 安全读(目标, 32).ok_or_else(|| HookError(format!("读目标 0x{:x} 失败", 目标)))?;
    if 窗口[0] == 0xE9 || 窗口[0] == 0xCC {
        return Err(HookError(format!(
            "目标 0x{:x} 首字节 {:02x} 已被挂钩/断点，拒绝重复安装",
            目标, 窗口[0]
        )));
    }
    let 覆盖长 = 指令边界长(&窗口);
    if 覆盖长 < 跳转长 || 覆盖长 > 20 {
        return Err(HookError(format!(
            "覆盖长 {} 非法（窗口 {:02x?}）",
            覆盖长,
            &窗口[..8.min(窗口.len())]
        )));
    }
    let 原字节 = 窗口[..覆盖长].to_vec();

    // 1) 跳板页：原字节 + FF 25 00000000 <目标+覆盖长>
    let 跳板 = 申请页(0);
    if 跳板 == 0 {
        return Err(HookError("VirtualAlloc 跳板页失败".into()));
    }
    let mut 跳板内容 = Vec::with_capacity(覆盖长 + 14);
    跳板内容.extend_from_slice(&原字节);
    跳板内容.extend_from_slice(&[0xFF, 0x25, 0x00, 0x00, 0x00, 0x00]);
    跳板内容.extend_from_slice(&(目标 + 覆盖长 as u64).to_le_bytes());
    写代码页(跳板, &跳板内容)?;

    // 2) 目标 E9（超 ±2GB 时用近页中继）
    let mut 中继 = 0u64;
    let disp = 回调 as i64 - (目标 as i64 + 跳转长 as i64);
    let 跳向 = if (i32::MIN as i64..=i32::MAX as i64).contains(&disp) {
        回调
    } else {
        中继 = 申请近页(目标);
        if 中继 == 0 {
            let _ = VirtualFree(跳板 as *mut _, 0, MEM_RELEASE);
            return Err(HookError(format!("目标 0x{:x} ±2GB 内无空闲页可放中继", 目标)));
        }
        let mut r = [0u8; 14];
        r[0] = 0xFF;
        r[1] = 0x25;
        r[6..14].copy_from_slice(&回调.to_le_bytes());
        写代码页(中继, &r)?;
        let d = 中继 as i64 - (目标 as i64 + 跳转长 as i64);
        if !(i32::MIN as i64..=i32::MAX as i64).contains(&d) {
            let _ = VirtualFree(中继 as *mut _, 0, MEM_RELEASE);
            let _ = VirtualFree(跳板 as *mut _, 0, MEM_RELEASE);
            return Err(HookError("中继仍超出 E9 范围".into()));
        }
        中继
    };

    let mut 改 = vec![0x90u8; 覆盖长];
    改[0] = 0xE9;
    改[1..5].copy_from_slice(&((跳向 as i64 - (目标 as i64 + 跳转长 as i64)) as i32).to_le_bytes());
    let mut 旧保护 = 0u32;
    if VirtualProtect(目标 as *mut _, 覆盖长, PAGE_EXECUTE_READWRITE, &mut 旧保护) == 0 {
        let _ = VirtualFree(跳板 as *mut _, 0, MEM_RELEASE);
        if 中继 != 0 {
            let _ = VirtualFree(中继 as *mut _, 0, MEM_RELEASE);
        }
        return Err(HookError(format!("VirtualProtect 目标 0x{:x} 失败", 目标)));
    }
    std::ptr::copy_nonoverlapping(改.as_ptr(), 目标 as *mut u8, 覆盖长);
    let mut 临时 = 0u32;
    VirtualProtect(目标 as *mut _, 覆盖长, 旧保护, &mut 临时);
    FlushInstructionCache(GetCurrentProcess(), 目标 as *const _, 覆盖长);

    跳板槽.store(跳板, Ordering::SeqCst);
    Ok((覆盖长, 原字节, 跳板, 中继))
}

fn 登记(记: 已装记录) {
    if let Ok(mut g) = 已装表.lock() {
        g.push(记);
    }
}

pub fn 装发包钩(目标: u64, 处理: 处理入口, 回调: u64) -> Result<(), HookError> {
    if 发包入口址.load(Ordering::SeqCst) != 0 {
        return Ok(());
    }
    处理_发包.store(处理 as usize as u64, Ordering::SeqCst);
    let (覆盖长, 原字节, 跳板, 中继) = unsafe { 装钩(目标, 回调, &跳板_发包)? };
    发包入口址.store(目标, Ordering::SeqCst);
    登记(已装记录 { 目标, 覆盖长, 原字节, 跳板, 中继 });
    Ok(())
}

pub fn 装收包钩(目标: u64, 处理: 处理入口, 回调: u64) -> Result<(), HookError> {
    处理_收包.store(处理 as usize as u64, Ordering::SeqCst);
    let (覆盖长, 原字节, 跳板, 中继) = unsafe { 装钩(目标, 回调, &跳板_收包)? };
    登记(已装记录 { 目标, 覆盖长, 原字节, 跳板, 中继 });
    Ok(())
}

pub fn 装推送钩(目标: u64, 处理: 处理入口, 回调: u64) -> Result<(), HookError> {
    处理_推送.store(处理 as usize as u64, Ordering::SeqCst);
    let (覆盖长, 原字节, 跳板, 中继) = unsafe { 装钩(目标, 回调, &跳板_推送)? };
    登记(已装记录 { 目标, 覆盖长, 原字节, 跳板, 中继 });
    Ok(())
}

/// 卸掉全部钩子（恢复原字节 + 释放跳板/中继页）
pub fn 全局卸() -> Result<(), HookError> {
    let mut 表 = 已装表.lock().map_err(|_| HookError("已装表锁中毒".into()))?;
    if 表.is_empty() {
        return Err(HookError("没有已装钩子".into()));
    }
    for 记 in 表.drain(..).rev() {
        unsafe {
            let mut 旧 = 0u32;
            if VirtualProtect(记.目标 as *mut _, 记.覆盖长, PAGE_EXECUTE_READWRITE, &mut 旧) != 0 {
                std::ptr::copy_nonoverlapping(记.原字节.as_ptr(), 记.目标 as *mut u8, 记.覆盖长);
                let mut 临时 = 0u32;
                VirtualProtect(记.目标 as *mut _, 记.覆盖长, 旧, &mut 临时);
                FlushInstructionCache(GetCurrentProcess(), 记.目标 as *const _, 记.覆盖长);
            }
            let _ = VirtualFree(记.跳板 as *mut _, 0, MEM_RELEASE);
            if 记.中继 != 0 {
                let _ = VirtualFree(记.中继 as *mut _, 0, MEM_RELEASE);
            }
        }
    }
    跳板_发包.store(0, Ordering::SeqCst);
    跳板_收包.store(0, Ordering::SeqCst);
    跳板_推送.store(0, Ordering::SeqCst);
    发包入口址.store(0, Ordering::SeqCst);
    Ok(())
}

// ============ 真发包（Windows 5 参 ABI） ============
//
// MSFService::SendMsfRequest(rcx=service, rdx=cmd*(libc++ string), r8=body_span*,
//                           r9=trace*, [rsp+0x28]=completion*)
// completion（32 字节）：+0x00..0x0f 数据区（零）、+0x10 manager、+0x18 invoker。

unsafe extern "system" fn 空管理回调(
    dst: *mut u64,
    op: u64,
    _src: *mut u8,
    _size: u64,
    out: *mut u64,
    _out_size: u64,
) {
    if op < 2 {
        if !dst.is_null() {
            *dst = 空管理回调 as usize as u64;
            *dst.add(1) = 空调度回调 as usize as u64;
        }
        if op == 0 && !out.is_null() {
            *out = 0;
            *out.add(1) = 0;
        }
    } else if op >= 4 {
        if !out.is_null() {
            *out = 1;
        }
    }
}

unsafe extern "system" fn 空调度回调(_a: u64, _b: u64, _c: u64, _d: u64) {}

/// 构造 cmd libc++ string（24 字节）：SSO ≤22 内联；长串 [0..8]=cap|1、+8=len、+16=ptr
fn 写cmd串(storage: &mut [u8; 24], backing: &mut [u8; 256], text: &str) {
    let bytes = text.as_bytes();
    if bytes.len() <= 22 {
        storage[0] = (bytes.len() as u8) << 1;
        storage[1..1 + bytes.len()].copy_from_slice(bytes);
    } else {
        let length = bytes.len().min(255);
        backing[..length].copy_from_slice(&bytes[..length]);
        backing[length] = 0;
        let capacity = (length + 16) & !15;
        storage[0..8].copy_from_slice(&((capacity as u64) | 1).to_le_bytes());
        storage[8..16].copy_from_slice(&(length as u64).to_le_bytes());
        storage[16..24].copy_from_slice(&(backing.as_ptr() as u64).to_le_bytes());
    }
}

/// 真发包（主动发包：协议端 op=2 → 转发到 QQ）。
/// 调 发包入口址（钩子目标），走完整钩子链：stub → 截获 → 跳板原逻辑 → ret。
pub unsafe fn 真发包(service: u64, cmd: &str, body: &[u8]) -> bool {
    let 址 = 发包入口址.load(Ordering::SeqCst);
    if 址 == 0 {
        return false;
    }
    let svc = if service > 0x10000 {
        service
    } else {
        发包服务址.load(Ordering::SeqCst)
    };
    if svc < 0x10000 {
        return false;
    }
    let send: unsafe extern "system" fn(u64, u64, u64, u64, u64) = core::mem::transmute(址);
    let mut text = [0u8; 24];
    let mut backing = [0u8; 256];
    写cmd串(&mut text, &mut backing, cmd);
    let 起 = body.as_ptr() as u64;
    let 止 = 起 + body.len() as u64;
    // libc++ vector 视图 {begin, end, cap}
    let span = [起, 止, 止];
    let trace = [0u64; 2]; // {ptr=0, ctrl=0}：全 0 跳过所有 trace 分支
    let mut completion = [0u64; 4]; // 32 字节
    completion[2] = 空管理回调 as usize as u64;
    completion[3] = 空调度回调 as usize as u64;
    send(
        svc,
        text.as_ptr() as u64,
        span.as_ptr() as u64,
        trace.as_ptr() as u64,
        completion.as_mut_ptr() as u64,
    );
    true
}
