# Agent Registry 架构设计方案

## 1. 架构概述

Agent Registry 是 Multi-Agent 协作系统中的核心注册与发现组件，负责管理 Agent 的生命周期、能力注册、Topic 分配以及 Agent 间通信拓扑的建立。

### 1.1 混合架构设计 (MQ Core + REST Bridge)

系统采用 **"核心基于 MQ + 外围暴露 REST 桥接"** 的混合架构，以兼顾高性能通信与异构接入需求：

-   **MQ Core Engine (核心原生)**: 核心逻辑基于消息队列（首选 NATS JetStream），负责 Topic 分配、组播调度、事件广播等。
-   **REST API Gateway (适配接入)**: 通过 FastAPI 提供桥接，将 HTTP 请求翻译为 MQ 消息，支持 MCP Server 和传统 HTTP Agent 接入。

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Agent Registry                                   │
│                                                                         │
│  ┌─────────────────────┐         ┌──────────────────────────────────┐  │
│  │   REST API Gateway   │         │        MQ Core Engine            │  │
│  │   (FastAPI)          │────────▶│   (NATS JetStream 原生支持)       │  │
│  │                      │ 翻译转发 │                                  │  │
│  │  /api/v1/agents/*    │◀────────│   registry.agent.*               │  │
│  └──────────┬───────────┘         └──────────────┬───────────────────┘  │
│             │                                    │                       │
│             │ Webhook 推送                        │ MQ Pub/Sub            │
│             ▼                                    ▼                       │
│  ┌─────────────────────┐         ┌──────────────────────────────────┐  │
│  │  HTTP Agent/MCP      │         │  MQ-Native Agent                 │  │
│  │  (适配模式)           │         │  (原生模式)                       │  │
│  └─────────────────────┘         └──────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Multi-Agent 协作架构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                                                                             │
│  ┌─ 会话 A ───────────────────────────────────────────────────────────┐     │
│  │                                                                     │     │
│  │   ┌──────────────┐    ┌──────────────┐                             │     │
│  │   │ Agent Worker  │    │ Agent Worker  │◄────────── 任务结果 ──┐    │     │
│  │   └──────────────┘    └──────────────┘                        │    │     │
│  │          │                    │                                │    │     │
│  │          └────────┬───────────┘                                │    │     │
│  │                   │                                            │    │     │
│  │          ┌────────▼────────┐         发布任务                  │    │     │
│  │     1    │  Agent调度器     │─────────────────────┐            │    │     │
│  │  ┌───── │  (Scheduler)     │                     │         6  │    │     │
│  │  │      └─────────────────┘                     │            │    │     │
│  │  │                                              │            │    │     │
│  └──│──────────────────────────────────────────────│────────────│────┘     │
│     │                                              │            │          │
│     │ A2A注册                                      │            │          │
│     │                                              ▼            │          │
│     │                                    ┌─────────────────────────┐       │
│     ▼                                    │                         │       │
│  ┌─────────────────┐                    │   NATS / Rabbit MQ      │       │
│  │                  │                    │                         │       │
│  │  Agent Registry  │                    └─────────────────────────┘       │
│  │                  │                              │            ▲          │
│  └─────────────────┘                              │            │          │
│     ▲                                              │            │          │
│     │                                              │            │          │
│  ┌──│──────────────────────────────────────────────│────────────│────┐     │
│  │  │                                              │            │    │     │
│  │  │      ┌─────────────────┐         侦听任务    │         5  │    │     │
│  │  │ 1    │  Agent调度器     │◄────────────────────┘   任务结果 │    │     │
│  │  └───── │  (Scheduler)     │                                  │    │     │
│  │         └────────┬────────┘                                  │    │     │
│  └─ 会话 B ───────────────────────────────────────────────────────────┘     │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

**交互流程说明：**

1.  **A2A 注册**: Agent 调度器向 Registry 发起注册，提交 Agent Card（身份、能力、状态）。
2.  **发布任务**: 发起方调度器通过 MQ 将任务消息发布到目标 Topic。
3.  **侦听任务**: 接收方调度器持续侦听分配的 Topic。
4.  **内部调度**: 接收方调度器将任务分配给具体的 Agent Worker。
5.  **结果上报**: 执行完毕后，将结果发送回 MQ。
6.  **结果接收**: 发起方从 MQ 获取执行结果。

---

## 2. 核心流程设计

### 2.1 Registry 启动流程

```mermaid
sequenceDiagram
    participant Registry as Agent Registry
    participant Config as 配置文件
    participant MQ as NATS JetStream
    participant Agent as Agent调度器

    Registry->>Config: 1. 读取MQ配置
    Config-->>Registry: 返回连接参数
    Registry->>MQ: 2. 连接MQ并侦听注册Topic (registry.agent.register)
    MQ-->>Registry: 连接成功，开始侦听

    Agent->>MQ: 发送注册消息
    MQ->>Registry: 3. 转发注册消息

    alt 注册/更新
        Registry->>Registry: 验证 Agent Card 并更新状态
    end

    Registry->>Registry: 4. 分配Topic (单播/组播/广播)
    Registry->>MQ: 发送注册响应
    MQ->>Agent: 返回分配的Topic列表
```

### 2.2 Agent 注册流程

```mermaid
sequenceDiagram
    participant Agent as Agent调度器
    participant MQ as NATS JetStream
    participant Registry as Agent Registry

    Agent->>Agent: 构建 Agent Card
    Agent->>MQ: 发布注册请求 (registry.agent.register)
    MQ->>Registry: 转发消息

    Registry->>Registry: 计算分组与分配 Topic
    Registry->>MQ: 发送响应到 reply subject
    MQ->>Agent: 返回 Topic 列表

    Agent->>MQ: 订阅单播/组播/广播 Topic
    Note over Agent: 正式加入 A2A 通信网络
```

---

## 3. 通信与 Topic 分配方案

### 3.1 消息 Subject 规范

所有 Registry 相关消息统一使用 `registry.` 前缀：

| Subject | 用途 |
|---------|------|
| `registry.agent.register` | Agent 注册/更新请求 |
| `registry.agent.heartbeat` | Agent 心跳上报 |
| `registry.agent.discover` | 查询 Agent 列表/能力 |
| `registry.agent.event.*` | 系统级事件通知 (online/offline) |

### 3.2 Topic 分配策略

Registry 为每个 Agent 分配三类 Topic：

| Topic 类型 | 命名规则 | 唯一性 | 分配逻辑 |
|-----------|----------|--------|---------|
| **单播 (Unicast)** | `agent.unicast.{agentId}` | 全局唯一 | 与 Agent ID 绑定 |
| **组播 (Multicast)** | `agent.group.{groupId}` | 组内唯一 | 基于 Skill Tags + MAC 地址计算 Hash |
| **广播 (Broadcast)** | `agent.broadcast.all` | 全局固定 | 系统级静态 Topic |

**分组算法示例**:
```python
def compute_group_id(skill_tags: list[str], mac: str) -> str:
    tag_key = ":".join(sorted(skill_tags))
    group_seed = f"{tag_key}@{mac}"
    return f"grp-{hash(group_seed)}"
```

---

## 4. 后续扩展计划

-   **MCP Server 注册**: 支持 MCP 协议的服务端注册与发现。
-   **Skill 级别发现**: 实现对细粒度技能（而非仅 Agent）的注册与调用。
-   **反向代理**: Registry 作为 Proxy 处理 HTTP Agent 的请求转发。
