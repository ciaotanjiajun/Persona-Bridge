# 连接 | Persona-Bridge

> 给 AI 机器人接平台的**接入层**「桥 | 协议端」：把一个号接上，统一翻成 **OneBot** 递给对端。
> 平台和协议版本都只是这一侧的适配问题 | 接新平台不动对端，换协议版本也不动对端。
>
> **AI 制作的项目**：代码与文档由 AI 编程助手开发维护，用户定方向、验收、改底线。

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Rust](https://img.shields.io/badge/Rust-%E8%BD%BD%E8%8D%B7%E5%B1%82%20%C2%B7%20%E5%8D%8F%E8%AE%AE%E5%8E%9F%E8%AF%AD-000000?logo=rust)
![Platform](https://img.shields.io/badge/Platform-Linux%20x64-FCC624?logo=linux&logoColor=black)
![OneBot](https://img.shields.io/badge/OneBot-12%20%7C%2011-blue)
![UI](https://img.shields.io/badge/UI-Flutter%20Web%20%C2%B7%20Material%203-02569B?logo=flutter)
![License](https://img.shields.io/badge/License-GPL--3.0-blue)

---

> [!IMPORTANT]
>
> ### 用途与边界声明
>
> 1. **只接你自己的号**：本项目**不提供、不托管任何账号**；它复用你本机客户端的登录态，请只在自己有权限的账号上使用。
> 2. **不做机器人逻辑**：这一侧只负责收发与协议翻译 | 怎么说话是对端「任意 OneBot 机器人」的事。它不认识「人格」这个词。
> 3. **不中转数据**：事件只往你配置的投递地址 POST，不经过任何第三方服务器。
> 4. **一个号一个目录**：端口、令牌、登录态各自独立；账号数据全在 `.gitignore` 里，仓库里没有任何 cookie | token。

---

## 目录

- [连接 | Persona-Bridge](#连接--persona-bridge)
  - [这是什么](#这是什么)
  - [特性概览](#特性概览)
  - [支持的平台](#支持的平台)
  - [能力矩阵](#能力矩阵)
  - [架构](#架构)
  - [OneBot 12](#onebot-12)
  - [安装与运行](#安装与运行)
  - [环境要求](#环境要求)
  - [常用命令](#常用命令)
  - [配置在哪](#配置在哪)
  - [目录结构](#目录结构)
  - [已知限制](#已知限制)
  - [参考了什么](#参考了什么)
  - [免责声明](#免责声明)
  - [开源许可](#开源许可)

---

## 这是什么

一个给 AI 机器人接平台的接入层，只干一件事：**把某个号接上，然后吐 OneBot**。协议默认 12，向下兼容 11，两代的调用都能接。

- **QQ 协议层**「`source/QQ/protocol_layer/`」 | 拆两半：**协议原语**「Rust `source_layer/`：字段→字节、字节→树解包、构造 Oidb、发包」+ **动作库**「Python `actions/`：拼包 `造.py`、解包取值 `解树.py`、219 个动作业务」
- **QQ 载荷层**「`source/QQ/payload_layer/`」 | **Rust 编译物**「`libqq_payload*.so`」，`ptrace + dlopen` 注入客户端进程，挂钩收发包入口，40 字节 QHP1 帧走本地 socket「参照 SnowNative」
- **QQ 宿主层**「`source/QQ/host_layer/`」 | 注入器、本机绑定、环境自建
- **哔哩哔哩**「`source/哔哩哔哩/protocol_layer/`」 | 纯 HTTP 轮询私信「Python」，同样吐 OneBot，不用注入
- **抖音**「`source/抖音/protocol_layer/`」 | 收是 HTTP 轮询私信，发走无头浏览器点抖音自己的前端「Python」，同样吐 OneBot
- **OneBot 共用层**「`source/OneBot/`」 | **Rust**：HTTP + token 鉴权 + action 路由 + 12 翻译 + 事件投递；Python 侧留 `服务端.py` 与 `动作worker.py`
- **控制台**「`source/console/`」 | 连接控制台 `:8000`：`client/` 是 Flutter Web，`server/` 是 API 与鉴权

---

## 特性概览

- **一套协议壳，三种平台**：QQ「注入」、哔哩哔哩「轮询」、抖音「轮询 + 浏览器桥」都以同一套 OneBot 12 出口对外。
- **12 动作双栈 + 事件按开关**：12 的动作名由 `v12.py` 翻成 11 执行、结果翻回 12 形状；11 的动作原样直通。事件默认 12 格式，对端只认老格式时一个开关回落。
- **多账号**：一个号一个目录，端口与令牌各自独立；一个号一个 systemd 实例。
- **分层的唯一判据**：固定 | 必须编译 = Rust，扩展 | 常变 = Python。一个东西定好语言就不再翻。
- **跨层目录关系只写一处**：`source/OneBot/layer_path.py`，其他文件不许拼路径。
- **认账号不靠猜**：`login.db` 的 `login_table` + 账号目录名 `md5(md5(uid)+"nt_kernel")` 与 `/proc/<pid>/fd` 对得上，才认定这个 pid 是这个号。
- **连接控制台**：看状态、管账号、翻聊天记录、看日志、重启服务，全中文 Material 3。

---

## 支持的平台

| 平台 | 单元前缀 | 接法 | 需不需要注入 | 消息 | 账号单位 |
| :--- | :---: | :--- | :---: | :--- | :--- |
| **QQ** | `persona-bridge-qq` | 注入本机客户端，复用其登录态 | ✅ 需要 | 群聊 \| 私聊 \| 通知 \| 请求 | 一个 QQ 号一个实例 |
| **哔哩哔哩** | `persona-bridge-bili` | 纯 HTTP 轮询私信 | ❌ 不需要 | 私信 | 一个 uid 一个实例 |
| **抖音** | `persona-bridge-dy` | 收：HTTP 轮询；发：无头浏览器点前端 | ✅ 需要「登录一次扫码」 | 私信 \| 群 \| 评论 | 一个 uid 一个实例 |

> 平台名全项目只用中文全称 `QQ` / `哔哩哔哩` / `抖音`：源码目录、账号目录、接口参数、命令行参数都是它本身，英文只用于 pid 文件名用的单元前缀。
>
> 抖音登录用 `source/抖音/protocol_layer/protocol_lib/qr_login.py` 开有头 Chromium「固定 `浏览器资料/`，登录态正本」，人扫码后从 CDP 读登录态写回 `账号信息.yaml` 并验活。

---

## 能力矩阵

按**代码里真有的动作**罗列「219 个动作的业务面」，不是设想：

| 能力面 | QQ | 哔哩哔哩 | 抖音 |
| :--- | :---: | :---: | :---: |
| 文字 / @ / 引用 | ✅ | ✅「纯文字」 | ✅「纯文字」 |
| 图片 | ✅ | ✅ | ❌「只能发文字」 |
| 语音 | ✅「收取/转写；record 发送已实现，待实机验收」 | — | — |
| 视频 / 文件 / 闪传 | ✅「含 QQ 闪传直发，群/私聊」 | — | — |
| 合并转发 | ✅ | — | — |
| 撤回 | ✅ | ✅ | — |
| 拉历史消息 | ✅ | ✅ | ✅「会话与最近消息」 |
| 「正在输入」 | ✅ | ✅ | — |
| 戳一戳 | ✅ | — | — |
| 好友 \| 群列表 | ✅ | ✅「好友与互关」 | ✅「会话 \| 好友 \| 群」 |
| 群成员 \| 群公告 \| 群文件 | ✅ | — | — |
| 群管「踢人 \| 禁言 \| 管理员 \| 名片 \| 头衔」 | ✅ | — | — |
| 好友申请 \| 加群申请审批 | ✅ | — | — |
| 空间 \| 动态 | ✅「说说含配图、点赞、评论、拉动态」 | ✅「动态、评论、删除」 | ❌ |
| 视频点赞 \| 投币 \| 三连 \| 分享 | — | ✅ | — |
| 弹幕「拉 \| 发 \| 撤」 | — | ✅ | — |
| 标已读 \| 置顶 \| 免打扰 | ✅ | ✅ | — |

> 「—」= 平台本身没有这个接口；「❌」= 有接口但这一侧暂未接「抖音网页端没有可用的 HTTP 发送口」。

---

## 架构

**分层判据「2026-12-12」：固定 | 必须编译 = Rust，扩展 | 常变 = Python。** 语言只四样：Python | Rust | HTML | Dart「+ 第三方 C 依赖如 SILK 语音库，标 vendored」。

```
        你的 QQ（客户端，自己登录，不归这个项目管）
              │  ptrace + dlopen
              ▼
    ┌──────────────────────────┐
    │ 载荷层  libqq_payload.so  │  Rust 编译物：挂钩收包 / 发包入口（固定·编译）
    └──────────┬───────────────┘   本地 unix socket，QHP1 帧（40 字节头）
               │  control（下发） / recv（上行）
               ▼
    ┌──────────────────────────┐
    │ QQ 协议原语（Rust）         │  字段→字节 · 字节→树（解包）· 构造 Oidb · 发包
    └──────────┬───────────────┘
               │  原语调用（:3020）
               ▼
    ┌──────────────────────────┐
    │ QQ 动作库（Python）         │  拼包（造.py）· 解包取值（解树.py）· 动作业务
    └──────────┬───────────────┘
               │  动作转发（:3031）
               ▼        ┌─────────────────────────┐
    ┌──────────────────┐ │ 哔哩哔哩 / 抖音 协议层（Python）│← 平台规则总变，纯 HTTP / 浏览器桥
    │ OneBot 共用层     │←┤                            │
    │ （Rust·编译）     │ └─────────────────────────┘
    │ HTTP·token·路由  │
    │ 12 翻译·事件投递  │
    └──────────┬───────┘
               │  OneBot 12（兼容 11）：HTTP action（:3000）+ 事件 POST
               ▼
        对端（任意 OneBot 机器人，:8080/onebot）
```

| 层 | 语言 | 判据 |
| :--- | :--- | :--- |
| QQ 载荷层 \| OneBot 共用层 \| QQ 协议原语 | **Rust**「编译一次」 | 固定、必须编译、跟客户端版本 \| 协议格式绑定 |
| QQ 动作库 \| 解析 \| 拼包 \| B站抖音协议 | **Python**「改完重启生效」 | 扩展、常变、好加好改 |

**为什么解析 | 拼包在 Python**：Rust 只出「字段→字节」和「字节→字段树」两种原语，怎么拼、怎么取值是常变的业务。

**为什么 OneBot 不在 QQ 底下**：OneBot 是「对机器人」的协议，不是「对 QQ」的。QQ 的 `serviceCmd`、protobuf 字段号，OneBot 一个都不认识；换成别的平台，这一侧一个字都不用改。

---

## OneBot 12

**协议是 OneBot 12，向下兼容 11。** 翻译全在 `source/OneBot/v12.py`，不含 QQ 知识。

- **动作**：`/get_self_info`、`/send_message`、`/get_supported_actions` 这类 12 的名字，由 `v12.py` 翻成 11 的动作去执行，结果再翻回 12 的形状「ID 全变字符串」。11 的 `send_group_msg`、`get_login_info` 原样直通 | 两代客户端能同时接在同一个端口上。
- **认代**：路径带 `/v12/` 前缀，或请求头 `X-OneBot-Version: 12`，或动作名只有 12 才有 | 命中一条就按 12 处理。
- **事件**：默认 12 格式「段数组 + `self` 对象 + 字符串 ID」。对端只认老格式时，在 `数据/账号/<平台>/<号>/账号信息.yaml` 写 `协议版本: 11` 回落。
- **为什么不双发**：动作是请求，谁发谁选代；事件是推送，接收方只有一套解析 | 同一个 `message` 键不能既是 CQ 串又是段数组。所以是「动作双栈 + 事件按开关」。

---

## 安装与运行

```bash
# 依赖
python3 -m pip install -r requirements.txt

# 1) 起协议端（QQ 需要本机客户端已登录并被注入）
./start.sh                      # 默认起 QQ 协议端（:3000）
./start.sh status               # 看各实例状态
./start.sh QQ <uin>            # 指定账号
./start.sh 哔哩哔哩 <uid>
./start.sh 抖音 <uid>
./stop.sh

# 2) 起连接控制台
python3 source/console/service.py     # http://127.0.0.1:8000
```

注入是单独的步骤「QQ 客户端不归本项目管，你自己打开、自己登录」：

```bash
python3 source/QQ/host_layer/utils/inject.py                    # 看哪些 QQ 在跑、各是哪个号、注入没有
python3 source/QQ/host_layer/utils/inject.py --注入 <pid|uin>   # 挂载荷
```

> Debian 系默认 `ptrace_scope=1`，注入会 `Operation not permitted`。持久化关掉：
> `echo 'kernel.yama.ptrace_scope = 0' | sudo tee /etc/sysctl.d/99-qqhook.conf && sudo sysctl -p`

单元：`persona-bridge-qq`「现役 QQ」、`persona-bridge-bili@<uid>`、`persona-bridge-dy@<uid>`、`persona-bridge-panel`「控制台」。

---

## 环境要求

| 项 | 最低要求 | 推荐 |
| :--- | :--- | :--- |
| **系统** | Linux x64「Debian 系真机验证」 | 与客户端同机 |
| **Python** | 3.12「开发与验证版本」 | 3.12.x |
| **客户端** | QQ「NT，已验证 3.2.35 \| 3.2.36」；抖音要 Chromium「puppeteer 自带」 | 固定版本，升级后重扫锚点 |
| **内核** | `ptrace_scope=0`「注入 attach 用」 | 写进 `/etc/sysctl.d/` |
| **控制台** | 现代浏览器「Flutter Web」 | 同机 `:8000` |

---

## 常用命令

```bash
# 手动起协议端（不走 systemd 时）
python3 source/launcher.py --平台 QQ --账号 <uin>

# 控制台
python3 source/console/service.py

# 前端改了之后重新构建（产物由服务端读盘托管）
cd source/console/client && flutter build web --release

# systemd
systemctl --user restart persona-bridge-qq
systemctl --user restart 'persona-bridge-bili@<uid>'
journalctl --user -u persona-bridge-qq -n 100 --no-pager

# 永久测试（离线，不需要 QQ 在线；全绿打 PASS）
cd source/QQ/protocol_layer/protocol_lib
for t in actions/测试*.py; do python3 "$t" | tail -1; done   # 12 组：空间评论 / 空间配图 / 闪传送 / 私聊文件 / 私聊文件解码 / 图片上传 / 消息索引序号 / 引用段 / 语音段 / 语音发送 / at段 / gotrpc 回包
```

---

## 配置在哪

| 要配什么 | 文件 |
| :--- | :--- |
| 这个号用哪个端口、往哪投递、token | `数据/账号/<平台>/<号>/账号信息.yaml` |
| 推出去的事件回落到 11 | 同一文件的 `协议版本: 11`，不写就是 12 |
| 账号清单「哪个号、哪个目录、运行时」 | `账号索引.yaml`「由 `注入.py` 按目录自动重写」 |
| 控制台显示与账号索引 | `source/console/console_config.yaml`、`账号索引.yaml` |
| 本机地址绑定 | `source/QQ/host_layer/本机绑定.json`「自动生成，不进 Git」 |

**这个仓库里没有任何账号数据**：uin 目录、cookie、token、注入产物、抓包样本全在 `.gitignore` 里。

---

## 目录结构

```
连接/
├── start.sh / stop.sh                协议端启停（systemd --user）
├── 账号索引.yaml                    账号清单（自动生成部分别手改）
├── Dockerfile / docker-compose.yml
├── requirements.txt
├── source/
│   ├── launcher.py                  手动入口（--平台 QQ|哔哩哔哩|抖音 --账号 <号>）
│   ├── QQ/
│   │   ├── protocol_layer/protocol_lib/source_layer/    Rust 协议原语 + 服务引擎
│   │   ├── protocol_layer/protocol_lib/actions/    Python 动作层（造.py · 解树.py · 各动作业务）
│   │   ├── protocol_layer/contracts/           接口目录 · 账号模板
│   │   ├── payload_layer/                  Rust（源码层/）+ artifacts/（.so）
│   │   └── host_layer/                  utils/（注入.py · 锚探针 · 联调台）· 脚本库 · 本机绑定
│   ├── 哔哩哔哩/protocol_layer/             私信 → OneBot（轮询，无注入）
│   ├── 抖音/protocol_layer/                 私信 → OneBot（轮询 + 浏览器桥）
│   ├── OneBot/                      共用层：Rust 骨架 + Python 投递/动作 worker
│   │   ├── 服务端.py                事件 POST 给对端 + OneBot端 基类
│   │   ├── 动作worker.py            B站/抖音动作面挂到 Rust 骨架
│   │   ├── 轮询骨架.py              B站/抖音共用轮询循环（退避 / 风控 / 停机）
│   │   └── 层路径.py                ★ 跨层目录关系只写在这一个文件
│   ├── console/                      连接控制台（:8000）
│   │   ├── client/                  Flutter Web
│   │   └── server/                  API · 鉴权 · 两端状态
│   └── 共享/                        两个控制台共用的小件
├── 数据/（不进 Git）                账号 / 日志 / 运行时
├── docs/                            说明与实测记录
└── README.md
```

---

## 已知限制

- **只在 Linux x64 验证过**。Windows | macOS 停在「控制台能起」，注入那条没做过。
- **注入要权限**：`ptrace_scope` 不改成 0 会在 attach 时被拒。
- **客户端版本会影响锚点**：大版本更新可能让特征码失效，需要重扫「锚点串优先 + 代码特征兜底，两版实测可用」。
- **群成员列表依赖快照**：`运行时/名单快照.json` 没生成就如实回 1404，不会编一份假的。
- **哔哩哔哩是轮询**：延迟等于轮询间隔；请求太密会被限流「-509」，代码里有退避「最高 10 分钟」，别把间隔调到几秒。
- **抖音发消息走无头浏览器**：一条 20~35 秒，收件人靠 `名片.py` 刷出来的名片表，没刷过就认不出人、如实回 1404；同一份浏览器资料同时只能开一个窗口，发送 | 刷名片 | 扫码登录靠文件锁排队。
- **这一侧不做机器人逻辑**：它只负责收发与协议翻译，怎么说话是对端的事。
- QQ **语音发送**：OneBot `record` 段会把 WAV/MP3/OGG/FLAC/AMR 或 SILK 转为腾讯 SILK，走 NTV2 语音上传（私聊 1007 / 群聊 1008），再封装成 `commonElem` 发送；启用前先由 `can_send_record` 检查本机 `pilk` 与 `ffmpeg`。
- QQ 语音接收与转写：语音段、SILK 解码、pttTrans 异步回执仍按原链路处理。

---

## 参考了什么

这一侧的协议知识来自对公开资料与开源实现的学习研究：

- **SnowLuma** | NT 包结构、`serviceCmd` 名字、protobuf 字段号，以及编码函数与收发方式，对着公开产物研究明白。
- **SnowNative** | Rust 重写的载荷层，挂钩与注入思路参考它。
- **NotRainMeow** | `请求表.json` 里的 Oidb 接口名与字段顺序从它的 `index.mjs` 提取。
- **PiliPlus** | 它整个仓库没有 IM WebSocket，据此判断 B 站私信就是纯 HTTP 拉取。
- **OneBot 11 与 12 规范** | 动作名、事件字段、`retcode` 约定都按规范来。

用到的第三方：Python 3 标准库、Rust「载荷 | 共用层 | 协议原语」、Node N-API「载荷桥接」、puppeteer「抖音浏览器桥」、Skype SILK SDK「vendored，语音编解码」、Flutter Web「控制台」、systemd 用户单元「一账号一实例」。

---

## 免责声明

自用的学习与研究项目。这一侧会注入你自己的客户端进程、复用它已经登录的会话，**请只在自己有权限的账号上使用，并遵守所在平台的服务条款**。AI 对端的回复内容由模型生成，与本项目无关。

## 开源许可

GPL-3.0 License | Copyright (c) 2026 Rinagi
