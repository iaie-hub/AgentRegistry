# Agent Registry (智能体注册中心)

Agent Registry 是 Multi-Agent 协作系统中的核心注册与发现组件，负责管理 Agent 的生命周期、能力注册、Topic 分配以及 Agent 间通信拓扑的建立。

## 🚀 概述

系统采用 **"核心基于 MQ + 外围暴露 REST 桥接"** 的混合架构。消息队列 (MQ) 是高性能 Agent 通信的一等公民，同时通过 RESTful API 网关解决异构接入问题（如 MCP Server、基于 HTTP 的存量 Agent）。

### 核心特性

- **Agent 生命周期管理**: 支持注册、心跳上报以及主动/被动下线。
- **动态 Topic 分配**:
  - **单播 (Unicast)**: 与 Agent 一一绑定的私有通信频道。
  - **组播 (Multicast)**: 基于能力的动态分组，实现任务分发与负载均衡。
  - **广播 (Broadcast)**: 全局系统通知与事件发布。
- **基于能力的自动分组**: 根据 Agent Card 中的技能标签 (Skills) 和物理标识 (MAC) 自动计算分组。
- **混合架构设计**: 原生支持 NATS JetStream，并提供 FastAPI 桥接以兼容 RESTful 调用。
- **可扩展性**: 方案预留了对 MCP Server 和独立 Skill 注册发现的支持。

## 🏗 系统架构

```mermaid
graph TD
    subgraph "Agent Registry"
        Bridge[REST API Gateway / FastAPI]
        Core[MQ Core Engine / NATS]
        Storage[(注册数据存储)]
    end

    AgentMQ[MQ 原生 Agent] <--> Core
    AgentHTTP[HTTP Agent / MCP] <--> Bridge
    Bridge -- 协议转换 --> Core
    Core <--> Storage
```

### 技术选型

| 维度 | 选择 | 理由 |
|------|------|------|
| **编程语言** | Python 3.11+ | 统一 AI/LLM 生态；开发效率高。 |
| **异步框架** | asyncio | 纯异步架构，轻松支撑万级 Agent 并发。 |
| **数据校验** | Pydantic v2 | Agent Card 元数据的强类型校验。 |
| **消息中间件**| NATS JetStream | 原生 asyncio 支持，内置持久化存储。 |
| **HTTP 框架** | FastAPI | 现代、快速，适合作为协议转换网关。 |

## 📡 消息协议规范

所有 Registry 相关消息统一使用 `registry.` 前缀：

- `registry.agent.register`: Agent 注册与更新请求。
- `registry.agent.heartbeat`: Agent 心跳上报。
- `registry.agent.discover`: 查询已注册的 Agent 或能力。
- `registry.agent.event.*`: Agent 上下线等全局事件广播。

## 🛠 快速上手

### 环境要求

- Python 3.11 或更高版本
- Node.js 18 或更高版本 (推荐使用 pnpm)
- NATS Server (需开启 JetStream)

### 安装依赖

```bash
# 安装后端依赖
pip install -e .
```

### 配置文件

根据 `config/registry.yaml` 示例配置 MQ 连接：

```yaml
mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: ${NATS_TOKEN}          # NATS Token 认证（通过环境变量注入）
  stream:
    name: AGENT_REGISTRY
    subjects:
      - "registry.>"
      - "a2a.>"
    retention: limits
    max_age: 86400                 # 24h (秒)
    durable_name: registry-consumer  # Durable Consumer 名称，启用增量消费
```

#### NATS Token 认证

通过 `mq.credentials.token` 配置 NATS 连接的 Token 认证。支持 `${VAR_NAME}` 环境变量替换语法，推荐通过环境变量注入敏感信息：

```bash
export NATS_TOKEN=your-secret-token
```

也支持 user/password 认证方式：

```yaml
mq:
  credentials:
    user: admin
    password: ${NATS_PASSWORD}
```

#### Durable Name（增量消费）

`durable_name` 用于配置 NATS JetStream 的 Durable Consumer 名称。设置后，Registry 的所有订阅将使用持久化消费者，实现增量消费：

- **已配置**: 服务重启后从上次确认 (ack) 的消息位置继续消费，不会丢失或重复处理消息。
- **未配置 (null)**: 使用轻量级 Core NATS 订阅，仅接收订阅建立后的新消息（无持久化）。

```yaml
# 启用增量消费
mq:
  stream:
    durable_name: registry-consumer

# 禁用增量消费（默认行为）
mq:
  stream:
    durable_name: null
```

#### Topics（消息 Subject 配置）

所有 MQ Subject 名称均可通过 `registry.topics` 配置自定义，方便在多环境部署或与其他系统共享 NATS 时避免命名冲突：

```yaml
registry:
  topics:
    agent_register: registry.agent.register       # Agent 注册请求
    agent_heartbeat: registry.agent.heartbeat     # Agent 心跳上报
    agent_deregister: registry.agent.deregister   # Agent 注销请求
    agent_discover: registry.agent.discover       # Agent 发现查询
    agent_event_online: registry.agent.event.online   # Agent 上线事件广播
    agent_event_offline: registry.agent.event.offline # Agent 离线事件广播
    discussion_create: registry.discussion.create     # 创建讨论组
    discussion_close: registry.discussion.close       # 关闭讨论组
    discussion_list: registry.discussion.list         # 查询讨论组列表
    cowork_create: registry.cowork.create             # 创建协作任务
    cowork_close: registry.cowork.close               # 关闭协作任务
    cowork_list: registry.cowork.list                 # 查询协作任务列表
```

如不配置 `topics` 段，所有 Subject 使用上述默认值。可按需修改部分字段，例如添加环境前缀：

```yaml
registry:
  topics:
    agent_register: prod.registry.agent.register
    agent_heartbeat: prod.registry.agent.heartbeat
```

### 启动后端服务

确保 NATS Server 已启动，然后运行注册中心服务：

```bash
PYTHONPATH=src python -m agent_registry.main
```

### 启动前端 UI

前端采用 Vue 3 + Vite 构建，提供可视化监控面板。

```bash
cd ui
pnpm install
pnpm dev
```

### 集成测试

使用 `tests/test_nats_topics.py` 验证所有 NATS Topic。脚本读取与注册中心相同的 `config/registry.yaml`，支持全套自动化测试和单项交互式测试两种模式。

#### 全套测试

完整走一遍生命周期：注册 → 发现 → 讨论组 → 协作任务 → 注销。

```bash
# 确保注册中心后端已在另一个终端启动
PYTHONPATH=src python tests/test_nats_topics.py
```

#### 单项测试

```bash
# 指定 Agent ID（可选，默认自动生成）
PYTHONPATH=src python tests/test_nats_topics.py <测试名> [--id <agent_id>] [--target <id>] [--message "..."] [--topic-name "..."] [--task-name "..."] [--description "..."] [--tags "..."] [--skills "..."] [--priority "..."]
```

**Agent 管理**

| 命令 | 说明 |
|------|------|
| `register` | 注册 Agent，订阅所有分配 Topic 并侦听消息，每 60 s 发送心跳；Ctrl+C 退出时自动注销 |
| `discover` | 按技能标签查询已注册 Agent |
| `deregister` | 注销 Agent |

**讨论组**

| 命令 | 参数 | 说明 |
|------|------|------|
| `discussion_create` | — | 创建讨论组，自动加入并侦听消息；Ctrl+C 退出时关闭讨论组 |
| `discussion_join` | `--target <discussion_id>` | 加入指定讨论组并持续侦听消息 |
| `discussion_send` | `--target <discussion_id>` `--message "..."` | 向指定讨论组发送一条测试消息 |
| `discussion_close` | `--target <discussion_id>` | 关闭指定讨论组（省略 `--target` 则先创建再关闭） |
| `discussion_list` | — | 查询所有活跃讨论组 |
| `discussion_get` | `--target <discussion_id>` | 查询指定讨论组详情 |

**协作任务**

| 命令 | 参数 | 说明 |
|------|------|------|
| `cowork_create` | — | 创建协作任务，自动加入并侦听消息；Ctrl+C 退出时关闭任务 |
| `cowork_join` | `--target <task_id>` | 加入指定协作任务并持续侦听消息 |
| `cowork_send` | `--target <task_id>` `--message "..."` | 向指定协作任务发送一条测试消息 |
| `cowork_close` | `--target <task_id>` | 关闭指定协作任务（省略 `--target` 则先创建再关闭） |
| `cowork_list` | — | 查询所有活跃协作任务 |
| `cowork_get` | `--target <task_id>` | 查询指定协作任务详情 |

#### 典型使用示例

```bash
# 注册并持续侦听（Ctrl+C 自动注销）
PYTHONPATH=src python tests/test_nats_topics.py register --id my-agent-001

# 创建讨论组，自动加入侦听（Ctrl+C 自动关闭）
PYTHONPATH=src python tests/test_nats_topics.py discussion_create

# 创建自定义内容的讨论组
PYTHONPATH=src python tests/test_nats_topics.py discussion_create --topic-name "大模型部署" --description "讨论大模型私有化部署方案" --tags "llm,deploy"

# 在另一个终端加入同一讨论组
PYTHONPATH=src python tests/test_nats_topics.py discussion_join --target disc-a1b2c3d4

# 向讨论组发送消息
PYTHONPATH=src python tests/test_nats_topics.py discussion_send --target disc-a1b2c3d4 --message "蓝绿部署方案如何？"

# 关闭指定讨论组
PYTHONPATH=src python tests/test_nats_topics.py discussion_close --target disc-a1b2c3d4

# 创建协作任务，自动加入侦听（Ctrl+C 自动关闭）
PYTHONPATH=src python tests/test_nats_topics.py cowork_create

# 创建自定义内容的协作任务
PYTHONPATH=src python tests/test_nats_topics.py cowork_create --task-name "GPU 节点扩容" --description "需要协作扩容两个GPU节点并部署基础环境" --skills "vm,gpu,network" --priority "high"

# 加入已有协作任务
PYTHONPATH=src python tests/test_nats_topics.py cowork_join --target task-e5f6a7b8

# 向协作任务发送消息
PYTHONPATH=src python tests/test_nats_topics.py cowork_send --target task-e5f6a7b8 --message "VM 已创建完成"

# 关闭指定协作任务
PYTHONPATH=src python tests/test_nats_topics.py cowork_close --target task-e5f6a7b8
```

#### 广播消息发送与监听测试

项目还提供了专门的脚本，用于监听 NATS 上的广播消息并模拟发送广播，便于开发调试和实时观测系统的消息拓扑。

##### 1. 广播消息监听器 (`tests/test_listen_broadcast.py`)

监听器默认会读取 `config/registry.yaml` 配置文件中的 NATS 连接信息和默认广播 Topic，支持以极其精美的 ANSI 彩色终端卡片形式实时输出接收到的消息。

* **功能特色**：
  * 支持自定义监听主题，且完美支持 NATS 通配符（如 `*` 匹配单级，`>` 匹配多级）。
  * 自动解析并格式化 JSON 载荷（Pretty-print JSON）。
  * 智能检测消息头信息并高亮提取 `Source`、`Action`、`Msg ID` 等信封字段。

* **使用示例**：
  ```bash
  # 使用默认配置监听广播主题 (包含 a2a.agent.broadcast.all 及上下线通知事件)
  PYTHONPATH=src python tests/test_listen_broadcast.py

  # 监听自定义的主题 (例如监听 registry 前缀的所有消息以及 a2a 广播)
  PYTHONPATH=src python tests/test_listen_broadcast.py --subjects "registry.>,a2a.agent.broadcast.all"

  # 显式指定 NATS 地址与 Token 证书
  PYTHONPATH=src python tests/test_listen_broadcast.py --url nats://127.0.0.1:4222 --token "your-secret-token"
  ```

##### 2. 测试消息发送器 (`tests/send_test_msg.py`)

这是一个轻量级消息发布工具，可以往指定的 NATS Subject 发送任意测试消息。用于和监听器配合，模拟其他 Agent 广播或系统事件。

* **使用示例**：
  ```bash
  # 向默认主题 a2a.agent.broadcast.all 发送默认消息 "Hello from the outside!"
  python tests/send_test_msg.py

  # 自定义发送的主题和消息内容
  python tests/send_test_msg.py a2a.agent.broadcast.all "大家好，这是一条自定义广播消息！"

  # 模拟发送一个 JSON 格式的 Agent 上线事件
  python tests/send_test_msg.py registry.agent.event.online '{"source": "test-agent-001", "action": "online", "message_id": "msg_998877"}'
  ```

* **联合调试示例**：
  1. 在**终端 1** 中启动监听器：
     ```bash
     PYTHONPATH=src python tests/test_listen_broadcast.py --subjects "a2a.agent.broadcast.all,registry.agent.event.online"
     ```
  2. 在**终端 2** 中发送测试广播消息：
     ```bash
     python tests/send_test_msg.py a2a.agent.broadcast.all "Hello Agent Registry!"
     ```
  3. 此时在**终端 1** 中，你将看到如下精美高亮的接收输出：
     ```text
     ╔══════════════════════════════════════════════════════════════════════════════╗
     ║  📢  BROADCAST MESSAGE RECEIVED
     ╚══════════════════════════════════════════════════════════════════════════════╝
     Subject:   a2a.agent.broadcast.all
     Time:      2026-05-18 15:35:10
     Source:    test-sender
     Action:    Unknown
     Msg ID:    N/A
     ────────────────────────────────────────────────────────────────────────────────
     {
       "source": "test-sender",
       "content": "Hello Agent Registry!"
     }
     ════════════════════════════════════════════════════════════════════════════════
     ```


## 📄 相关文档

更多详细设计请参考：
- [架构设计方案](doc/architecture.md) — 系统架构总览
- [文档导航](doc/registry.md) — 完整文档索引
- **协议规范**: [命名空间与 Topic](doc/protocol/subjects.md)
- **Agent 开发**: [注册与心跳](doc/agent/registration.md) · [协作场景](doc/agent/collaboration.md)
- **注册中心**: [REST API 与 Webhook](doc/registry/api_http.md) · [MQ API](doc/registry/api_mq.md) · [内部实现](doc/registry/internal.md)
- **实战指南**: [完整示例](doc/guide/examples.md) · [配置参考](doc/guide/config.md)
- [演进规划](doc/roadmap.md)

## 🤝 贡献指南

在提交 Pull Request 之前，请先阅读我们的贡献指南。

## 📜 许可证

本项目采用 MIT 许可证。
