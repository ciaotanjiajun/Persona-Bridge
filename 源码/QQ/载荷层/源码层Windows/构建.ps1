# 构建 qqhook.dll（Windows 版载荷）
#   rustc 1.100.1（host x86_64-pc-windows-msvc）+ 已补装的 x86_64-pc-windows-gnu std/rust-mingw
#   linker 用 rust-lld + -C link-self-contained=yes（不依赖 MSVC/SDK、不访问网络，零 crate 依赖）
# 产物: target\x86_64-pc-windows-gnu\release\qqhook.dll
$ErrorActionPreference = 'Stop'
$RustRoot = 'C:\Users\Admin\Downloads\rust\1.100.1'
$env:PATH = "$RustRoot\bin;" + $env:PATH
$env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = "$RustRoot\lib\rustlib\x86_64-pc-windows-msvc\bin\rust-lld.exe"
$env:RUSTFLAGS = '-C link-self-contained=yes'
Set-Location -LiteralPath $PSScriptRoot
& "$RustRoot\bin\cargo.exe" build --release --target x86_64-pc-windows-gnu --offline
if ($LASTEXITCODE -ne 0) { throw "cargo build 失败 ($LASTEXITCODE)" }
Get-Item 'target\x86_64-pc-windows-gnu\release\qqhook.dll' | Select-Object FullName, Length, LastWriteTime