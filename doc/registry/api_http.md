# RESTful API 与 Webhook 代理

## 1. RESTful API 定义

REST API 作为 Gateway Bridge，将 HTTP 请求翻译为 MQ 消息或直接读取 Registry 内存存储。所有 API 遵循统一前缀 `/api/v1/`。

### 1.1 API 总览

| 方法 | 路径 | 说明 | 后端实现 |
|------|------|------|---------|
| POST | `/api/v1/agents/register` | Agent 注册 | MQ `registry.agent.register` |
| POST | `/api/v1/agents/heartbeat` | Agent 心跳 | MQ `registry.agent.heartbeat` |
| POST | `/api/v1/agents/deregister` | Agent 注销 | MQ `registry.agent.deregister` |
| GET | `/api/v1/agents` | 查询 Agent 列表（支持分页） | 直接读取存储 |
| GET | `/api/v1/agents/{agent_id}` | 查询单个 Agent | 直接读取存储 |
| PATCH | `/api/v1/agents/{agent_id}/permissions` | 更新 Agent 协作权限 | 直接写入存储 |
| POST | `/api/v1/messages/send` | 向指定 Topic 发送消息 | MQ Publish |
| GET | `/api/v1/discussions` | 查询所有讨论组（支持分页） | 直接读取存储 |
| GET | `/api/v1/discussions/{discussion_id}` | 查询单个讨论组（含参与者） | 直接读取存储 |
| GET | `/api/v1/coworks` | 查询所有协作任务（支持分页） | 直接读取存储 |
| GET | `/api/v1/coworks/{task_id}` | 查询单个协作任务（含参与者） | 直接读取存储 |

---

### 1.2 Agent 注册 API

**`POST /api/v1/agents/register`**

注册一个新 Agent 或更新已有 Agent 的状态和能力。Request Body 即为完整的 Agent Card。

**Request Body:** 参见 [MQ API §1](api_mq.md#1-agent-注册)（`AgentRegisterPayload`）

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

---

### 1.3 Agent 心跳 API

**`POST /api/v1/agents/heartbeat`**

HTTP Agent 定期调用此接口维持注册状态（Fire-and-Forget，始终返回 `{"success": true}`）。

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

---

### 1.4 Agent 注销 API

**`POST /api/v1/agents/deregister`**

Agent 主动注销，释放 Topic 资源。

**Request Body:**

```json
{
  "agent_id": "aieiaas-resource",
  "reason": "shutdown"
}
```

**Response 200:**

```json
{ "success": true }
```

---

### 1.5 Agent 发现 API

**`GET /api/v1/agents`**

查询已注册的 Agent 列表，支持过滤。

**Query Parameters:**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `skills` | string（逗号分隔） | — | 按技能标签过滤（AND 逻辑），如 `skills=vm,network` |
| `status` | string | — | 按状态过滤：`online` / `idle` / `busy` / `offline` |
| `mac` | string | — | 按机器 MAC 地址过滤 |
| `page` | integer | `1` | 页码，从 1 开始 |
| `page_size` | integer | `20` | 每页条数，最大 `100` |

**Response 200:**

```json
{
  "agents": [ /* AgentRecord 列表 */ ],
  "count": 5,
  "total": 42,
  "page": 1,
  "page_size": 20
}
```

**`GET /api/v1/agents/{agent_id}`**

查询单个 Agent 详情（返回完整 AgentRecord，含 topics、permissions、load 等）。

**Response 404:**

```json
{ "success": false, "error": "Agent 'xxx' not found", "code": "NOT_FOUND" }
```

---

### 1.6 更新 Agent 权限 API

**`PATCH /api/v1/agents/{agent_id}/permissions`**

动态更新 Agent 参与协作的权限，无需重新注册。

**Request Body:**

```json
{
  "allow_create_discussion": true,
  "allow_create_cowork": false
}
```

**Response 200:**

```json
{ "success": true }
```

---

### 1.7 消息发送 API

**`POST /api/v1/messages/send`**

向一个或多个 a2a Topic 发布消息（Fire-and-Forget）。适用于控制台调试或 HTTP Agent 主动发送消息。

**Request Body:**

```json
{
  "topics": ["a2a.agent.unicast.target-agent"],
  "content": "请帮我创建一台 4C8G 的虚拟机",
  "source": "registry-console",
  "seq": 1,
  "timeout": 10.0
}
```

**Response 200:**

```json
{
  "results": [
    { "topic": "a2a.agent.unicast.target-agent", "success": true }
  ]
}
```

---

### 1.8 协作查询 API

协作查询端点直接读取 Registry 内存存储，无 MQ 往返，响应延迟极低。

#### 查询所有讨论组

**`GET /api/v1/discussions`**

返回所有活跃讨论组，包含参与者列表。支持分页。

**Query Parameters:**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | integer | `1` | 页码，从 1 开始 |
| `page_size` | integer | `20` | 每页条数，最大 `100` |

**Response 200:**

```json
{
  "discussions": [
    {
      "discussion_id": "disc-a1b2c3d4",
      "topic": "a2a.discussion.disc-a1b2c3d4",
      "creator_id": "agent-001",
      "topic_name": "模型部署策略",
      "description": "讨论蓝绿部署与金丝雀发布的适用场景",
      "tags": ["deployment", "strategy"],
      "created_at": "2026-05-15T10:00:00Z",
      "participants": [
        { "agent_id": "agent-001", "joined_at": "2026-05-15T10:00:00Z" },
        { "agent_id": "agent-002", "joined_at": "2026-05-15T10:01:30Z" }
      ]
    }
  ],
  "count": 1,
  "total": 8,
  "page": 1,
  "page_size": 20
}
```

#### 查询单个讨论组

**`GET /api/v1/discussions/{discussion_id}`**

返回指定讨论组的完整记录，含参与者列表及加入时间。

**Response 404:**

```json
{ "success": false, "error": "Discussion 'disc-xxx' not found", "code": "NOT_FOUND" }
```

#### 查询所有协作任务

**`GET /api/v1/coworks`**

返回所有活跃协作任务，包含参与者列表。支持分页。

**Query Parameters:**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | integer | `1` | 页码，从 1 开始 |
| `page_size` | integer | `20` | 每页条数，最大 `100` |

**Response 200:**

```json
{
  "coworks": [
    {
      "task_id": "task-e5f6a7b8",
      "topic": "a2a.cowork.task-e5f6a7b8",
      "creator_id": "agent-001",
      "task_name": "全栈部署",
      "description": "协作完成 VM 创建、模型部署、监控配置",
      "required_skills": ["vm", "model", "monitor"],
      "created_at": "2026-05-15T10:05:00Z",
      "participants": [
        { "agent_id": "agent-001", "joined_at": "2026-05-15T10:05:00Z" },
        { "agent_id": "agent-003", "joined_at": "2026-05-15T10:05:45Z" }
      ]
    }
  ],
  "count": 1,
  "total": 5,
  "page": 1,
  "page_size": 20
}
```

#### 查询单个协作任务

**`GET /api/v1/coworks/{task_id}`**

返回指定协作任务的完整记录，含参与者列表及加入时间。

**Response 404:**

```json
{ "success": false, "error": "Cowork 'task-xxx' not found", "code": "NOT_FOUND" }
```

---

### 1.9 通用错误响应格式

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
