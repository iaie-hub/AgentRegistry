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
    cotask_create: registry.cotask.create             # 创建协作任务
    cotask_close: registry.cotask.close               # 关闭协作任务
    cotask_list: registry.cotask.list                 # 查询协作任务列表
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
export PYTHONPATH=src
python -m agent_registry.main
```

### 启动前端 UI

前端采用 Vue 3 + Vite 构建，提供可视化监控面板。

```bash
cd ui
pnpm install
pnpm dev
```

### 集成测试

你可以使用集成测试脚本来验证所有 NATS Topic。该脚本使用与注册中心相同的配置文件连接 NATS，并执行完整的生命周期测试（注册 -> 心跳 -> 发现 -> 协作 -> 注销）。

```bash
# 确保在另一个终端中已启动注册中心后端
export PYTHONPATH=src
python tests/test_nats_topics.py
```

仅测试特定 Topic：
```bash
python tests/test_nats_topics.py register
```

可用于测试特定 Topic 的参数：
- `register`: Agent 注册
- `heartbeat`: 心跳上报
- `discover`: Agent 发现
- `deregister`: Agent 注销
- `discussion_create`: 创建讨论组
- `discussion_list`: 查询讨论组列表
- `discussion_close`: 关闭讨论组
- `cotask_create`: 创建协作任务
- `cotask_list`: 查询协作任务列表
- `cotask_close`: 关闭协作任务


### 模拟 Agent 仿真测试

项目中提供了一个模拟 Agent 脚本，用于仿真完整的生命周期和 A2A (Agent-to-Agent) 通信流程。该脚本会自动完成注册、提取分配的 Topic、侦听消息并持续上报心跳。

1. **启动模拟 Agent**:
   ```bash
   export PYTHONPATH=src
   python tests/mock_agent.py
   ```
   *启动后，Agent 会打印其被分配的单播 (Unicast)、组播 (Multicast) 和广播 (Broadcast) Topic 并进入侦听状态。*

2. **发送测试消息**:
   使用辅助脚本向 Agent 侦听的 Topic 发送消息：
   ```bash
   # 向全局广播 Topic 发送消息
   python tests/send_test_msg.py a2a.agent.broadcast.all "全员广播通知测试"

   # 向特定单播 Topic 发送私有消息（替换为 mock_agent.py 打印出的具体 ID）
   python tests/send_test_msg.py a2a.agent.unicast.mock-agent-xxxxx "私有指令测试"
   ```


## 📄 相关文档

更多详细设计请参考：
- [架构设计方案](doc/architecture.md) — 系统架构总览
- [文档导航](doc/registry.md) — 完整文档索引
- **协议规范**: [命名空间与 Topic](doc/protocol/subjects.md) · [MQ 消息定义](doc/protocol/messages.md)
- **Agent 开发**: [注册与心跳](doc/agent/registration.md) · [协作场景](doc/agent/collaboration.md)
- **注册中心**: [REST API 与 Webhook](doc/registry/api.md) · [内部实现](doc/registry/internal.md)
- **实战指南**: [完整示例](doc/guide/examples.md) · [配置参考](doc/guide/config.md)
- [演进规划](doc/roadmap.md)

## 🤝 贡献指南

在提交 Pull Request 之前，请先阅读我们的贡献指南。

## 📜 许可证

本项目采用 MIT 许可证。
