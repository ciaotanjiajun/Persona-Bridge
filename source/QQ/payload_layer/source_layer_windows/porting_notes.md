# source_layer_windows — 移植对照说明

Windows 版载荷 `qqhook.dll`：跟 Linux 版 `源码层`（Rust cdylib `qq-payload`）同构的移植，目标 QQNT 9.9.36-53722（`wrapper.node` x64）。
本文件给「Linux 源码更新 → 同步到 Windows 版」的人/定时任务看：模块映射、ABI 差异、定位方法、已验证/未验证边界。

## 1. 目录与模块映射

| Linux `source_layer\src\` | Windows `source_layer_windows\src\` | 差异 |
|---|---|---|
| `lib.rs`（ctor/日志/截获处理/init/导出） | `lib.rs` | ctor 改用 `.CRT$XCU` 静态初始化器；进程判定用 `GetCommandLineW`+exe 名；日志写 DLL 同目录 `qqhook.log`（可 `QQHOOK_LOG` 覆盖）+ `OutputDebugStringW` |
| `hook.rs`（内联挂钩 + naked stub + 真发包） | `hook.rs` | x64 Windows ABI：参数 rcx/rdx/r8/r9 + 第5参 `[rsp+0x28]`；改页保护 `VirtualProtect`；跳板/中继 `FF 25` 绝对跳；`FlushInstructionCache` |
| `pipe.rs`（QHP1 帧 + AF_UNIX socket） | `pipe.rs` | QHP1 帧编解码逐字节相同；传输层换命名管道 server：`\\.\pipe\qqhook-control-<pid>`、`\\.\pipe\qqhook-recv-<pid>`（pid=`std::process::id()`）；收包钩子只入队，独立线程写 recv 管道（不阻塞 QQ 线程） |
| `memory.rs`（/proc maps 安全读 + mprotect） | `win.rs` 后半 | `VirtualQuery` 逐段校验 `MEM_COMMIT`+可读保护再 copy；`读stdstring` 布局同 Linux（24B libc++ string） |
| `anchor.rs` / `locate.rs`（锚串扫 wrapper.node + .pdata 定位） | 未移植 | 目前 RVA 硬编码在 `lib.rs` 顶部（见第 3 节）；QQ 升级需重新定位 |
| `Cargo.toml`（libc/thiserror 依赖） | `Cargo.toml` | **零依赖**：Win32 函数在 `win.rs` 手写 `extern "system"` + `#[link(name="kernel32")]` |

构建：`build.ps1`（PowerShell）。依赖 rustc 1.100.1（host msvc）+ `x86_64-pc-windows-gnu` std/rust-mingw（已装到 `C:\Users\Admin\Downloads\rust\1.100.1\lib\rustlib\x86_64-pc-windows-gnu\`）；linker=`...\x86_64-pc-windows-msvc\bin\rust-lld.exe`，`RUSTFLAGS=-C link-self-contained=yes`，`--offline`。
产物：`target\x86_64-pc-windows-gnu\release\qqhook.dll`。成品：`artifacts_windows\qqhook.dll` + `SHA256SUMS.txt`。

## 2. 导出符号（与 Linux 版同名）

`qqhook_rs_init` / `qqhook_start_dynamic` / `qqhook_stop_dynamic` / `qqhook_unload_dynamic` / `qqhook_is_loaded` / `qqhook_rs_send_count`，另有 `qqhook_rs_recv_count` / `qqhook_rs_push_count` / `qqhook_windows_version`。

自启动：`.CRT$XCU` 里的 `载荷构造` → 仅 QQ 主进程（exe 名 `QQ.exe` 且命令行不含 `--type=`/`renderer`/`gpu-process`；调试可 `QQHOOK_FORCE=1` 绕过）→ 起 `初始化线程` → 100×100ms 重试 `qqhook_rs_init()`。
进程级单例：`CreateMutexW("Local\\qqhook-win-lock-<pid>")`。

## 3. 钩子目标（wrapper.node 9.9.36-53722，均相对模块基址 RVA）

| 用途 | RVA | 定位锚串 | 入口序言（校验 5 字节） |
|---|---|---|---|
| 发包 `MSFService::SendMsfRequest` | `0x754964` | `msf.SendMsfRequest` | `55 41 57 41 56` |
| 响应收包 `DidRecvResponseData` | `0x1c14718` | `MSF recv seq:` | `55 41 57 41 56` |
| 推送收包 `InternalPushTask` | `0x1c12af8` | `MSF task pushed seq:{} ...` | `55 41 57 41 56` |

三处入口第一指令 `55`(push rbp) `41 57`(push r15) `41 56`(push r14) → 覆盖长恰为 5，整指令边界。
`执行初始化()` 会校验序言字节，不符则明确写日志放弃该目标（不会瞎挂）。

**QQ 升级后如何重新定位**（参考，Linux 版 `anchor.rs` 的等价手工流程）：
1. 用反汇编器/脚本在 `wrapper.node` 里搜锚串 xref（lea 引用该字符串的函数即目标）；
2. `SendMsfRequest` 第 5 参 `completion*` 在 `[rsp+0x28]`；`DidRecvResponseData` 参数 rcx=this, rdx=slot(→ packet=`*(rdx)`), r8d=err；`InternalPushTask` rcx=this, rdx=slot(→packet=`*(rdx)`)。
3. 更新 `lib.rs` 顶部三个 `RVA_*` 与 `目标序言`，重跑 `build.ps1`。

### 包结构偏移（反汇编推得，真机注入时用日志核对）

响应包（packet=`*(a1)`）：`+0x18` seq(u64)、`+0x20` cmd(libc++ string)、`+0x38` vec_ptr→`{begin,end}`、`+0x40` err(dword)。
推送包（packet=`*(slot)`）：`C=*(packet)`；cmd=`C+0`(string)；body=`*(C+0x20)`→`{begin,end}`；seq=`packet+0x58`；`packet+0x38` 另一 string（uin 类）。
日志若显示推送 `cmd`/`body_len` 为空，用日志里的 `ctx48=` / `packet70=` 十六进制核对偏移后再改 `推送_处理入口`。

## 4. 真发包（Windows 5 参 ABI）

`SendMsfRequest(rcx=service, rdx=cmd*(libc++ string 24B), r8=body_span*({begin,end,cap}), r9=trace*(16B 全0), [rsp+0x28]=completion*)`
- `service`：钩子捕获的 rcx（`hook::发包服务址`），须 `>0x10000`，没捕获到则回 status=-1。
- cmd string：≤22 字节 SSO（`[0]=len<<1`，数据 `+1`）；长串 `[0..8]=cap|1`、`+8=len`、`+16=ptr`（cap=(len+16)&!15，≤255）。
- completion 32B：`+0x00..0x0f` 零；`+0x10=空管理回调`；`+0x18=空调度回调`（`空管理回调` op<2 写回 manager/invoker、op==0 清零 out 前 16B、op≥4 写 out=1）。
- 调用地址 = 钩子目标（`发包入口址`），走 stub→截获→跳板→原函数→ret 完整链（直调跳板会 `jmp` 不返回）。

## 5. 协议端对接（Windows 命名管道，与 `OneBot/服务端.py` 约定一致）

- control：协议端 `open(r"\\.\pipe\qqhook-control-<pid>", "rwb")` 发 QHP1 帧 `op=2`(或 1) cmd+body → 载荷 `真发包` → 回 `op=3` 同 request_id、status 0/-1、cmd 回填。
- recv：载荷 accept 后把收包/推送以 `op=6` 帧（request_id=seq）写入；帧体只入队，由 `qqhook-push` 线程串行写，写失败即关句柄等重连。
- 管道 buffer 64KB、BYTE 模式；`读满/写全部` 循环处理部分读写；单帧体上限 8MB。
- 协议端 `帧会话.py` / `钩子.py` 需按 `\\.\pipe\qqhook-*-<pid>` 打开（pid 由注入器写运行时目录 `载荷pid.txt`）。

## 6. 已验证 / 未验证

已验证（2026-12-21）：crate 编译链接通过（rust-lld + gnu std，`qqhook.dll` 5.1MB）；PE 导出 9 符号名正确；Python 进程 `LoadLibrary` 冒烟：`.CRT$XCU` 构造器被执行、日志落盘、`qqhook_rs_init` 重试返回 1（无 wrapper.node 时的预期）。
未验证（需真机注入）：三个钩子实际安装与触发；发包 5 参 ABI / completion 行为；响应/推送包结构偏移；与协议端命名管道联调（注入器尚未编写）。
