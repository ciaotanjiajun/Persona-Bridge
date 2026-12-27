# QQ

QQ 机器人接入。三层组件协作，边界清晰、各司其职，**禁止跨层混用改动**。

## 组件分层

| 层 | 职责 | 语言 | 关键产物 |
|---|---|---|---|
| `host_layer/` | inject/start QQ、库解密、silk 依赖 | Python/脚本 | `scripts/start.sh`、`工具/inject.py` |
| `protocol_layer/` | 协议**原语**（字段→字节·解包·构造Oidb·发包）+ **动作库**（拼包·解包取值·动作业务） | Python | `protocol_lib/`（原语/动作/frame_session/main.py）、`contracts/` |
| `payload_layer/` | Rust 注入载荷，hook QQ 发包/收包 | Rust | `source_layer/`、`artifacts/*.so` |

**分层判据**：必须注入/hook QQ 进程 = Rust 编译物（仅载荷层）；其余协议层全 Python（原语、动作、解析、拼包、帧会话）。

## 源码 vs 发布物（照 NeroNet：分离，禁止混用）

- **源码层**（`payload_layer/source_layer/`）：载荷 Rust 源码，可 `cargo build` 重编。协议层已是 Python 源码（`protocol_lib/`），不需编译。
- **发布物**（`payload_layer/artifacts/`）：编译产物 + `SHA256SUMS.txt` 校验清单。改动后必须同步校验清单。
- 载荷层最终 so：`payload_layer/artifacts/libqq_payload-final-1211.so`（注入用，见 `payload_layer/utils/injector`）。
- 协议层无编译产物（纯 Python），入口 `protocol_lib/main.py`。旧 Rust 协议端二进制已删。

## 各层文档

- 载荷层：`payload_layer/README.md`、`payload_layer/docs/`（源码地图 + 攻坚记录）
- 协议层契约：`protocol_layer/contracts/`（动作映射、接口目录、请求表、schema）

## 运行链路

```
机器人 → OneBot共用层(:3000) → 协议端.处理动作 → 动作转发(:3031) → Python动作库
       → 原语(:3020) → Python协议原语 → 载荷层(artifacts/*.so 注入 QQ) → hook QQ 发包/收包
```

诊断：`/tmp/qqhook-rs.log`（载荷层）、`/tmp/imgcap/`（收发包 dump）、运行时 socket `/run/user/1000/qqprobe-<uin>/`。
