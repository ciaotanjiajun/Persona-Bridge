//! 钩子定位 - 自研 Rust 载荷（替代 锚探针/嗅探.c 的 qh_discover/scan_xrefs）
//!
//! 有头协议：载荷挂进实体 QQ 进程（LD_PRELOAD），要找 QQ 自己的 SSO 发包/收包入口
//! 才能挂钩。QQ 版本不写死地址，靠**镜像里现找**：
//!   · 把进程内 wrapper.node 按 ELF 布局读成整份镜像（`读模块镜像`）
//!   · 锚点串**全部**出现位置 → 全部 RIP 相对 lea 引用 → .eh_frame_hdr 归并成候选函数
//!   · 按**锚点串优先级**逐串裁决（`msf.SendMsfRequest` / `MSF recv seq:` 最可信），
//!     代码特征（版本无关字节指纹）只在全部锚点串落空时兜底
//!   · 取不到就**报错**，绝不静默回退硬编码偏移（2026-12-18 3.2.36 事故根因）
//!
//! 同一套纯函数逻辑给离线工具用：`src/bin/离线定位.rs`（QQ 升级后先离线跑一遍新版 node）。

use crate::locate::{self, 候选};
use crate::memory::{MemoryOps, 内存段};
use thiserror::Error;

/// 发包函数的**代码特征**（版本无关的字节指纹）
///
/// 2026-12-18 双版本实证（3.2.35-54395 / 3.2.36-55173 的 wrapper.node 各唯一命中一处）：
///   3.2.35 @ RVA 0x359be00（正是真机长期在用的发包入口）
///   3.2.36 @ RVA 0x360cc90（升级后函数整体搬家约 +0x70e90）
/// ⚠️ 真机实测（2026-12-18，3.2.36）：这个位置**不在 QQ 发包路径上**，装钩子后
/// 一次都触发不了。仅作锚点串全部落空时的最后兜底，不可作为首选裁决。
pub const 发包特征: &str = "89d74889ce4c89ca4889c15de97ff5ffff";

/// 收包函数的**代码特征**（两版各唯一命中一处）
///
/// 2026-12-18 实证：
///   3.2.35 @ RVA 0x672a0d0（真机旧收包钩子 0x672ae30 就落在这个函数里）
///   3.2.36 @ RVA 0x67f7130（同形搬迁，函数大小都是 0x12b0）
/// 就是 OnMSFResponse 那个大分发函数：`sub rsp,0x1d8; mov r13,rsi; mov [rsp+0x10],rdi;
/// mov edi,0xf8; call ...`（旧的那条 `4c89f7e8..31ed488d35` 命中在**另一个** 0x460 小函数里，
/// 收包钩到那里一个应答都截不到 —— 2026-12-18 真机实测：get_group_info 发包后等不到应答）。
/// ⚠️ 同上：仅兜底，首选 `MSF recv seq:` 锚点串定位。
pub const 收包特征: &str = "554157415641554154534881ecd80100004989f548897c2410bff8000000e8";

#[derive(Debug, Error)]
pub enum 定位错误 {
    #[error("找不到模块: {0}")]
    找不到模块(String),
    #[error("找不到锚点: {0}")]
    找不到锚点(String),
    #[error("读失败: {0}")]
    读失败(String),
}

/// 钩子目标（找到的 QQ 函数地址）
#[derive(Debug, Clone, Copy)]
pub struct 钩子目标 {
    pub 发包入口: u64,
    pub 收包入口: u64,
}

/// SSO 发包入口的锚点串（镜像里出现的符号名/日志串，照源码地图）
pub const 发包锚点: &[&str] = &[
    "MSFSDK_sendPacket",
    "SendSSORequestInternal",
    "SendSSORequestWithECDH",
    "MSFSendRequest",
    "msf.SendMsfRequest",
    "SendMsfReq",
];

/// SSO 收包入口的锚点串
pub const 收包锚点: &[&str] = &[
    "MSFRecvDispatch",
    "OnMSFResponse",
    "MSF recv seq:",
    "registerMSFPushCmd",
];

/// 镜像扫描器
pub struct 定位器 {
    模块片段: String,
    pid: String,
}

impl 定位器 {
    /// 默认扫自己进程（载荷真跑时 self = QQ）
    pub fn new(模块片段: &str) -> Self {
        Self { 模块片段: 模块片段.to_string(), pid: "self".to_string() }
    }

    /// 扫指定进程（离线测试读 QQ 进程用）
    pub fn 指定进程(模块片段: &str, pid: i32) -> Self {
        Self { 模块片段: 模块片段.to_string(), pid: pid.to_string() }
    }

    /// 取模块的可执行段（.text）
    pub fn 代码段(&self) -> Result<内存段, 定位错误> {
        MemoryOps::模块代码段进程(&self.pid, &self.模块片段).map_err(|_| 定位错误::找不到模块(self.模块片段.clone()))
    }

    /// 在模块所有段里找某个锚点串（返回字符串所在地址）
    /// 离线可测：直接在给定字节里找
    pub fn 找串(数据: &[u8], 串: &str) -> Option<usize> {
        let 模式 = 串.as_bytes();
        if 模式.is_empty() || 数据.len() < 模式.len() {
            return None;
        }
        数据.windows(模式.len()).position(|w| w == 模式)
    }

    /// 在模块所有段里找锚点串（逐段 + 大段分块，容错）
    pub fn 找锚点(&self, 锚: &[&str]) -> Result<u64, 定位错误> {
        let 段们 = MemoryOps::读进程内存表(&self.pid).map_err(|e| 定位错误::读失败(e.to_string()))?;
        for 段 in 段们.iter().filter(|s| s.路径.contains(&self.模块片段)) {
            if 段.止 <= 段.起 {
                continue;
            }
            if let Some(址) = self.扫段(段, 锚) {
                return Ok(址);
            }
        }
        Err(定位错误::找不到锚点(锚.first().unwrap_or(&"").to_string()))
    }

    /// 扫一个段（分块，避免一次读几十 MB；跨块留 64 字节尾巴）
    fn 扫段(&self, 段: &内存段, 锚: &[&str]) -> Option<u64> {
        let 块: u64 = 1024 * 1024;
        let mut pos = 段.起;
        while pos < 段.止 {
            let 这次 = (段.止 - pos).min(块) as usize;
            let 数据 = MemoryOps::安全读进程(&self.pid, pos, 这次).ok()?;
            for 串 in 锚 {
                if let Some(偏) = Self::找串(&数据, 串) {
                    return Some(pos + 偏 as u64);
                }
            }
            pos += (这次 as u64).saturating_sub(64);
        }
        None
    }


    /// 找 SSO 发包/收包入口（版本自适应：代码特征裁决 → 锚点串交叉引用兜底）。
    ///
    /// 历史教训（都写在这里，免得又被人「简化」回去）：
    ///   · 2026-12-11 之前硬编码「档0 文件偏移」，换版本就装到错地方；
    ///   · 之后改成「扫到第一个锚点串 + 第一个 LEA 就返回」，3.2.36 里同一字面量被别的
    ///     函数引用，钩子装上了但一个包都发不出去；
    ///   · 现在**取不到就报错**，宁可让控制台看到「注入失败」，也不静默装到错地址。
    pub fn 找钩子目标(&self) -> Result<钩子目标, 定位错误> {
        // 2026-12-18 重写：旧实现「取第一个锚点串 + 第一个 LEA 就返回」在 QQ 3.2.36 上
        // 直接把发包钩子挂到一个日志/wrapper 函数上（钩子装得上、一个包都发不出去）。
        // 现在把镜像一次性读进内存，走**候选枚举 + 归并 + 校验 + 特征裁决**
        // （与离线定位 离线定位() 同一套逻辑，保证「离线验什么、线上跑什么」）。
        let 基址 = MemoryOps::模块基址(&self.模块片段)
            .map_err(|_| 定位错误::找不到模块(self.模块片段.clone()))?;
        let 字节 = self.读模块镜像()?;
        let 结果 = 定位镜像(&字节)?;
        let 目标 = 结果.加基址(基址);
        // 诊断
        {
            let 目 = "/tmp/imgcap";
            let _ = std::fs::create_dir_all(目);
            let _ = std::fs::write(format!("{}/hook-locate.txt", 目), format!(
                "基址=0x{:x}\n发包 RVA=0x{:x} → 0x{:x}\n收包 RVA=0x{:x} → 0x{:x}\n（版本自适应：特征候选 → 锚点候选）\n",
                基址, 结果.发包, 目标.发包入口, 结果.收包, 目标.收包入口
            ));
        }
        Ok(目标)
    }

    /// 把整个模块镜像按 ELF 文件布局读进内存（各 PT_LOAD 段按 p_offset 落位）。
    ///
    /// 为什么要整份读：候选枚举/引用扫描/特征搜索都是「全镜像」语义，
    /// 分块读进程内存会有跨块漏扫（旧实现每块只留 16~64 字节尾巴，且一命中就 break）。
    fn 读模块镜像(&self) -> Result<Vec<u8>, 定位错误> {
        let 基址 = MemoryOps::模块基址(&self.模块片段)
            .map_err(|_| 定位错误::找不到模块(self.模块片段.clone()))?;
        let 头 = MemoryOps::安全读进程(&self.pid, 基址, 0x1000)
            .map_err(|e| 定位错误::读失败(e.to_string()))?;
        if 头.len() < 0x40 || &头[0..4] != b"\x7fELF" || 头[4] != 2 {
            return Err(定位错误::找不到模块(format!("{} 不是 ELF64", self.模块片段)));
        }
        let e_phoff = u64::from_le_bytes(头[0x20..0x28].try_into().unwrap_or([0; 8]));
        let e_phentsize = u16::from_le_bytes(头[0x36..0x38].try_into().unwrap_or([0; 2])) as usize;
        let e_phnum = u16::from_le_bytes(头[0x38..0x3a].try_into().unwrap_or([0; 2])) as usize;
        if e_phentsize < 0x38 || e_phnum == 0 || e_phnum > 0x100 {
            return Err(定位错误::读失败("程序头异常".to_string()));
        }
        let 表 = MemoryOps::安全读进程(&self.pid, 基址.wrapping_add(e_phoff), e_phentsize * e_phnum)
            .map_err(|e| 定位错误::读失败(e.to_string()))?;
        // 先算出镜像总长
        let mut 总长 = 0u64;
        for i in 0..e_phnum {
            let 偏 = i * e_phentsize;
            let p_type = u32::from_le_bytes(表[偏..偏 + 4].try_into().unwrap_or([0; 4]));
            if p_type != 1 {
                continue; // 只要 PT_LOAD
            }
            let p_offset = u64::from_le_bytes(表[偏 + 0x08..偏 + 0x10].try_into().unwrap_or([0; 8]));
            let p_filesz = u64::from_le_bytes(表[偏 + 0x20..偏 + 0x28].try_into().unwrap_or([0; 8]));
            总长 = 总长.max(p_offset + p_filesz);
        }
        if 总长 == 0 || 总长 > 2 * 1024 * 1024 * 1024 {
            return Err(定位错误::读失败(format!("镜像长度异常 {}", 总长)));
        }
        let mut 镜像 = vec![0u8; 总长 as usize];
        for i in 0..e_phnum {
            let 偏 = i * e_phentsize;
            let p_type = u32::from_le_bytes(表[偏..偏 + 4].try_into().unwrap_or([0; 4]));
            if p_type != 1 {
                continue;
            }
            let p_offset = u64::from_le_bytes(表[偏 + 0x08..偏 + 0x10].try_into().unwrap_or([0; 8]))
                as usize;
            let p_vaddr = u64::from_le_bytes(表[偏 + 0x10..偏 + 0x18].try_into().unwrap_or([0; 8]));
            let p_filesz = u64::from_le_bytes(表[偏 + 0x20..偏 + 0x28].try_into().unwrap_or([0; 8]))
                as usize;
            if p_filesz == 0 {
                continue;
            }
            let 数据 = MemoryOps::安全读进程(&self.pid, 基址.wrapping_add(p_vaddr), p_filesz)
                .map_err(|e| 定位错误::读失败(format!("段 @0x{:x}: {}", p_vaddr, e)))?;
            let 止 = (p_offset + 数据.len()).min(镜像.len());
            镜像[p_offset..止].copy_from_slice(&数据[..止 - p_offset]);
        }
        Ok(镜像)
    }


    /// .eh_frame_hdr 解析：函数起始地址表（照 SnowNative elf.rs eh_frame_starts）。
    /// .eh_frame_hdr 是 DWARF 二分查找表（version=1, 3 指针编码 + 3 指针 + FDE 表）。
    fn eh_frame_starts(&self, 数据: &[u8], 头址: u64) -> Vec<u64> {
        if 数据.len() < 12 || 数据[0] != 1 { return Vec::new(); } // version=1
        // 头 4 字节 + eh_ptr(4) + fde_count(4) = 12 字节
        let fde_count = u32::from_le_bytes(数据[8..12].try_into().unwrap_or([0;4])) as usize;
        if fde_count == 0 || fde_count > 4_000_000 { return Vec::new(); }
        // FDE 表 @ offset 12，每条目 8 字节（start_v i32, fde_v i32），datarel(基址=头址)
        let mut starts = Vec::with_capacity(fde_count);
        for k in 0..fde_count {
            let off = 12 + k * 8;
            if off + 4 > 数据.len() { break; }
            let start_v = i32::from_le_bytes(数据[off..off+4].try_into().unwrap_or([0;4]));
            starts.push(头址.wrapping_add(start_v as u64));
        }
        starts
    }

    /// DWARF 指针解码（照 SnowNative decode_pointer，GCC/Clang 编码）。
    /// format = 低4位，application = bits4..6。照 SnowNative：0x03=u32 0x0b=i32 0x04=u64 0x0c=i64。
    fn decode_pointer(&self, 数据: &[u8], at: usize, enc: u8, 头址: u64) -> Option<(u64, usize)> {
        if enc == 0xFF { return Some((0, 0)); }
        let format = enc & 0x0f;
        let application = enc & 0x70;
        let (v, used) = match format {
            0x03 => { let r = 数据.get(at..at+4)?; (u32::from_le_bytes(r.try_into().ok()?) as i64, 4) }
            0x0b => { let r = 数据.get(at..at+4)?; (i32::from_le_bytes(r.try_into().ok()?) as i64, 4) }
            0x04 => { let r = 数据.get(at..at+8)?; (u64::from_le_bytes(r.try_into().ok()?) as i64, 8) }
            0x0c => { let r = 数据.get(at..at+8)?; (i64::from_le_bytes(r.try_into().ok()?), 8) }
            0x00 => { let r = 数据.get(at..at+8)?; (u64::from_le_bytes(r.try_into().ok()?) as i64, 8) }
            0x01 => { let r = 数据.get(at..at+4)?; (u32::from_le_bytes(r.try_into().ok()?) as i64, 4) }
            0x02 => { let r = 数据.get(at..at+8)?; (u64::from_le_bytes(r.try_into().ok()?) as i64, 8) }
            0x05|0x07 => { let (v,u) = sleb128(数据,at)?; (v, u) }
            0x06|0x08 => { let (v,u) = uleb128(数据,at)?; (v as i64, u) }
            0x09 => { let r = 数据.get(at)?; (*r as i64, 1) }
            _ => return None,
        };
        let base: i64 = match application {
            0x00 => 0,
            0x10 => 头址 as i64 + at as i64,
            0x30 => 头址 as i64,
            _ => return None,
        };
        Some(((v + base) as u64, used))
    }

    /// 从 wrapper.node 的 ELF 程序头里找 PT_GNU_EH_FRAME 的运行时地址与长度。
    ///
    /// 不再写死版本偏移：3.2.36-55173 的 .eh_frame_hdr 在 0x17e20bc，
    /// 3.2.35-54395 是 0x17bb2b4（readelf 实证）—— 写死哪个都会在换版本时定位到错表、
    /// FDE 表读空，回退硬编码 RVA 又打不中（2026-12-17 真机日志实锤）。
    /// PT_GNU_EH_FRAME = 0x6474e550，ELF64 程序头里 p_vaddr 在 +0x10、p_memsz 在 +0x28。
    fn eh_frame_hdr(&self, 基址: u64) -> Option<(u64, u64)> {
        const PT_GNU_EH_FRAME: u32 = 0x6474_e550;
        let 头 = MemoryOps::安全读进程(&self.pid, 基址, 0x1000).ok()?;
        if 头.len() < 0x40 || &头[0..4] != b"\x7fELF" || 头[4] != 2 {
            return None; // 只要 ELF64（wrapper.node 没有 32 位）
        }
        let e_phoff = u64::from_le_bytes(头.get(0x20..0x28)?.try_into().ok()?);
        let e_phentsize = u16::from_le_bytes(头.get(0x36..0x38)?.try_into().ok()?) as usize;
        let e_phnum = u16::from_le_bytes(头.get(0x38..0x3a)?.try_into().ok()?) as usize;
        if e_phentsize < 0x38 || e_phnum == 0 || e_phnum > 0x100 {
            return None;
        }
        let 表 = MemoryOps::安全读进程(&self.pid, 基址.wrapping_add(e_phoff),
                                        e_phentsize * e_phnum).ok()?;
        for i in 0..e_phnum {
            let 偏 = i * e_phentsize;
            let p_type = u32::from_le_bytes(表.get(偏..偏 + 4)?.try_into().ok()?);
            if p_type == PT_GNU_EH_FRAME {
                let p_vaddr = u64::from_le_bytes(表.get(偏 + 0x10..偏 + 0x18)?.try_into().ok()?);
                let p_memsz = u64::from_le_bytes(表.get(偏 + 0x28..偏 + 0x30)?.try_into().ok()?);
                if p_memsz == 0 {
                    return None;
                }
                return Some((基址.wrapping_add(p_vaddr), p_memsz));
            }
        }
        None
    }

}

// ======================= 纯函数定位内核（离线/线上共用） =======================
//
// 入参是**整份 wrapper.node 文件字节**，所有计算都在文件偏移（= RVA，wrapper.node 的
// PT_LOAD p_offset 与 p_vaddr 恒等，两版实证一致）。线上跑时把进程镜像按 ELF 布局
// 读成同样一份字节（`读模块镜像`），于是「离线验什么、线上跑什么」。

/// 定位结果（RVA，相对 wrapper.node 基址）
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct 定位结果 {
    pub 发包: u64,
    pub 收包: u64,
}

impl 定位结果 {
    /// 加到进程内模块基址上就是绝对地址
    pub fn 加基址(&self, 基址: u64) -> 钩子目标 {
        钩子目标 {
            发包入口: 基址.wrapping_add(self.发包),
            收包入口: 基址.wrapping_add(self.收包),
        }
    }
}

/// 从 ELF 文件字节里取 PT_LOAD 段：返回 (文件偏移, 虚拟地址, 文件长度, 是否可执行)
fn 可加载段(镜像: &[u8]) -> Option<Vec<(u64, u64, u64, bool)>> {
    if 镜像.len() < 0x40 || &镜像[0..4] != b"\x7fELF" || 镜像[4] != 2 {
        return None;
    }
    let e_phoff = u64::from_le_bytes(镜像.get(0x20..0x28)?.try_into().ok()?) as usize;
    let e_phentsize = u16::from_le_bytes(镜像.get(0x36..0x38)?.try_into().ok()?) as usize;
    let e_phnum = u16::from_le_bytes(镜像.get(0x38..0x3a)?.try_into().ok()?) as usize;
    if e_phentsize < 0x38 || e_phnum == 0 {
        return None;
    }
    let mut 出 = Vec::new();
    for i in 0..e_phnum {
        let 偏 = e_phoff + i * e_phentsize;
        let 头 = 镜像.get(偏..偏 + 0x38)?;
        let p_type = u32::from_le_bytes(头[0..4].try_into().ok()?);
        if p_type != 1 {
            continue; // PT_LOAD
        }
        let p_flags = u32::from_le_bytes(头[4..8].try_into().ok()?);
        let p_offset = u64::from_le_bytes(头[0x08..0x10].try_into().ok()?);
        let p_vaddr = u64::from_le_bytes(头[0x10..0x18].try_into().ok()?);
        let p_filesz = u64::from_le_bytes(头[0x20..0x28].try_into().ok()?);
        出.push((p_offset, p_vaddr, p_filesz, p_flags & 1 != 0));
    }
    Some(出)
}

/// 一个 PT_LOAD 里的可执行正文区间（文件偏移区间）
///
/// PT_LOAD 常常把 `r--` 的头部/rodata 和 `r-x` 的正文塞进同一条段（两版 wrapper.node 都这样），
/// 直接整段扫会搜到头部数据里的同形假命中（3.2.35 实证：发包特征多出 0x359ce00）。
/// 段表里 .text 的 sh_flags 才带 SHF_EXECINSTR，这里按段表取真边界，取不到再退回整段。
fn 执行区间(镜像: &[u8], p_offset: u64, p_vaddr: u64, p_filesz: u64) -> Vec<(usize, usize)> {
    // 1. 段表优先
    if let Some(区) = 段表执行区间(镜像) {
        let 出: Vec<(usize, usize)> = 区.into_iter()
            .filter(|(vaddr, _)| *vaddr >= p_vaddr && *vaddr < p_vaddr + p_filesz)
            .filter_map(|(vaddr, size)| {
                let 文件起 = p_offset + (vaddr - p_vaddr);
                let 起 = 文件起.min(镜像.len() as u64) as usize;
                let 止 = (文件起 + size).min(镜像.len() as u64) as usize;
                if 起 < 止 { Some((起, 止)) } else { None }
            })
            .collect();
        if !出.is_empty() {
            return 出;
        }
    }
    // 2. 段表缺失：整段当可执行
    let 起 = p_offset as usize;
    let 止 = (p_offset + p_filesz).min(镜像.len() as u64) as usize;
    if 起 < 止 { vec![(起, 止)] } else { Vec::new() }
}

/// 段表里所有 SHF_EXECINSTR 段的 (sh_addr, sh_size)
fn 段表执行区间(镜像: &[u8]) -> Option<Vec<(u64, u64)>> {
    if 镜像.len() < 0x40 || &镜像[0..4] != b"\x7fELF" || 镜像[4] != 2 {
        return None;
    }
    let e_shoff = u64::from_le_bytes(镜像.get(0x28..0x30)?.try_into().ok()?) as usize;
    let e_shentsize = u16::from_le_bytes(镜像.get(0x3a..0x3c)?.try_into().ok()?) as usize;
    let e_shnum = u16::from_le_bytes(镜像.get(0x3c..0x3e)?.try_into().ok()?) as usize;
    if e_shoff == 0 || e_shentsize < 0x40 || e_shnum == 0 {
        return None;
    }
    let mut 出 = Vec::new();
    for i in 0..e_shnum {
        let 偏 = e_shoff + i * e_shentsize;
        let 段 = 镜像.get(偏..偏 + 0x40)?;
        let sh_flags = u64::from_le_bytes(段[0x08..0x10].try_into().ok()?);
        if sh_flags & 0x4 == 0 {
            continue; // 不是 SHF_EXECINSTR
        }
        let sh_addr = u64::from_le_bytes(段[0x10..0x18].try_into().ok()?);
        let sh_size = u64::from_le_bytes(段[0x20..0x28].try_into().ok()?);
        if sh_size > 0 {
            出.push((sh_addr, sh_size));
        }
    }
    Some(出)
}

/// 文件偏移 → RVA（`rva转偏` 的反向；wrapper.node 第一段 p_vaddr==p_offset，
/// .text 段 p_vaddr 比 p_offset 大 0x1000，所以两边都要按段表换算）
pub fn 偏转rva(镜像: &[u8], 偏: u64) -> Option<u64> {
    let 段们 = 可加载段(镜像)?;
    for (p_offset, p_vaddr, p_filesz, _) in 段们 {
        if 偏 >= p_offset && 偏 < p_offset + p_filesz {
            return Some(p_vaddr + (偏 - p_offset));
        }
    }
    None
}

/// RVA → 文件偏移（按 PT_LOAD 段换算；wrapper.node 的 .text p_vaddr 比 p_offset 大 0x1000）
pub fn rva转偏(镜像: &[u8], rva: u64) -> Option<usize> {
    let 段们 = 可加载段(镜像)?;
    for (p_offset, p_vaddr, p_filesz, _) in 段们 {
        if rva >= p_vaddr && rva < p_vaddr + p_filesz {
            let 偏 = p_offset + (rva - p_vaddr);
            if (偏 as usize) < 镜像.len() {
                return Some(偏 as usize);
            }
        }
    }
    None
}

/// 从 ELF 文件字节里取 .eh_frame_hdr 的 (文件偏移, 长度)
fn 取eh_frame_hdr(镜像: &[u8]) -> Option<(u64, u64)> {
    const PT_GNU_EH_FRAME: u32 = 0x6474_e550;
    if 镜像.len() < 0x40 || &镜像[0..4] != b"\x7fELF" || 镜像[4] != 2 {
        return None;
    }
    let e_phoff = u64::from_le_bytes(镜像.get(0x20..0x28)?.try_into().ok()?) as usize;
    let e_phentsize = u16::from_le_bytes(镜像.get(0x36..0x38)?.try_into().ok()?) as usize;
    let e_phnum = u16::from_le_bytes(镜像.get(0x38..0x3a)?.try_into().ok()?) as usize;
    if e_phentsize < 0x38 || e_phnum == 0 {
        return None;
    }
    for i in 0..e_phnum {
        let 偏 = e_phoff + i * e_phentsize;
        let 头 = 镜像.get(偏..偏 + 0x38)?;
        let p_type = u32::from_le_bytes(头[0..4].try_into().ok()?);
        if p_type != PT_GNU_EH_FRAME {
            continue;
        }
        let p_offset = u64::from_le_bytes(头[0x08..0x10].try_into().ok()?);
        let p_vaddr = u64::from_le_bytes(头[0x10..0x18].try_into().ok()?);
        let p_filesz = u64::from_le_bytes(头[0x20..0x28].try_into().ok()?);
        let _ = p_vaddr; // FDE 表首项在 vaddr 空间，不高位时与 offset 一致
        if p_filesz == 0 {
            return None;
        }
        return Some((p_offset, p_filesz));
    }
    None
}

/// 解析 .eh_frame_hdr 得到排好序的函数起始 RVA 表
pub fn 函数表(镜像: &[u8]) -> Vec<u64> {
    let Some((偏, 长)) = 取eh_frame_hdr(镜像) else { return Vec::new() };
    let 起 = 偏 as usize;
    let 止 = (起 + 长 as usize).min(镜像.len());
    if 起 + 12 > 止 {
        return Vec::new();
    }
    let 数据 = &镜像[起..止];
    if 数据[0] != 1 {
        return Vec::new(); // version=1
    }
    let fde_count = u32::from_le_bytes(数据[8..12].try_into().unwrap_or([0; 4])) as usize;
    if fde_count == 0 || fde_count > 4_000_000 {
        return Vec::new();
    }
    // 表项里存的是**虚拟地址**相对（datarel 到 eh_frame_hdr 自身 vaddr）。
    // wrapper.node 的 p_offset == p_vaddr，所以直接用文件偏移当基准也成立。
    let 头址 = 起 as u64;
    let mut 出 = Vec::with_capacity(fde_count);
    for k in 0..fde_count {
        let 项 = 12 + k * 8;
        if 项 + 4 > 数据.len() {
            break;
        }
        let v = i32::from_le_bytes(数据[项..项 + 4].try_into().unwrap_or([0; 4]));
        出.push(头址.wrapping_add(v as u64));
    }
    出.sort_unstable();
    出.dedup();
    出
}

/// 用锚点变体枚举候选函数：全部串出现 → 全部 lea 引用 → eh_frame 归并 → 序言校验
pub fn 锚点候选(镜像: &[u8], 表: &[u64], 变体: &[&str]) -> Vec<候选> {
    let 段们 = match 可加载段(镜像) {
        Some(s) => s,
        None => return Vec::new(),
    };
    // 1. 全部锚点串出现位置（去重）——统一换成 **RVA/vaddr** 空间
    //    （lea 的 disp 是相对指令的 vaddr 算的，混用文件偏移会全差 0x1000，2026-12-18 踩过）
    let mut 串址: Vec<u64> = Vec::new();
    for 串 in 变体 {
        for 偏 in locate::所有串地址(镜像, 串) {
            if let Some(址) = 偏转rva(镜像, 偏 as u64) {
                if !串址.contains(&址) {
                    串址.push(址);
                }
            }
        }
    }
    if 串址.is_empty() {
        return Vec::new();
    }
    // 2. 扫可执行段里全部 RIP 相对 lea，命中串址的指令（结果直接就是 RVA）
    let mut 引用们: Vec<(u64, String)> = Vec::new();
    for (p_offset, p_vaddr, p_filesz, 可执行) in 段们 {
        if !可执行 || p_filesz == 0 {
            continue;
        }
        for (区起, 区止) in 执行区间(镜像, p_offset, p_vaddr, p_filesz) {
            let Some(区rva) = 偏转rva(镜像, 区起 as u64) else { continue };
            for 指令 in locate::所有引用(区rva, &镜像[区起..区止], &串址) {
                引用们.push((指令, format!("lea@0x{:x}", 指令)));
            }
        }
    }
    // 3. 归并 + 校验
    locate::归并候选(镜像, 表, &引用们, &|rva| rva转偏(镜像, rva))
}

/// 特征裁决：按特征在镜像里的全部命中，归并成候选函数，取「函数内命中数最多」的
///
/// 并列时取地址最小的（两版实证：真函数都是该特征唯一/最集中的归属）。
pub fn 特征候选(镜像: &[u8], 表: &[u64], 特征: &str) -> Vec<(u64, usize)> {
    let 模式 = locate::解析特征(特征);
    if 模式.is_empty() {
        return Vec::new();
    }
    // 只在可执行段里搜（避免命中 rodata 里同形的调试/表数据）
    let 段们 = match 可加载段(镜像) {
        Some(s) => s,
        None => return Vec::new(),
    };
    let mut 计数: Vec<(u64, usize)> = Vec::new();
    for (p_offset, p_vaddr, p_filesz, 可执行) in 段们 {
        if !可执行 || p_filesz == 0 {
            continue;
        }
        let 起 = p_offset as usize;
        let 止 = (p_offset + p_filesz).min(镜像.len() as u64) as usize;
        if 起 >= 止 {
            continue;
        }
        // 只在**可执行子区间**里搜：PT_LOAD 常把 r-- 头 + r-x 正文塞进同一段，
        // 整段扫会把头部/rodata 里同形的数据也算进计数（3.2.35 实证：
        // 发包特征多出一处 0x359ce00 的假命中，真入口反被判成「填充区」）。
        for (区起, 区止) in 执行区间(镜像, p_offset, p_vaddr, p_filesz) {
            for 命中 in locate::找特征(&镜像[区起..区止], &模式) {
                let 文件址 = (区起 + 命中) as u64;
                let rva = 文件址 - p_offset + p_vaddr;
                let Some((函数起, _)) = locate::所属函数(表, rva) else { continue };
                let Some(偏) = rva转偏(镜像, 函数起) else { continue };
                if !locate::校验入口(镜像, 偏) {
                    continue;
                }
                match 计数.iter_mut().find(|(a, _)| *a == 函数起) {
                    Some(e) => e.1 += 1,
                    None => 计数.push((函数起, 1)),
                }
            }
        }
        let _ = (起, 止);
    }
    计数.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    计数
}

/// 定位内核：返回发包/收包 RVA**取不到就报错，绝不静默回退硬编码**。
///
/// 裁决顺序（2026-12-18 真机纠正，发包/收包相同）：
///   1. **锚点串**按优先级逐串解析（`单串候选`）：`msf.SendMsfRequest` 是第一优先级；
///      取第一个「有候选」的串，多候选取地址最小（真入口都是该串唯一引用）。
///   2. 全部锚点串都没候选时，才用**代码特征**兜底。
///
/// 为什么不能特征优先：特征（`发包特征` / `收包特征`）虽然两版各唯一命中，但命中的是
/// 「共享尾块」/「分发函数里的同形片段」，真机实测钩子装上后 `截获发包` 一次都没触发、
/// 收包一个应答都截不到（2026-12-18，3.2.36）。锚点串定位出来的地址才被真机实证过：
///   发包 `msf.SendMsfRequest`：3.2.35 = 0x352c5f0（与 SnowNative DEFAULT_SENDER_RVA 一致）/ 3.2.36 = 0x359be00
///   收包 `MSF recv seq:`      ：3.2.35 = 0x665ea20 / 3.2.36 = 0x672ae30
pub fn 定位镜像(镜像: &[u8]) -> Result<定位结果, 定位错误> {
    let 表 = 函数表(镜像);
    if 表.is_empty() {
        return Err(定位错误::读失败(".eh_frame_hdr 函数表为空（镜像截断？）".to_string()));
    }
    let 发包 = 按优先级定位(镜像, &表, 发包优先级, 发包特征, "发包入口")?;
    let 收包 = 按优先级定位(镜像, &表, 收包优先级, 收包特征, "收包入口")?;
    Ok(定位结果 { 发包, 收包 })
}

/// 发包定位优先级：**字符串本身就是证据级别**，越靠前越可信
const 发包优先级: &[&str] = &[
    "msf.SendMsfRequest",      // 3.2.35/3.2.36 双版本实证可截获（SnowNative 同款）
    "SendSSORequestInternal",
    "SendMsfRequest",
    "MSFSDK_sendPacket",
];

/// 收包定位优先级
const 收包优先级: &[&str] = &[
    "MSF recv seq:",           // 3.2.35/3.2.36 双版本实证收包命中
    "OnMSFResponse",
    "MSFRecvDispatch",
];

/// 按优先级逐串解析：每串单独枚举「全部出现位置 → 全部 lea 引用 → eh_frame 归并 → 校验」，
/// 取第一个有候选的串；全部串落空才退回代码特征。
fn 按优先级定位(
    镜像: &[u8],
    表: &[u64],
    优先级: &[&str],
    特征: &str,
    名: &str,
) -> Result<u64, 定位错误> {
    for 串 in 优先级 {
        let 候 = 锚点候选(镜像, 表, &[串]);
        if let Some(最小) = 候.iter().map(|c| c.rva).min() {
            return Ok(最小);
        }
    }
    if let Some((rva, _)) = 特征候选(镜像, 表, 特征).first() {
        return Ok(*rva);
    }
    Err(定位错误::找不到锚点(format!("{}：锚点串与代码特征都没命中", 名)))
}

/// 离线定位（焊底线工具）：把候选清单和裁决过程全打出来，方便换版本对照
pub fn 离线定位(镜像: &[u8]) -> Result<String, 定位错误> {
    let 表 = 函数表(镜像);
    let mut 文 = String::new();
    文.push_str(&format!("eh_frame 函数数={}\n", 表.len()));
    let 发包变体: &[&str] = &["msf.SendMsfRequest", "SendMsfRequest", "SendMsfReq",
                               "SendSSORequestInternal", "SendSSORequestIntern",
                               "MSFSDK_sendPacket"];
    let 收包变体: &[&str] = &["MSF recv seq:{} cmd:{} data_size:{}, error_code:{}",
                               "MSF recv seq:{} cmd:{}", "MSF recv seq:",
                               "OnMSFResponse", "MSFResponse", "MSFResp"];
    for (名, 变体, 特征) in [("发包", 发包变体, 发包特征), ("收包", 收包变体, 收包特征)] {
        文.push_str(&format!("--- {} ---\n", 名));
        for 串 in 变体 {
            let 址 = locate::所有串地址(镜像, 串);
            if !址.is_empty() {
                文.push_str(&format!("  串 {:?} @ {:?}\n", 串,
                     址.iter().map(|a| format!("0x{:x}", a)).collect::<Vec<_>>()));
            }
        }
        let 锚 = 锚点候选(镜像, &表, 变体);
        文.push_str(&format!("  锚点候选 {} 个: {:?}\n", 锚.len(),
            锚.iter().map(|c| format!("0x{:x}({})", c.rva, c.证据.len())).collect::<Vec<_>>()));
        let 特 = 特征候选(镜像, &表, 特征);
        文.push_str(&format!("  特征候选 {} 个: {:?}\n", 特.len(),
            特.iter().map(|(r, n)| format!("0x{:x}×{}", r, n)).collect::<Vec<_>>()));
    }
    let 果 = 定位镜像(镜像)?;
    文.push_str(&format!("判定: 发包 RVA=0x{:x}  收包 RVA=0x{:x}\n", 果.发包, 果.收包));
    Ok(文)
}

fn sleb128(数据: &[u8], at: usize) -> Option<(i64, usize)> {
    let mut r = 0i64; let mut s = 0; let mut u = 0;
    loop {
        if at + u >= 数据.len() { return None; }
        let b = 数据[at + u];
        r |= ((b & 0x7f) as i64) << s;
        u += 1;
        if b & 0x80 == 0 { break; }
        s += 7;
    }
    if 数据[at + u - 1] & 0x40 != 0 { r |= -1i64 << s; }
    Some((r, u))
}

fn uleb128(数据: &[u8], at: usize) -> Option<(u64, usize)> {
    let mut r = 0u64; let mut s = 0; let mut u = 0;
    loop {
        if at + u >= 数据.len() { return None; }
        let b = 数据[at + u];
        r |= ((b & 0x7f) as u64) << s;
        u += 1;
        if b & 0x80 == 0 { break; }
        s += 7;
    }
    Some((r, u))
}


#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn 测试找串命中() {
        let 数据 = b"xxxx MSFSDK_sendPacket yyyy";
        let pos = 定位器::找串(数据, "MSFSDK_sendPacket").unwrap();
        assert_eq!(pos, 5);
    }

    #[test]
    fn 测试找串未命中() {
        let 数据 = b"nothing here";
        assert!(定位器::找串(数据, "MSFSDK_sendPacket").is_none());
    }

    #[test]
    fn 测试找串空模式() {
        assert!(定位器::找串(b"abc", "").is_none());
    }

    #[test]
    fn 测试锚点表非空() {
        assert!(!发包锚点.is_empty());
        assert!(!收包锚点.is_empty());
        assert!(发包锚点.contains(&"MSFSDK_sendPacket"));
    }

    #[test]
    fn 测试定位器建() {
        let l = 定位器::new("wrapper.node");
        assert_eq!(l.模块片段, "wrapper.node");
    }

    /// 真机定位回归（#[ignore]，真机 QQ 在跑时单独跑）：
    /// cargo test 真机定位 -- --ignored --nocapture
    fn _找QQ进程() -> Option<i32> {
        // 扫 /proc 找 cmdline 含 /usr/bin/qq 且 maps 含 wrapper.node 的
        for ent in std::fs::read_dir("/proc").ok()? {
            let ent = ent.ok()?;
            let name = ent.file_name().to_string_lossy().to_string();
            if let Ok(pid) = name.parse::<i32>() {
                let cmd = std::fs::read_to_string(format!("/proc/{}/cmdline", pid)).unwrap_or_default();
                let maps = std::fs::read_to_string(format!("/proc/{}/maps", pid)).unwrap_or_default();
                if cmd.contains("qq") && maps.contains("wrapper.node") && cmd.contains("/usr/bin/qq") {
                    return Some(pid);
                }
            }
        }
        None
    }

    /// 焊底线：ELF 扫锚点反推入口 - 真机离线验证（读 wrapper.node 镜像）
    #[test]
    fn 测试扫锚点反推入口存在() {
        // 该函数在真机 QQ 进程内才能跑通（读 /proc/self/maps），离线只验签名/不 panic
        let l = 定位器::new("nonexistent_module_xyz");
        // 模块不存在应报错不 panic
        assert!(l.找钩子目标().is_err());
    }

    /// 焊底线：锚点变体表非空且含 C g_rules 关键变体
    #[test]
    fn 测试锚点变体含关键项() {
        // 这些常量是内部实现细节，通过找钩子目标路径间接验证；此处只验公开锚点常量
        assert!(发包锚点.contains(&"msf.SendMsfRequest") || 发包锚点.contains(&"MSFSendRequest"));
    }

    /// 真机定位回归：跑完整 找钩子目标（版本自适应），验证地址落在 wrapper.node 可执行段内
    #[test]
    #[ignore]
    fn 真机定位发包入口() {
        let pid = _找QQ进程().expect("该有真机 QQ 进程");
        println!("QQ 进程 pid={}", pid);
        let l = 定位器::指定进程("wrapper.node", pid);
        let 目标 = l.找钩子目标().expect("该定位出发包/收包入口");
        println!("发包入口=0x{:x} 收包入口=0x{:x}", 目标.发包入口, 目标.收包入口);
        assert!(目标.发包入口 != 0 && 目标.收包入口 != 0);
    }



}
