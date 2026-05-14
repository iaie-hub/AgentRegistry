# Agent Registry 方案设计

> 本文档已拆分为多个模块化子文档，请根据需要查阅对应章节。

## 📖 文档导航

### 系统架构

| 文档 | 说明 |
|------|------|
| [架构设计方案](architecture.md) | 混合架构 (MQ Core + REST Bridge)、Multi-Agent 协作全局架构、技术选型 |

### 协议规范 (`protocol/`)

| 文档 | 说明 |
|------|------|
| [消息命名空间与 Topic 规范](protocol/subjects.md) | Subject 命名规则、Topic 分配策略（单播/组播/广播）、NATS Stream 配置 |
| [MQ 消息定义](protocol/messages.md) | 所有 Registry MQ 消息的完整 Payload 结构定义 |

### Agent 开发手册 (`agent/`)

| 文档 | 说明 |
|------|------|
| [Agent 注册与心跳](agent/registration.md) | Registry 启动流程、Agent Card 数据结构、注册交互时序、心跳机制 |
| [协作场景](agent/collaboration.md) | 通用讨论 (Discussion) 与协作任务 (Cotask) 的流程与消息格式 |

### 注册中心实现 (`registry/`)

| 文档 | 说明 |
|------|------|
| [RESTful API 与 Webhook 代理](registry/api.md) | REST API 接口文档、Webhook Egress 消息代理机制 |
| [Registry 内部实现](registry/internal.md) | MQ 适配器抽象层、内部存储策略、错误处理与容错 |

### 实战指南 (`guide/`)

| 文档 | 说明 |
|------|------|
| [完整交互流程示例](guide/examples.md) | 端到端流程：Agent 注册 → Topic 订阅 → 任务通信 |
| [配置参考](guide/config.md) | Registry 服务端配置与 Agent 客户端配置详解 |

### 演进规划

| 文档 | 说明 |
|------|------|
| [后续扩展规划](roadmap.md) | Phase 2 (MCP Server) / Phase 3 (Skill) 路线图与架构蓝图 |
