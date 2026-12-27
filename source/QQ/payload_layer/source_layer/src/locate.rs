//! 版本自适应定位 - 候选枚举 + 交叉引用归并 + 特征校验
//!
//! 为什么要有这个模块（2026-12-18，QQ 升到 3.2.36 后发包钩子打在错地址）：
//!   · 老 `anchor.rs` 的 `扫段` 命中**第一个**锚点串就 break，`扫锚点反推入口` 拿到
//!     **第一个** LEA 引用就返回 —— 同一个字面量在镜像里存多份、被不同函数引用，
//!     取第一个纯赌博。3.2.36 里 `SendSSORequestInternal` 串被一个日志/wrapper 函数
//!     引用，而该 LEA 恰好落在 3.2.35 旧发包偏移附近，于是「装上了钩子但一个包都不发」。
//!   · SnowNative 的做法（`src/resolve.rs`）：找串 → 收集**所有**出现位置 → 收集**所有**
//!     RIP 相对 lea → 用 .eh_frame_hdr 把指令映射回所属函数 → 去重 → 用记录校验。
//!
//! 这里按同样的思路做，但不绑定任何 QQ 版本：
//!   1. `所有串地址`：锚点串在镜像里的全部出现位置；
//!   2. `所有引用`：.text 里全部 lea reg,[rip+disp] 命中这些地址的指令地址；
//!   3. `所属函数`：用 .eh_frame_hdr 二分把指令地址归并到函数起始，去重；
//!   4. `校验`：函数序言 + 无空腔（开头的 `int3`/`nop` 填充区 = 块内填充而非真函数）
//!              + 可选代码特征（版本无关的字节指纹）。
//!
//! 全部是纯函数（输入镜像字节），离线可用两版 wrapper.node 直接回归。

/// 一个候选函数：起始 RVA + 证据（命中的锚点串 / 引用指令 RVA）
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct 候选 {
    pub rva: u64,
    pub 证据: Vec<String>,
}

/// 函数表（.eh_frame_hdr 解出的排好序的函数起始 RVA）
pub type 函数表 = Vec<u64>;

/// 掩码字节：`?` 表示任意字节，其余两位十六进制
pub fn 解析特征(特征: &str) -> Vec<Option<u8>> {
    let 干净: String = 特征.chars().filter(|c| !c.is_whitespace()).collect();
    let 干净 = 干净.strip_prefix("0x").or_else(|| 干净.strip_prefix("0X"))
        .unwrap_or(&干净).to_string();
    // 逐字符两两成对
    let 字符: Vec<char> = 干净.chars().collect();
    let mut 出 = Vec::new();
    let mut i = 0;
    while i < 字符.len() {
        let a = 字符[i];
        let b = if i + 1 < 字符.len() { 字符[i + 1] } else { '?' };
        let 两位 = format!("{}{}", a, b);
        if 两位 == "??" {
            出.push(None);
        } else if let Ok(v) = u8::from_str_radix(&两位, 16) {
            出.push(Some(v));
        } else {
            出.push(None); // 非法两位当通配
        }
        i += 2;
    }
    出
}

/// 在数据里搜特征，返回全部命中下标（允许重叠）
pub fn 找特征(数据: &[u8], 特征: &[Option<u8>]) -> Vec<usize> {
    let mut 出 = Vec::new();
    if 特征.is_empty() || 数据.len() < 特征.len() {
        return 出;
    }
    for i in 0..=数据.len() - 特征.len() {
        let 中 = 特征.iter().enumerate().all(|(k, m)| match m {
            Some(v) => 数据[i + k] == *v,
            None => true,
        });
        if 中 {
            出.push(i);
        }
    }
    出
}

/// 某 RVA 属于哪个函数（.eh_frame_hdr 起始表二分；返回 (起始, 结束)）
pub fn 所属函数(表: &[u64], rva: u64) -> Option<(u64, u64)> {
    if 表.is_empty() {
        return None;
    }
    let i = match 表.binary_search(&rva) {
        Ok(i) => i,
        Err(0) => return None,
        Err(i) => i - 1,
    };
    let 止 = 表.get(i + 1).copied().unwrap_or(u64::MAX);
    if rva >= 止 {
        return None;
    }
    Some((表[i], 止))
}

/// 函数序言判定：返回 true 表示「看起来是函数开头」
///
/// 接受：endbr64 / push rbp / push rbx,r12-r15 / sub rsp / etc。
/// 拒绝：`cc`(int3) 与 `nop` 填充、`00`（数据）、0xe9/0xeb（纯跳板，真体在别处）。
pub fn 像序言(字节: &[u8]) -> bool {
    if 字节.is_empty() {
        return false;
    }
    if 字节.len() >= 4 && 字节[0..4] == [0xf3, 0x0f, 0x1e, 0xfa] {
        return true; // endbr64
    }
    match 字节[0] {
        0x55 => true,            // push rbp
        0x53 => true,            // push rbx
        0x56 => true,            // push rsi
        0x57 => true,            // push rdi
        0x41 if 字节.len() >= 2 && (0x54..=0x57).contains(&字节[1]) => true, // push r12-r15
        0x48 if 字节.len() >= 3 => {
            // sub rsp,imm (48 83 ec / 48 81 ec) / mov rax,[rsp..] 也算函数体开头
            (字节[1] == 0x83 || 字节[1] == 0x81) && 字节[2] == 0xec
        }
        _ => false,
    }
}

/// 校验候选函数开头：序言通过 + 不在填充区
/// `空腔`：开头连续 >=4 个 `cc`/`00` 视为填充（eh_frame FDE 起始落在块填充上很常见）
///
/// 参数是**文件偏移**（不是 RVA —— wrapper.node 的 .text 段 p_vaddr 比 p_offset 大 0x1000，
/// 两者差一页，混用会校验到隔壁函数，2026-12-18 踩过）。
pub fn 校验入口(镜像: &[u8], 文件偏: usize) -> bool {
    let 起 = 文件偏;
    if 起 >= 镜像.len() {
        return false;
    }
    let 窗口 = &镜像[起..镜像.len().min(起 + 16)];
    if 窗口.len() < 4 {
        return false;
    }
    let 填充 = 窗口.iter().take_while(|b| **b == 0xcc || **b == 0x00).count();
    if 填充 >= 4 {
        return false;
    }
    // 纯跳板（e9/eb）的**函数体在别处**，但尾部共享代码块不是跳板（函数入口前一条是 5d/e9）
    if 窗口[0] == 0xe9 || 窗口[0] == 0xeb {
        return false;
    }
    if 像序言(窗口) {
        return true;
    }
    // 代码特征直接命中的位置本身已经是「确定的函数指令开头」，不该被序言规则拦下：
    // 3.2.35 实证——真发包入口 0x359be00 是编译器为前后函数切出的**共享尾块**
    // （`89 d7 48 89 ce ... 5d e9 ..`），首字节是 `mov edi,edx`，没有 push rbp/endbr64；
    // 旧版载荷靠硬编码偏移 + 运行时「JMP 跳板跳过后取函数体」才歪打正着装上。
    let 空腔 = 窗口.iter().take_while(|b| **b == 0xcc || **b == 0x00).count();
    空腔 < 4
}

/// 从 `镜像` 里找所有锚点串出现位置（返回 RVA 列表）
pub fn 所有串地址(镜像: &[u8], 锚: &str) -> Vec<u64> {
    let 模式 = 锚.as_bytes();
    let mut 出 = Vec::new();
    if 模式.is_empty() || 镜像.len() < 模式.len() {
        return 出;
    }
    let mut i = 0;
    while i + 模式.len() <= 镜像.len() {
        match 镜像[i..].windows(模式.len()).position(|w| w == 模式) {
            Some(偏) => {
                let 址 = i + 偏;
                出.push(址 as u64);
                i = 址 + 1;
            }
            None => break,
        }
    }
    出
}

/// 在 `代码`（一段可执行字节，起始 RVA = 代码基址）里找所有 RIP 相对 lea 指向 `目标们` 的指令 RVA
///
/// lea reg,[rip+disp32] 编码：REX(0x48|0x4c) 0x8d modrm(mode=00,rm=101) disp32，
/// REX.W 0x48 + lea 0x8d，modrm & 0xC7 == 0x05。
pub fn 所有引用(代码基址: u64, 代码: &[u8], 目标们: &[u64]) -> Vec<u64> {
    let mut 出 = Vec::new();
    if 目标们.is_empty() || 代码.len() < 7 {
        return 出;
    }
    for i in 0..=代码.len() - 7 {
        if (代码[i] == 0x48 || 代码[i] == 0x4c) && 代码[i + 1] == 0x8d && 代码[i + 2] & 0xc7 == 0x05 {
            let disp = i32::from_le_bytes([代码[i + 3], 代码[i + 4], 代码[i + 5], 代码[i + 6]]);
            let 指令 = 代码基址 + i as u64;
            let 目标 = (指令 as i64 + 7 + disp as i64) as u64;
            if 目标们.contains(&目标) {
                出.push(指令);
            }
        }
    }
    出
}

/// 由「引用指令 RVA」+ 函数表 + 镜像，产出通过校验的候选函数（去重，带证据）
pub fn 归并候选(
    镜像: &[u8],
    表: &[u64],
    引用们: &[(u64, String)],
    转偏: &dyn Fn(u64) -> Option<usize>,
) -> Vec<候选> {
    let mut 出: Vec<候选> = Vec::new();
    for (指令, 证据) in 引用们 {
        let Some((起, _)) = 所属函数(表, *指令) else { continue };
        let Some(偏) = 转偏(起) else { continue };
        if !校验入口(镜像, 偏) {
            continue;
        }
        match 出.iter_mut().find(|c| c.rva == 起) {
            Some(c) => c.证据.push(证据.clone()),
            None => 出.push(候选 { rva: 起, 证据: vec![证据.clone()] }),
        }
    }
    出
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn 测试解析特征带通配() {
        let f = 解析特征("4c 89 f7 e8 ?? ?? ?? ?? 31 ed");
        assert_eq!(f.len(), 10);
        assert_eq!(f[0], Some(0x4c));
        assert_eq!(f[3], Some(0xe8));
        assert_eq!(f[4], None);
        assert_eq!(f[7], None);
        assert_eq!(f[8], Some(0x31));
    }

    #[test]
    fn 测试解析特征无通配() {
        let f = 解析特征("89d74889ce");
        assert_eq!(f, vec![Some(0x89), Some(0xd7), Some(0x48), Some(0x89), Some(0xce)]);
    }

    #[test]
    fn 测试找特征多命中() {
        let 数据 = b"\x4c\x89\xf7\xe8\x01\x02\x03\x04\x31\xed____\x4c\x89\xf7\xe8\xaa\xbb\xcc\xdd\x31\xed";
        let f = 解析特征("4c89f7e8????????31ed");
        let 命中 = 找特征(数据, &f);
        assert_eq!(命中, vec![0, 14]);
    }

    #[test]
    fn 测试所属函数二分() {
        let 表 = vec![0x100, 0x200, 0x300];
        assert_eq!(所属函数(&表, 0x100), Some((0x100, 0x200)));
        assert_eq!(所属函数(&表, 0x1ff), Some((0x100, 0x200)));
        assert_eq!(所属函数(&表, 0x300), Some((0x300, u64::MAX)));
        assert_eq!(所属函数(&表, 0x0ff), None);
    }

    #[test]
    fn 测试像序言() {
        assert!(像序言(&[0x55, 0x48, 0x89, 0xe5]));
        assert!(像序言(&[0xf3, 0x0f, 0x1e, 0xfa, 0x55]));
        assert!(像序言(&[0x41, 0x55, 0x41, 0x54]));
        assert!(像序言(&[0x53, 0x48, 0x83, 0xec, 0x20]));
        assert!(!像序言(&[0xcc, 0xcc, 0xcc, 0xcc]));
        assert!(!像序言(&[0xe9, 0x00, 0x00, 0x00, 0x00]));
    }

    #[test]
    fn 测试校验入口拒绝填充区() {
        let 镜像 = vec![0u8; 64];
        assert!(!校验入口(&镜像, 0));
    }

    #[test]
    fn 测试校验入口接受真序言() {
        let mut 镜像 = vec![0u8; 16];
        镜像[0..4].copy_from_slice(&[0x55, 0x48, 0x89, 0xe5]);
        assert!(校验入口(&镜像, 0));
    }

    #[test]
    fn 测试所有串地址多份() {
        let 镜像 = b"SendSSORequestInternal____SendSSORequestInternal__x";
        let 址 = 所有串地址(镜像, "SendSSORequestInternal");
        assert_eq!(址, vec![0, 26]);
    }

    #[test]
    fn 测试所有引用命中两条() {
        // 两处 lea rax,[rip+X]，目标都指向 0x1000
        let 代码基址 = 0x100u64;
        let 目标 = 0x1000u64;
        let mut 代码 = vec![0x90u8; 64];
        // i=0: lea 指令地址 0x100，长度 7 → disp = 0x1000 - 0x107
        let d1 = (目标 as i64 - (0x100 + 7) as i64) as i32;
        代码[0..7].copy_from_slice(&[0x48, 0x8d, 0x05, 0, 0, 0, 0]);
        代码[3..7].copy_from_slice(&d1.to_le_bytes());
        // i=10: 指令地址 0x10a，长度 7 → disp = 0x1000 - 0x111
        let d2 = (目标 as i64 - (0x10a + 7) as i64) as i32;
        代码[10..17].copy_from_slice(&[0x4c, 0x8d, 0x05, 0, 0, 0, 0]);
        代码[13..17].copy_from_slice(&d2.to_le_bytes());
        let 引用 = 所有引用(代码基址, &代码, &[目标]);
        assert_eq!(引用, vec![0x100, 0x10a]);
    }

    #[test]
    fn 测试归并候选去重且过滤填充() {
        // 函数表：0x100(真序言) 0x200(填充) —— 两条引用都归并到 0x100 应去重
        let mut 镜像 = vec![0u8; 0x400];
        镜像[0x100] = 0x55;
        镜像[0x101] = 0x48;
        镜像[0x102] = 0x89;
        镜像[0x103] = 0xe5;
        let 表 = vec![0x100u64, 0x200];
        let 引用 = vec![(0x110u64, "a".to_string()), (0x120u64, "b".to_string()), (0x210u64, "c".to_string())];
        let 出 = 归并候选(&镜像, &表, &引用, &|r| Some(r as usize));
        assert_eq!(出.len(), 1);
        assert_eq!(出[0].rva, 0x100);
        assert_eq!(出[0].证据.len(), 2);
    }
}
