//! Win32 FFI（零依赖手写：只声明用到的 kernel32 符号，链接 rust-mingw 自带的 libkernel32.a）
//! 以及基于 VirtualQuery 的同进程安全读 / libc++ std::string 读取。
#![allow(non_snake_case, non_camel_case_types, dead_code)]

use core::ffi::c_void;

pub type HANDLE = *mut c_void;
pub type HMODULE = *mut c_void;
pub type BOOL = i32;
pub type DWORD = u32;
pub type WCHAR = u16;

pub const INVALID_HANDLE_VALUE: HANDLE = usize::MAX as HANDLE;

pub const PAGE_NOACCESS: u32 = 0x01;
pub const PAGE_READONLY: u32 = 0x02;
pub const PAGE_READWRITE: u32 = 0x04;
pub const PAGE_WRITECOPY: u32 = 0x08;
pub const PAGE_EXECUTE: u32 = 0x10;
pub const PAGE_EXECUTE_READ: u32 = 0x20;
pub const PAGE_EXECUTE_READWRITE: u32 = 0x40;
pub const PAGE_EXECUTE_WRITECOPY: u32 = 0x80;
pub const PAGE_GUARD: u32 = 0x100;

pub const MEM_COMMIT: u32 = 0x1000;
pub const MEM_RESERVE: u32 = 0x2000;
pub const MEM_FREE: u32 = 0x10000;
pub const MEM_RELEASE: u32 = 0x8000;

pub const ERROR_PIPE_CONNECTED: u32 = 535;
pub const ERROR_ALREADY_EXISTS: u32 = 183;

// CreateNamedPipeW 模式位
pub const PIPE_ACCESS_DUPLEX: u32 = 0x3;
pub const PIPE_TYPE_BYTE: u32 = 0x0;
pub const PIPE_READMODE_BYTE: u32 = 0x0;
pub const PIPE_WAIT: u32 = 0x0;

// Toolhelp32
pub const TH32CS_SNAPMODULE: u32 = 0x8;
pub const TH32CS_SNAPMODULE32: u32 = 0x10;

#[repr(C)]
pub struct MEMORY_BASIC_INFORMATION {
    pub BaseAddress: *mut c_void,
    pub AllocationBase: *mut c_void,
    pub AllocationProtect: u32,
    pub PartitionId: u16,
    pub _pad0: u16,
    pub RegionSize: usize,
    pub State: u32,
    pub Protect: u32,
    pub Type: u32,
    pub _pad1: u32,
}

#[repr(C)]
pub struct SYSTEMTIME {
    pub wYear: u16,
    pub wMonth: u16,
    pub wDayOfWeek: u16,
    pub wDay: u16,
    pub wHour: u16,
    pub wMinute: u16,
    pub wSecond: u16,
    pub wMilliseconds: u16,
}

#[repr(C)]
pub struct MODULEENTRY32W {
    pub dwSize: u32,
    pub th32ModuleID: u32,
    pub th32ProcessID: u32,
    pub GlblcntUsage: u32,
    pub ProccntUsage: u32,
    pub modBaseAddr: *mut u8,
    pub modBaseSize: u32,
    pub hModule: HMODULE,
    pub szModule: [u16; 256],
    pub szExePath: [u16; 260],
}

#[link(name = "kernel32")]
extern "system" {
    pub fn GetModuleHandleW(lpModuleName: *const WCHAR) -> HMODULE;
    pub fn GetModuleFileNameW(hModule: HMODULE, lpFilename: *mut WCHAR, nSize: DWORD) -> DWORD;
    pub fn GetCurrentProcess() -> HANDLE;
    pub fn GetCurrentProcessId() -> DWORD;
    pub fn GetCommandLineW() -> *const WCHAR;
    pub fn GetLastError() -> DWORD;
    pub fn GetLocalTime(lpSystemTime: *mut SYSTEMTIME);
    pub fn VirtualQuery(
        lpAddress: *const c_void,
        lpBuffer: *mut MEMORY_BASIC_INFORMATION,
        dwLength: usize,
    ) -> usize;
    pub fn VirtualProtect(
        lpAddress: *mut c_void,
        dwSize: usize,
        flNewProtect: u32,
        lpflOldProtect: *mut u32,
    ) -> BOOL;
    pub fn VirtualAlloc(
        lpAddress: *mut c_void,
        dwSize: usize,
        flAllocationType: u32,
        flProtect: u32,
    ) -> *mut c_void;
    pub fn VirtualFree(lpAddress: *mut c_void, dwSize: usize, dwFreeType: u32) -> BOOL;
    pub fn FlushInstructionCache(hProcess: HANDLE, lpBaseAddress: *const c_void, dwSize: usize) -> BOOL;
    pub fn CreateNamedPipeW(
        lpName: *const WCHAR,
        dwOpenMode: u32,
        dwPipeMode: u32,
        nMaxInstances: u32,
        nOutBufferSize: u32,
        nInBufferSize: u32,
        nDefaultTimeOut: u32,
        lpSecurityAttributes: *const c_void,
    ) -> HANDLE;
    pub fn ConnectNamedPipe(hNamedPipe: HANDLE, lpOverlapped: *mut c_void) -> BOOL;
    pub fn DisconnectNamedPipe(hNamedPipe: HANDLE) -> BOOL;
    pub fn PeekNamedPipe(
        hNamedPipe: HANDLE,
        lpBuffer: *mut c_void,
        nBufferSize: DWORD,
        lpBytesRead: *mut DWORD,
        lpTotalBytesAvail: *mut DWORD,
        lpBytesLeftThisMessage: *mut DWORD,
    ) -> BOOL;
    pub fn ReadFile(
        hFile: HANDLE,
        lpBuffer: *mut c_void,
        nNumberOfBytesToRead: DWORD,
        lpNumberOfBytesRead: *mut DWORD,
        lpOverlapped: *mut c_void,
    ) -> BOOL;
    pub fn WriteFile(
        hFile: HANDLE,
        lpBuffer: *const c_void,
        nNumberOfBytesToWrite: DWORD,
        lpNumberOfBytesWritten: *mut DWORD,
        lpOverlapped: *mut c_void,
    ) -> BOOL;
    pub fn CloseHandle(hObject: HANDLE) -> BOOL;
    pub fn OutputDebugStringW(lpOutputString: *const WCHAR);
    pub fn CreateMutexW(
        lpMutexAttributes: *const c_void,
        bInitialOwner: BOOL,
        lpName: *const WCHAR,
    ) -> HANDLE;
    pub fn CreateToolhelp32Snapshot(dwFlags: DWORD, th32ProcessID: DWORD) -> HANDLE;
    pub fn Module32FirstW(hSnapshot: HANDLE, lpme: *mut MODULEENTRY32W) -> BOOL;
    pub fn Module32NextW(hSnapshot: HANDLE, lpme: *mut MODULEENTRY32W) -> BOOL;
}

// ============ 字符串工具 ============

pub fn 宽串(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

pub fn 宽转串(w: &[u16]) -> String {
    let n = w.iter().position(|&c| c == 0).unwrap_or(w.len());
    String::from_utf16_lossy(&w[..n])
}

// ============ 进程/模块信息 ============

/// GetModuleHandleW(名) 取已加载模块基址；找不到返回 0
pub fn 模块基址(名: &str) -> u64 {
    let w = 宽串(名);
    unsafe { GetModuleHandleW(w.as_ptr()) as u64 }
}

/// Toolhelp32 遍历已加载模块找基址（GetModuleHandleW 失败时兜底）
pub fn 模块基址_扫描(名: &str) -> u64 {
    let 名小 = 名.to_ascii_lowercase();
    unsafe {
        let 快照 = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, GetCurrentProcessId());
        if 快照 == INVALID_HANDLE_VALUE || 快照.is_null() {
            return 0;
        }
        let mut 项: MODULEENTRY32W = std::mem::zeroed();
        项.dwSize = std::mem::size_of::<MODULEENTRY32W>() as u32;
        let mut 基 = 0u64;
        if Module32FirstW(快照, &mut 项) != 0 {
            loop {
                if 宽转串(&项.szModule).to_ascii_lowercase() == 名小 {
                    基 = 项.modBaseAddr as u64;
                    break;
                }
                if Module32NextW(快照, &mut 项) == 0 {
                    break;
                }
            }
        }
        CloseHandle(快照);
        基
    }
}

/// 当前进程 exe 全路径
pub fn 当前exe路径() -> String {
    let mut buf = [0u16; 1024];
    let n = unsafe { GetModuleFileNameW(std::ptr::null_mut(), buf.as_mut_ptr(), buf.len() as u32) } as usize;
    if n == 0 || n >= buf.len() {
        return String::new();
    }
    宽转串(&buf[..n])
}

/// 当前进程完整命令行
pub fn 命令行() -> String {
    let p = unsafe { GetCommandLineW() };
    if p.is_null() {
        return String::new();
    }
    let mut len = 0usize;
    unsafe {
        while len < 65536 && *p.add(len) != 0 {
            len += 1;
        }
        String::from_utf16_lossy(std::slice::from_raw_parts(p, len))
    }
}

/// 本地时间 "HH:MM:SS.mmm"
pub fn 时刻串() -> String {
    unsafe {
        let mut st: SYSTEMTIME = std::mem::zeroed();
        GetLocalTime(&mut st);
        format!(
            "{:02}:{:02}:{:02}.{:03}",
            st.wHour, st.wMinute, st.wSecond, st.wMilliseconds
        )
    }
}

// ============ 同进程安全读 ============

/// 该页保护是否可读（排除 NOACCESS / GUARD / 纯 EXECUTE）
pub fn 可读(protect: u32) -> bool {
    if protect & (PAGE_NOACCESS | PAGE_GUARD) != 0 {
        return false;
    }
    matches!(
        protect & 0xff,
        PAGE_READONLY | PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY
    )
}

/// 安全读：逐段 VirtualQuery 校验已提交且可读后再 copy，任何异常返回 None（绝不触发访问违例）
pub fn 安全读(addr: u64, len: usize) -> Option<Vec<u8>> {
    if addr == 0 || len == 0 || len > 0x4000000 {
        return None;
    }
    let end = addr.checked_add(len as u64)?;
    let mut p = addr;
    while p < end {
        let mut mbi: MEMORY_BASIC_INFORMATION = unsafe { std::mem::zeroed() };
        let r = unsafe {
            VirtualQuery(
                p as *const c_void,
                &mut mbi,
                std::mem::size_of::<MEMORY_BASIC_INFORMATION>(),
            )
        };
        if r == 0 {
            return None;
        }
        if mbi.State != MEM_COMMIT || !可读(mbi.Protect) {
            return None;
        }
        let 基 = mbi.BaseAddress as u64;
        let 区末 = 基.checked_add(mbi.RegionSize as u64)?;
        if p < 基 || 区末 <= p {
            return None;
        }
        p = 区末.min(end);
    }
    let mut buf = vec![0u8; len];
    unsafe {
        std::ptr::copy_nonoverlapping(addr as *const u8, buf.as_mut_ptr(), len);
    }
    Some(buf)
}

pub fn 读u64(addr: u64) -> Option<u64> {
    安全读(addr, 8).map(|b| u64::from_le_bytes(b.try_into().unwrap_or([0; 8])))
}

pub fn 读u32(addr: u64) -> Option<u32> {
    安全读(addr, 4).map(|b| u32::from_le_bytes(b.try_into().unwrap_or([0; 4])))
}

/// 读 libc++ std::string（MSVC 构建的 QQNT，布局与 Linux 一致：24 字节对象）
///   首字节 bit0=1 → 长串：+0x08=长度，+0x10=数据指针
///   首字节 bit0=0 → SSO 短串：首字节>>1=长度，数据从 +0x1 内联（≤22）
pub fn 读stdstring(addr: u64) -> String {
    let 对象 = match 安全读(addr, 0x18) {
        Some(b) => b,
        None => return String::new(),
    };
    let 首 = 对象[0];
    if 首 & 0x1 != 0 {
        let 长 = u64::from_le_bytes(对象[0x08..0x10].try_into().unwrap_or([0; 8]));
        let 指针 = u64::from_le_bytes(对象[0x10..0x18].try_into().unwrap_or([0; 8]));
        if 长 == 0 || 长 > 0x10000 || 指针 == 0 {
            return String::new();
        }
        return match 安全读(指针, 长 as usize) {
            Some(b) => String::from_utf8_lossy(&b).to_string(),
            None => String::new(),
        };
    }
    let 长 = (首 >> 1) as usize;
    if 长 == 0 || 长 > 0x16 {
        return String::new();
    }
    let 止 = (1 + 长).min(对象.len());
    if 止 <= 1 {
        return String::new();
    }
    String::from_utf8_lossy(&对象[1..止]).to_string()
}
