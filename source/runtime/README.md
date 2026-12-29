# 平台契约与发行层（对齐 NotRainMeow `packages/runtime`）

这一层集中「跨平台契约 + 发行布局 + 平台分派」，对应 NotRainMeow 的
`packages/common/src/release-targets.ts` + `packages/runtime/` + `packages/bridge` 的平台分派部分。
上层（OneBot / 协议层 / Machine 核心）只认这一套契约，不判断自己跑在什么系统上。

```
source/runtime/
├── target.py                 目标矩阵、QHP1 帧、control/recv 通道命名、产物/注入器路径（单一事实源）
├── host_backend.py           宿主层平台分派（认号 / 挂载荷 / 配置根），Win 委托 injector_windows.py
├── check_release_layout.py   发行布局自检：python3 check_release_layout.py [--json]
├── native/<目标>/targets.json 按目标分目录的发行清单（成品随包带齐到此，或回退存量 artifacts/）
└── README.md                 本文件
```

**上层按 `${platform}-${arch}` 选目录，不现场编译、不判断平台。** 目标矩阵：
`win32-x64 / win32-arm64 / linux-x64 / linux-arm64`。

| 目标 | 载荷源码 | 注入器 | 成品 | 需要你在目标平台做的 |
|---|---|---|---|---|
| `linux-x64` | `QQ/payload_layer/source_layer/`（Rust） | `QQ/payload_layer/utils/injector`（ELF） | ✅ `QQ/payload_layer/artifacts/libqq_payload-final-1211.so`（存量回退，见 `target.载荷路径()`） | 已实测 |
| `linux-arm64` | 同上 | 需交叉编译 ELF | ❌ 未编 | 在 arm64 Linux 上 `cargo build --release` + 编译注入器，放入 `native/linux-arm64/` |
| `win32-x64` | `QQ/payload_layer/source_layer_windows/`（Rust + `build.ps1`） | ✅ `QQ/payload_layer/utils/injector_windows.py` | ❌ 只有 `artifacts_windows/SHA256SUMS.txt`，无 `qqhook.dll` | 在 Windows x64 跑 `build.ps1` 编出 `qqhook.dll`，放入 `native/win32-x64/`，真机注入验证 |
| `win32-arm64` | 同上 | `injector_windows.py` | ❌ 未编 | 同 x64，按 arm64 目标编 |

`targets.json` 只放「按 QQ 版本需要覆盖的锚点/参数」，默认留空表示按日志行/符号现场发现
（对照 SnowNative `resolve.rs` 与 NotRainMeow 的 `SNOWNATIVE.md`：不硬编码偏移，QQ 升级一般不用改）。
`injector_windows.py` 的命名管道 `\\.\pipe\qqhook-<control|recv>-<pid>` 与
`frame_session.py`／`target.通道名()` 对齐，Linux 的 `mojo.<pid>.<control|recv>.sock` 同理。

macOS 不在目标矩阵里：QQNT 的 macOS 客户端没有对应的有头注入面，
`target.不支持说明()` 会给出准确原因而不是假装能跑。
