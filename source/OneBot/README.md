# OneBot 共用层

**跨平台**的 OneBot v12 共用层（对外服务）。接第二个平台时这一层一行都不用改。

分层判据（2026-12-12）：**固定 / 必须编译 = Rust，扩展 / 常变 = Python**。
OneBot 这层是「协议壳」（不常改），所以**主体在 Rust**；Python 侧留投递 + 各平台动作面接入。

## 两个内核

| | 文件 | 干什么 |
|---|---|---|
| **Rust 共用层** | `source_layer/src/action_service.rs`、`onebot端.rs` | HTTP + token 鉴权 + action 路由 + 11/12 翻译 + 事件投递。**这是共用主体**，三平台共用一份 |
| **Python 共用层** | `服务端.py`、`动作worker.py`、`v12.py`、`网络.py` | `OneBot端` 基类（投递）、`动作worker.py`（把 B站/抖音的动作面挂到 Rust 骨架，跨语言） |

**QQ** 经 `source/QQ/protocol_layer/protocol_lib/source_layer/src/onebot桥.rs` 直接接 Rust 共用层（协议层本身是 Rust）。
**B站/抖音** 协议层是 Python，经 `动作worker.py` + Rust `外接端.rs` 接入（动作业务在 Python，协议壳在 Rust）。

## 目录

| 路径 | 说明 |
|---|---|
| `source_layer/` | Rust 源码（`src/`，含 `动作服务.rs`/`onebot端.rs`/`动作后端.rs`/`外接端.rs`/`v12.rs`… 与两个 bin） |
| `artifacts/` | **编译产物 / 发布物**（`onebot-服务端`、`onebot-网络`、`SHA256SUMS.txt` 校验清单） |
| `docs/` | 过程文档（搬移计划、进度总结、最终完成报告） |
| `*.py` | Python 侧（`服务端.py` 投递基类、`动作worker.py` 动作面接入、`v12.py` 两代翻译、`轮询骨架.py`、`日志控制.py`、`层路径.py`） |

## 源码 vs 发布物（照 NeroNet：两者分离，禁止混用）

- **仓库只应版本管理 `source_layer/`**，`artifacts/` 是 `cargo build` 的产物。
- `artifacts/` 里的 `onebot-服务端`、`onebot-网络` 对应 `source_layer/Cargo.toml` 的两个 `[[bin]]`，
  重编：`cd 源码层 && cargo build --release`，产物在 `source_layer/target/release/`，复制进 `artifacts/` 并更新 `SHA256SUMS.txt`。
- `artifacts/SHA256SUMS.txt` 是发布物校验清单（`sha256sum *` 生成），改动发布物后必须同步更新。

## 构建

```bash
cd 源码层
cargo build --release
```

## 端点约定（QQ 动作链，见交接文档「QQ 动作链路」）

- `:3000` — OneBot 动作服务（对外给机器人调）
- `:3031` — Rust 转发动作 → Python 动作库（B站/douyin `动作worker.py` 也在这套线协议上）
- `:3020` — Python 调 Rust 协议原语（QQ 用）
