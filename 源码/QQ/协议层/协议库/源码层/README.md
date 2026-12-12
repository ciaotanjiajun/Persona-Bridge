# QQ 协议端 - Rust 协议原语层

本目录只放 **Rust 协议原语**（固定 / 编译层）。动作业务在 **Python 动作库**（`../动作库/`），
经 `原语服务.rs` 这座桥来调本层的原语。

## 分层（2026-12-12 用户定：固定=编译/Rust，扩展=Python）

- **本目录（Rust）**：字段→字节（变长/字节段）· 字节→树（解包）· 构造Oidb · 发包/发包解析 · 会话状态。跟 QQ 协议格式绑定、不变。
- **`../动作库/`（Python）**：拼包（`造.py`）· 解包取值（`解树.py`）· 全部动作业务（message/query/group/…）。常变、好改。

## 目录结构

```
源码层/
├── Cargo.toml
├── src/
│   ├── lib.rs           # 模块入口
│   ├── protocol.rs      # 协议端主逻辑（处理动作：先问 Python 动作库，未翻的走 Rust actions 兜底）
│   ├── 原语服务.rs       # ★ 给 Python 动作层暴露协议原语（:3020，一行一 JSON）
│   ├── 动作转发.rs       # ★ 把 action 转发到 Python 动作库（:3031），回 __未翻__ 则 Rust 兜底
│   ├── onebot桥.rs       # 把本协议端接到统一 OneBot 共用层（动作服务.rs）
│   ├── actions/         # Rust 动作引擎（兜底；渐进翻译到 Python 动作库）
│   ├── oidb.rs          # 发包 / 发包解析
│   ├── wire_format.rs   # 线消息编解码（protobuf 式字段树）
│   ├── message_builder.rs # 字段→字节原语 + 构造Oidb + 各构造Xxx
│   ├── persistence.rs   # 持久化 (SQLite)
│   └── codec.rs         # 编解码器 (NT 包 ↔ OneBot 消息)
└── tests/
```

## 端点约定

| 端口 | 谁 | 干什么 |
|---|---|---|
| `:3000` | OneBot 动作服务 | 对外给机器人调 |
| `:3031` | Python 动作库 | Rust 转发动作过来（`动作转发.rs` 出，`动作入口.py` 收） |
| `:3020` | Rust 原语服务 | Python 调协议原语（`原语客户端.py` 出，`原语服务.rs` 收） |

## 构建 / 测试

```bash
cargo build --release
cargo test
```

## 状态

- [x] 协议原语（变长/字节段/解包/构造Oidb/发包）
- [x] 原语服务 + 动作转发（Python 动作层接入）
- [x] OneBot 共用层接入（onebot桥）
- [x] Rust 动作引擎（actions/，218 动作，作兜底）
- [ ] 动作全量翻译到 Python 动作库（渐进，翻一个接一个）
