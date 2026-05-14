# RESTful API 与 Webhook 代理

## 1. RESTful API 定义

REST API 作为 Gateway Bridge，将 HTTP 请求翻译为 MQ 消息。所有 API 遵循统一前缀 `/api/v1/`。

### 1.1 API 总览

| 方法 | 路径 | 说明 | 对应 MQ Subject |
|------|------|------|-----------------:|
| POST | `/api/v1/agents/register` | Agent 注册 | `registry.agent.register` |
| POST | `/api/v1/agents/heartbeat` | Agent 心跳 | `registry.agent.heartbeat` |
| POST | `/api/v1/agents/deregister` | Agent 注销 | `registry.agent.deregister` |
| GET | `/api/v1/agents` | 查询 Agent 列表 | `registry.agent.discover` |
| GET | `/api/v1/agents/{agent_id}` | 查询单个 Agent | `registry.agent.discover` |
| PATCH | `/api/v1/agents/{agent_id}/permissions` | 更新 Agent 协作权限 | 无 (直接操作 Registry 存储) |
| POST | `/api/v1/mcp/register` | MCP Server 注册 | `registry.mcp.register` |
| GET | `/api/v1/mcp` | 查询 MCP Server 列表 | `registry.mcp.discover` |
| POST | `/api/v1/mcp/invoke` | 调用 MCP Tool | `registry.mcp.invoke` |
| POST | `/api/v1/skills/register` | Skill 注册 | `registry.skill.register` |
| GET | `/api/v1/skills` | 查询 Skill 列表 | `registry.skill.discover` |
| POST | `/api/v1/skills/invoke` | 调用 Skill | `registry.skill.invoke` |

### 1.2 Agent 注册 API

**`POST /api/v1/agents/register`**

注册一个新 Agent 或更新已有 Agent 的状态和能力。Request Body 即为完整的 Agent Card。

**Response 200:**

```json
{
  "success": true,
  "registration_id": "reg-aieiaas-resource-20260513",
  "topics": {
    "unicast": "a2a.agent.unicast.aieiaas-resource",
    "multicast": ["a2a.agent.group.grp-a1b2c3d4e5f6"],
    "broadcast": "a2a.agent.broadcast.all"
  },
  "ttl": 30000
}
```

**内部处理流程:**

```mermaid
sequenceDiagram
    participant Client as HTTP Agent/MCP
    participant API as REST API (FastAPI)
    participant MQ as NATS JetStream
    participant Core as Registry Core

    Client->>API: POST /api/v1/agents/register
    API->>API: Pydantic 校验 Request Body
    API->>MQ: NATS Request → registry.agent.register
    MQ->>Core: 转发注册消息
    Core->>Core: 处理注册逻辑 (同 MQ 原生流程)
    Core->>MQ: Reply 注册响应
    MQ->>API: 收到响应
    API->>Client: HTTP 200 JSON Response
```

### 1.3 Agent 心跳 API

**`POST /api/v1/agents/heartbeat`**

HTTP Agent 定期调用此接口维持注册状态。

**Request Body:**

```json
{
  "agent_id": "aieiaas-resource",
  "status": "idle",
  "load": {
    "cpu": 0.35,
    "memory": 0.62,
    "active_task_count": 2
  }
}
```

### 1.4 Agent 注销 API

**`POST /api/v1/agents/deregister`**

Agent 主动注销，释放 Topic 资源。

### 1.5 Agent 发现 API

**`GET /api/v1/agents`**

查询已注册的 Agent 列表，支持过滤。

**Query Parameters:**

| 参数 | 类型 | 说明 |
|------|------|------|
| `skills` | string (逗号分隔) | 按技能标签过滤（匹配 skill.tags），如 `skills=vm,network` |
| `status` | string | 按状态过滤: online, idle, busy, offline |
| `mac` | string | 按机器 MAC 过滤 |
| `name` | string | 按 Agent 名称模糊搜索 |
| `capability` | string | 按能力标志过滤，如 `capability=streaming` |

**`GET /api/v1/agents/{agent_id}`**

查询单个 Agent 详情（返回完整 Agent Card + Registry 元数据）。

### 1.6 更新 Agent 权限 API

**`PATCH /api/v1/agents/{agent_id}/permissions`**

更新 Agent 参与高级协作（如发起 Discussion 或 Cotask）的安全权限管控。此接口直接修改 Registry 的内部存储记录。

**Request Body:**

```json
{
  "allow_create_discussion": true,
  "allow_create_cotask": false
}
```

### 1.7 MCP Server 注册 API（后续扩展）

**`POST /api/v1/mcp/register`** — 注册 MCP Server。

### 1.8 MCP Tool 调用 API（后续扩展）

**`POST /api/v1/mcp/invoke`** — 通过 Registry 反向代理调用 MCP Server 的 Tool。

### 1.9 Skill 注册 API（后续扩展）

**`POST /api/v1/skills/register`** — 注册独立 Skill。

### 1.10 Skill 调用 API（后续扩展）

**`POST /api/v1/skills/invoke`** — 通过 Registry 调用 Skill。

### 1.11 通用错误响应格式

所有 API 在异常时返回统一的错误结构：

```json
{
  "success": false,
  "error": "错误描述信息",
  "code": "ERROR_CODE"
}
```

**错误码定义:**

| HTTP Status | Code | 说明 |
|-------------|------|------|
| 400 | `INVALID_PAYLOAD` | 请求体校验失败 |
| 404 | `NOT_FOUND` | 资源不存在 |
| 408 | `TIMEOUT` | MQ 请求超时（Registry Core 无响应） |
| 409 | `CONFLICT` | 资源冲突（如 agent_id 已被不同 mac 注册） |
| 500 | `INTERNAL_ERROR` | 内部错误 |
| 503 | `MQ_UNAVAILABLE` | MQ 连接不可用 |

---

## 2. Webhook 消息代理（HTTP Agent 任务推送）

对于通过 REST API 注册且 `transport=http` 的 Agent，它们无法直接订阅 MQ Topic。Registry 通过 Egress 组件实现 MQ → HTTP 的消息代理转发。

### 2.1 Webhook 机制流程

```mermaid
sequenceDiagram
    participant Sender as 发送方 Agent
    participant MQ as NATS
    participant Egress as Registry Egress
    participant HTTPAgent as HTTP Agent

    Note over HTTPAgent: 注册时声明 transport=http, endpoint=http://x.x.x.x:8080/task

    Sender->>MQ: Publish → a2a.agent.unicast.http-agent-01
    MQ->>Egress: Egress 侦听该 HTTP Agent 的 Topic
    Egress->>Egress: 检测到目标 Agent transport=http
    Egress->>HTTPAgent: POST http://x.x.x.x:8080/task (转发 MQ 消息体)
    HTTPAgent-->>Egress: HTTP 200 + 响应体
    Egress->>MQ: Publish 响应到发送方的 reply subject
    MQ->>Sender: 收到任务结果
```

### 2.2 Webhook 推送格式

Registry Egress 向 HTTP Agent 的 endpoint 发送的 POST 请求：

**Request Headers:**

```
POST http://192.168.1.100:8080/task
Content-Type: application/json
X-Registry-Message-Id: 880b1700-b52e-74g7-d049-779988770003
X-Registry-Source: aieiaas
X-Registry-Topic: a2a.agent.unicast.aieiaas-resource
X-Registry-Reply-To: _INBOX.abc123
```

### 2.3 Webhook 容错策略

| 场景 | 处理策略 |
|------|----------|
| HTTP Agent 无响应 | 重试 3 次（间隔 1s, 2s, 4s），超时后标记消息投递失败 |
| HTTP 4xx 响应 | 不重试，记录错误日志，返回错误给发送方 |
| HTTP 5xx 响应 | 重试 2 次，仍失败则返回错误给发送方 |
| Agent endpoint 不可达 | 标记 Agent 为 offline，触发离线事件 |
