# 原生产物布局（按目标分目录，随包带齐）

对照 NotRainMeow（`packages/runtime/native/<target>/`）的做法：
**上层按 `${process.platform}-${process.arch}` 选目录，不现场编译、不判断平台。**
目标矩阵与通道契约的单一事实源是 `Bridge/source/OneBot/target.py`。

```
artifacts/
├── win32-x64/    qqhook.dll + injector_windows.py（或 utils/injector_windows.py）+ targets.json
├── win32-arm64/  qqhook.dll + targets.json
├── linux-x64/    libqq_payload-final-1211.so + injector + targets.json
├── linux-arm64/  libqq_payload-final-1211.so + injector + targets.json
└── SHA256SUMS.txt
```

现状与补齐方式：

| 目标 | 载荷源码 | 注入器 | 成品 | 需要你在目标平台做的 |
|---|---|---|---|---|
| `linux-x64` | `source_layer/`（Rust） | `utils/injector`（ELF） | ✅ `artifacts/libqq_payload-final-1211.so`（兼容回退，见 `target.载荷路径()`） | 已实测 |
| `linux-arm64` | `source_layer/` | 需交叉编译 ELF | ❌ 未编 | 在 arm64 Linux 上 `cargo build --release` + 编译注入器 |
| `win32-x64` | `source_layer_windows/`（Rust + `build.ps1`） | ✅ `utils/injector_windows.py` | ❌ 只有 `source_layer_windows/artifacts_windows/SHA256SUMS.txt`，无 `qqhook.dll` | 在 Windows x64 跑 `build.ps1` 编出 `qqhook.dll`，真机注入验证 |
| `win32-arm64` | `source_layer_windows/` | `utils/injector_windows.py` | ❌ 未编 | 同 x64，按 arm64 目标编 |

`targets.json` 只放「按 QQ 版本需要覆盖的锚点/参数」，默认留空表示按日志行/符号现场发现
（对照 SnowNative `resolve.rs` 与 NotRainMeow 的 `SNOWNATIVE.md`：不硬编码偏移，QQ 升级一般不用改）。
`injector_windows.py` 的命名管道 `\\.\pipe\qqhook-<control|recv>-<pid>` 与
`frame_session.py`／`target.通道名()` 对齐，Linux 的 `mojo.<pid>.<control|recv>.sock` 同理。

macOS 不在目标矩阵里：QQNT 的 macOS 客户端没有对应的有头注入面，
`target.不支持说明()` 会给出准确原因而不是假装能跑。
