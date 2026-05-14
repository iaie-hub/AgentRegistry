# 后续扩展规划

Agent Registry 当前阶段聚焦于 Agent 注册与发现（A2A），后续将逐步扩展为统一的服务注册中心，支持 MCP Server 和 Skill 的注册发现与反向代理。

## 1. 扩展路线图

```
Phase 1 (当前)          Phase 2                    Phase 3
┌──────────────┐      ┌──────────────────┐      ┌──────────────────────┐
│ Agent 注册    │      │ MCP Server 注册   │      │ Skill 注册            │
│ Agent 发现    │ ──→  │ MCP Server 发现   │ ──→  │ Skill 发现            │
│ Agent 心跳    │      │ MCP 反向代理      │      │ Skill 反向代理        │
│ Topic 分配    │      │ Tool Schema 缓存  │      │ Skill 编排            │
└──────────────┘      └──────────────────┘      └──────────────────────┘
```

## 2. Phase 2: MCP Server 注册与反向代理

**目标**: Agent 无需直接连接 MCP Server，通过 Registry 发现并代理调用 MCP Tool。

**MCP Server Card 数据结构**:

```python
class MCPToolSchema(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]

class MCPServerCard(BaseModel):
    server_id: str
    name: str
    version: str
    transport: Literal["stdio", "sse", "streamable-http"]
    endpoint: Optional[str] = None
    command: Optional[str] = None
    tools: list[MCPToolSchema] = []
    status: Literal["online", "offline"] = "online"
```

**反向代理流程**:

```mermaid
sequenceDiagram
    participant Agent as Agent
    participant Registry as Registry (Proxy)
    participant MCP as MCP Server

    Agent->>Registry: registry.mcp.discover (查询具备某Tool的MCP Server)
    Registry-->>Agent: 返回匹配的 MCP Server 列表

    Agent->>Registry: registry.mcp.invoke { server_id, tool_name, arguments }
    Registry->>MCP: 转发 Tool 调用请求
    MCP-->>Registry: 返回 Tool 执行结果
    Registry-->>Agent: 返回结果
```

## 3. Phase 3: Skill 注册与反向代理

**目标**: 将可复用的能力（Skill）从具体 Agent 中解耦，实现 Skill 的独立注册、发现和按需调用。

**Skill Card 数据结构**:

```python
class SkillParameter(BaseModel):
    name: str
    type: str
    description: str
    required: bool = True

class SkillCard(BaseModel):
    skill_id: str
    name: str
    version: str
    description: str
    provider_id: str
    parameters: list[SkillParameter] = []
    tags: list[str] = []
    status: Literal["available", "unavailable"] = "available"
```

**Skill 反向代理流程**:

```mermaid
sequenceDiagram
    participant Agent as Agent (调用方)
    participant Registry as Registry (Proxy)
    participant Provider as Skill Provider

    Agent->>Registry: registry.skill.discover { tags: ["vm", "create"] }
    Registry-->>Agent: 返回匹配的 Skill 列表

    Agent->>Registry: registry.skill.invoke { skill_id, parameters }
    Registry->>Provider: 路由到 Skill Provider 执行
    Provider-->>Registry: 返回执行结果
    Registry-->>Agent: 返回结果
```

## 4. 统一注册中心架构（最终形态）

```
┌─────────────────────────────────────────────────────────────────┐
│                      Agent Registry                              │
├─────────────────────────────────────────────────────────────────┤
│                  REST API Gateway Bridge                          │
│          (FastAPI: /api/v1/agents, /mcp, /skills)               │
├─────────────────────────────────────────────────────────────────┤
│                  Webhook Egress (HTTP → MQ 代理)                 │
├─────────────────┬──────────────────┬────────────────────────────┤
│  Agent Store     │  MCP Store        │  Skill Store               │
│  ─────────────  │  ──────────────   │  ────────────────          │
│  • Agent Card   │  • MCP Server Card│  • Skill Card              │
│  • Topic 分配   │  • Tool Schema    │  • Provider 映射           │
│  • 分组索引     │  • 健康状态       │  • 调用统计               │
│  • 心跳管理     │  • 反向代理路由   │  • 反向代理路由           │
├─────────────────┴──────────────────┴────────────────────────────┤
│                    MQ Adapter Layer                               │
│              (NATS / RabbitMQ / Kafka)                           │
├─────────────────────────────────────────────────────────────────┤
│                    Storage Layer                                  │
│         (Memory / NATS KV / Redis / etcd)                       │
└─────────────────────────────────────────────────────────────────┘
```

## 5. 消息命名空间完整规划

| 命名空间 | 阶段 | 覆盖的 Subject |
|----------|------|----------------|
| `registry.agent.*` | Phase 1 ✅ | register, heartbeat, deregister, discover, event.* |
| `registry.discussion.*` | Phase 1 ✅ | create, close, list |
| `registry.cotask.*` | Phase 1 ✅ | create, close, list |
| `registry.mcp.*` | Phase 2 🔲 | register, heartbeat, deregister, discover, invoke |
| `registry.skill.*` | Phase 3 🔲 | register, heartbeat, deregister, discover, invoke |
| `a2a.agent.unicast.*` | Phase 1 ✅ | Agent 单播通信 |
| `a2a.agent.group.*` | Phase 1 ✅ | Agent 组播通信 |
| `a2a.agent.broadcast.*` | Phase 1 ✅ | Agent 广播通信 |
| `a2a.discussion.*` | Phase 1 ✅ | 通用讨论组内消息交换 |
| `a2a.cotask.*` | Phase 1 ✅ | 协作任务组内消息交换 |
