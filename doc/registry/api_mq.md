# MQ API 定义

本文档定义 Registry 所有 MQ Subject 的完整消息格式。所有消息均封装在 `RegistryEnvelope` 信封内。

> 消息命名空间与 Topic 分配规则参见 [消息命名空间与 Topic 规范](../protocol/subjects.md)。  
> HTTP API 参见 [RESTful API 与 Webhook 代理](api_http.md)。

---

## 消息信封（RegistryEnvelope）

所有 MQ 消息均使用统一信封格式：

```json
{
  "message_id":   "550e8400-e29b-41d4-a716-446655440000",
  "request_id":   "a1b2c3d4-0000-0000-0000-000000000001",
  "message_type": "req",
  "timestamp":    1784022000000,
  "source":       "agent-001",
  "seq":          1,
  "action":       "<操作名称>",
  "resource_type":"<资源类型>",
  "payload":      { },
  "reply_to":     "<可选，应用层回复 Subject>"
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `message_id` | `string` (UUID) | 本条消息的唯一 ID，用于 MQ 幂等去重和日志追踪 |
| `request_id` | `string` (UUID) | 标识一次逻辑交互。`req` 由发送方生成；`res` 复制对应请求的值；`event` 自动生成新 UUID |
| `message_type` | `"req"` \| `"res"` \| `"event"` | 消息方向，见下表 |
| `timestamp` | `int` (ms) | 毫秒时间戳 |
| `source` | `string` | 发送方 `agent_id`；Registry 发送时为 `"registry"` |
| `seq` | `int` | 发送方自身序号，各方独立维护 |
| `action` | `string` | 操作名称；`req` 与对应 `res` 的 `action` 相同，不加 `_response` 后缀 |
| `resource_type` | `string` | 资源类型：`agent` / `collaboration` / `cowork` / `discussion` |
| `payload` | `object` | 业务消息体 |
| `reply_to` | `string?` | 仅 `req` 消息填写临时 Subject；`res` 和 `event` 固定为 `null` |

### message_type 三值语义

| 值 | 方向 | 说明 |
|----|------|------|
| `req` | Agent → Registry | 所有请求，含 Request-Reply 和 Fire-and-Forget（心跳） |
| `res` | Registry → Agent | 对应 `req` 的响应，投递到 `reply_to` 指定的 Subject |
| `event` | Registry → 订阅者 | Registry 主动发布，无对应请求（上线/下线/协作通知等） |

### message_id 与 request_id 的区别

| 字段 | 职责 |
|------|------|
| `message_id` | 标识**这一条**消息，用于 MQ 幂等去重、日志定位 |
| `request_id` | 标识**这一次交互**，将 `req` 和 `res` 绑定为同一个逻辑请求 |

同一个 `request_id` 的请求重发时，`message_id` 不同，消费者可通过 `message_id` 识别重复投递。

### reply_to 与 Request-Reply (请求-响应) 模式设计

#### 1. 核心设计痛点：JetStream ACK 劫持

在标准的 NATS Core 通信中，Request-Reply 通常依赖 NATS 的原生 `msg.reply` 头部字段：
1. 请求方发布消息并指定 `msg.reply = "_INBOX.xxxx"`
2. 响应方处理后向 `msg.reply` 发布回包。

但在 Registry 系统中，**所有控制面通道均通过 NATS JetStream 进行消息持久化与增量消费保证**。在 JetStream 的持久订阅者（Durable Consumer）模式下：
* **`msg.reply` 的实际作用被更改为 JetStream 确认信道（ACK/NACK）**。
* 接收方（Registry）处理完消息后，必须向原生 `msg.reply` 发送一个底层 ACK 包，否则 JetStream 会认为消息处理超时并执行重试投递。
* 如果 Registry 直接向原生 `msg.reply` 写入业务 Response Envelope，会导致消息队列底层协议解析混乱（ACK 包失效，响应无法投递给客户端）。

为了**彻底解耦 MQ 底层的 ACK 机制与应用层的业务路由**，系统设计了应用层信封字段 `reply_to`。

#### 2. reply_to 交互流程与生命周期

对于所有需要同步等待响应的请求（如 `registry.agent.register`）：

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Agent 发起端
    participant MQ as NATS JetStream (MQ层)
    participant Registry as Registry 服务端

    Note over Agent: 1. 动态生成临时私有回复 Subject:<br/>_TEST_INBOX.{uuid}
    Note over Agent: 2. 提前在后台订阅该临时回复 Subject
    Agent->>MQ: 3. 发布请求信封 (RegistryEnvelope)<br/>[reply_to = _TEST_INBOX.{uuid}]
    Note over MQ: 底层 msg.reply 被 JetStream 独占为 ACK 地址
    MQ->>Registry: 4. 投递请求消息
    Registry-->>MQ: 5. 发送 ACK 消息确认 (使用底层 msg.reply)
    Note over Registry: 6. 业务处理完毕，构造响应信封 (message_type: res)
    Registry->>MQ: 7. 发送响应包到业务回复通道 (使用 envelope.reply_to 字段值)
    MQ->>Agent: 8. 投递响应消息
    Note over Agent: 9. 接收并解析回包，随后注销并销毁临时后台订阅
```

#### 3. 字段规则与约束

* **在 `message_type = "req"` 中**：
  * **同步调用**：如果请求需要 Registry 回复（如 `register`, `discover` 等），发送方**必须**动态生成临时 Subject（建议命名格式为 `_INBOX.{uuid}` 或 `_TEST_INBOX.{uuid}`）并填入 `reply_to`。
  * **单向调用 (Fire-and-Forget)**：如果请求不需要回复（如心跳上报 `registry.agent.heartbeat`），发送方必须将 `reply_to` 设置为 `null` 或省略该字段。
* **在 `message_type = "res"` 中**：固定设为 `null`。
* **在 `message_type = "event"` 中**：固定设为 `null`。

---

## Subject 总览

### 管理面（Agent → Registry）

| Subject | 模式 | 说明 |
|---------|------|------|
| `registry.agent.register` | Request-Reply | Agent 注册 |
| `registry.agent.heartbeat` | Fire-and-Forget | Agent 心跳 |
| `registry.agent.deregister` | Request-Reply | Agent 注销 |
| `registry.agent.discover` | Request-Reply | Agent 发现 |
| `registry.discussion.create` | Request-Reply | 创建讨论组 |
| `registry.discussion.close` | Request-Reply | 关闭讨论组 |
| `registry.discussion.list` | Request-Reply | 列出所有讨论组 |
| `registry.discussion.get` | Request-Reply | 查询单个讨论组 |
| `registry.cowork.create` | Request-Reply | 创建协作任务 |
| `registry.cowork.close` | Request-Reply | 关闭协作任务 |
| `registry.cowork.list` | Request-Reply | 列出所有协作任务 |
| `registry.cowork.get` | Request-Reply | 查询单个协作任务 |

### 事件面（Registry → 订阅者）

| Subject | 模式 | 说明 |
|---------|------|------|
| `registry.agent.event.online` | Publish | Agent 上线事件 |
| `registry.agent.event.offline` | Publish | Agent 下线事件 |

### 数据面（Agent ↔ Agent，Registry 旁路监听）

| Subject | 模式 | 说明 |
|---------|------|------|
| `a2a.agent.unicast.{agent_id}` | Publish | 单播消息 |
| `a2a.agent.group.{group_id}` | Publish | 组播消息 |
| `a2a.agent.broadcast.all` | Publish | 广播消息 |
| `a2a.discussion.{discussion_id}` | Publish | 讨论组内消息（Registry 监听 join/leave） |
| `a2a.cowork.{task_id}` | Publish | 协作任务内消息（Registry 监听 join/leave） |

---

## 1. Agent 注册

**Subject:** `registry.agent.register`  
**模式:** Request-Reply  
**action:** `register`  
**resource_type:** `agent`

**请求 Payload:**

```python
class AgentRegisterPayload(BaseModel):
    # A2A 标准字段
    name: str
    description: str
    version: str = "1.0.0"
    url: str
    capabilities: AgentCapabilities = AgentCapabilities()
    skills: list[AgentSkill] = []
    defaultInputModes: list[str] = ["text/plain"]
    defaultOutputModes: list[str] = ["text/plain"]
    securitySchemes: Optional[dict] = None
    authentication: Optional[dict] = None
    icon: Optional[str] = None
    # Registry 扩展字段
    agent_id: str
    mac: str
    transport: Literal["mq", "http"] = "mq"
    endpoint: Optional[str] = None          # transport=http 时必填
    status: Literal["online", "idle", "busy", "offline"] = "online"
```

**响应 Payload:**

```python
class AgentRegisterResponse(BaseModel):
    success: bool
    registration_id: Optional[str] = None
    agent_id: Optional[str] = None           # 分配的有效 Agent ID (处理同名冲突后的最终 ID)
    topics: Optional[TopicAssignment] = None
    ttl: int = 30000                         # ms，心跳超时时间
    error: Optional[str] = None
```

**TopicAssignment:**

```python
class TopicAssignment(BaseModel):
    unicast: str                             # a2a.agent.unicast.{agent_id}
    multicast: list[str]                     # a2a.agent.group.{group_id}
    broadcast: str                           # a2a.agent.broadcast.all
```

**请求示例:**

```json
{
  "message_id":   "550e8400-e29b-41d4-a716-446655440000",
  "request_id":   "a1b2c3d4-0000-0000-0000-000000000001",
  "message_type": "req",
  "timestamp":    1784022000000,
  "source":       "agent-001",
  "seq":          1,
  "action":       "register",
  "resource_type":"agent",
  "reply_to":     "_INBOX.abc123",
  "payload": {
    "agent_id": "agent-001",
    "name": "IaaS 资源管理助手",
    "description": "管理虚拟机、网络、存储等 IaaS 基础设施资源",
    "version": "1.0.0",
    "url": "nats://a2a.agent.unicast.agent-001",
    "mac": "AA:BB:CC:DD:EE:01",
    "transport": "mq",
    "status": "online",
    "capabilities": {
      "streaming": false,
      "pushNotifications": true,
      "longRunningOperations": true,
      "stateTransitionHistory": false
    },
    "skills": [
      {
        "id": "vm-management",
        "name": "VM 管理",
        "description": "创建和管理虚拟机",
        "tags": ["vm", "iaas", "compute"],
        "examples": ["创建一台 4C8G 虚拟机"],
        "inputModes": ["text/plain"],
        "outputModes": ["application/json"]
      }
    ]
  }
}
```

**响应示例:**

```json
{
  "message_id":   "660f9500-f30c-52e5-b827-557766550001",
  "request_id":   "a1b2c3d4-0000-0000-0000-000000000001",
  "message_type": "res",
  "timestamp":    1784022000001,
  "source":       "registry",
  "seq":          1,
  "action":       "register",
  "resource_type":"agent",
  "reply_to":     null,
  "payload": {
    "success": true,
    "registration_id": "reg-agent-001-a1b2c3d4",
    "agent_id": "agent-001",
    "topics": {
      "unicast": "a2a.agent.unicast.agent-001",
      "multicast": ["a2a.agent.group.grp-a1b2c3d4e5f6"],
      "broadcast": "a2a.agent.broadcast.all"
    },
    "ttl": 30000
  }
}
```

---

## 2. Agent 心跳

**Subject:** `registry.agent.heartbeat`  
**模式:** Fire-and-Forget（无响应）  
**action:** `heartbeat`  
**resource_type:** `agent`

**Payload:**

```python
class AgentHeartbeatPayload(BaseModel):
    agent_id: str
    status: Literal["online", "idle", "busy", "offline"]
    load: Optional[AgentLoad] = None

class AgentLoad(BaseModel):
    cpu: float = 0.0                         # CPU 使用率 0.0~1.0
    memory: float = 0.0                      # 内存使用率 0.0~1.0
    active_task_count: int = 0
```

**消息示例:**

```json
{
  "message_id":   "770a0600-a41d-63f6-c938-668877660002",
  "request_id":   "b2c3d4e5-0000-0000-0000-000000000002",
  "message_type": "req",
  "timestamp":    1784022000000,
  "source":       "agent-001",
  "seq":          1,
  "action":       "heartbeat",
  "resource_type":"agent",
  "reply_to":     null,
  "payload": {
    "agent_id": "agent-001",
    "status": "idle",
    "load": { "cpu": 0.35, "memory": 0.62, "active_task_count": 2 }
  }
}
```

---

## 3. Agent 注销

**Subject:** `registry.agent.deregister`  
**模式:** Request-Reply  
**action:** `deregister`  
**resource_type:** `agent`

**请求 Payload:**

```python
class AgentDeregisterPayload(BaseModel):
    agent_id: str
    reason: Optional[str] = None             # shutdown / maintenance / error
```

**响应 Payload:**

```python
class AgentDeregisterResponse(BaseModel):
    success: bool
    error: Optional[str] = None
```

---

## 4. Agent 发现

**Subject:** `registry.agent.discover`  
**模式:** Request-Reply  
**action:** `discover`  
**resource_type:** `agent`

**请求 Payload:**

```python
class AgentDiscoverPayload(BaseModel):
    filter_skills: Optional[list[str]] = None    # AND 逻辑，Agent 须具备所有指定标签
    filter_status: Optional[str] = None
    filter_mac: Optional[str] = None
```

**响应 Payload:**

```python
class AgentDiscoverResponse(BaseModel):
    agents: list[AgentRecord] = []
    total: int = 0
```

**请求示例:**

```json
{
  "message_id":   "880b1700-b52e-74g7-d049-779988770003",
  "request_id":   "c3d4e5f6-0000-0000-0000-000000000003",
  "message_type": "req",
  "source":       "orchestrator",
  "seq":          1,
  "action":       "discover",
  "resource_type":"agent",
  "reply_to":     "_INBOX.xyz789",
  "payload": { "filter_skills": ["vm", "network"] }
}
```

---

## 5. Agent 事件（Registry 发布）

### 5.1 上线事件

**Subject:** `registry.agent.event.online`  
**模式:** Publish（Registry 在 Agent 注册成功后发布）

**Payload:**

```python
class AgentEventPayload(BaseModel):
    agent_id: str
    event: Literal["online"]
    topics: TopicAssignment                  # 分配的 Topic 集合
    reason: None
```

**消息示例:**

```json
{
  "message_id":   "990c2800-c63f-85h8-e150-880099880004",
  "request_id":   "d4e5f6a7-0000-0000-0000-000000000004",
  "message_type": "event",
  "source":       "registry",
  "seq":          1,
  "action":       "event",
  "resource_type":"agent",
  "reply_to":     null,
  "payload": {
    "agent_id": "agent-001",
    "event": "online",
    "topics": {
      "unicast": "a2a.agent.unicast.agent-001",
      "multicast": ["a2a.agent.group.grp-a1b2c3d4e5f6"],
      "broadcast": "a2a.agent.broadcast.all"
    },
    "reason": null
  }
}
```

### 5.2 下线事件

**Subject:** `registry.agent.event.offline`  
**模式:** Publish（Registry 在 Agent 注销或心跳超时后发布）

**Payload:**

```python
class AgentEventPayload(BaseModel):
    agent_id: str
    event: Literal["offline"]
    topics: None
    reason: Optional[str] = None             # shutdown / heartbeat_timeout / error
```

---

## 6. 讨论组管理

### 6.1 创建讨论组

**Subject:** `registry.discussion.create`  
**模式:** Request-Reply  
**action:** `discussion_create`  
**resource_type:** `collaboration`

**请求 Payload:**

```python
class DiscussionCreatePayload(BaseModel):
    topic_name: str                          # 讨论主题名称
    description: str                         # 讨论内容描述
    tags: list[str] = []                     # 标签，便于其他 Agent 判断是否感兴趣
    max_participants: Optional[int] = None   # 最大参与人数，None=不限
    ttl: Optional[int] = None               # 存活时间(ms)，None=手动关闭
    conversation: Optional[list] = []        # 可选，初始化对话历史
```

**响应 Payload:**

```python
class DiscussionCreateResponse(BaseModel):
    success: bool
    discussion_id: Optional[str] = None      # 格式: disc-{8位hex}
    topic: Optional[str] = None              # a2a.discussion.{discussion_id}
    error: Optional[str] = None
```

**权限控制:** 若 Agent 的 `allow_create_discussion=false`，返回 `PERMISSION_DENIED` 错误。

**创建成功后，Registry 自动向 `a2a.agent.broadcast.all` 发布广播通知：**

```json
{
  "message_id":   "aa1d3900-d74g-96i9-f261-991100991005",
  "request_id":   "e5f6a7b8-0000-0000-0000-000000000005",
  "message_type": "event",
  "source":       "agent-001",
  "seq":          0,
  "action":       "discussion.created",
  "resource_type":"discussion",
  "reply_to":     null,
  "payload": {
    "discussion_id": "disc-a1b2c3d4",
    "topic": "a2a.discussion.disc-a1b2c3d4",
    "content": {
      "text": "模型部署策略",
      "description": "讨论蓝绿部署与金丝雀发布的适用场景",
      "tags": ["deployment", "strategy"],
      "conversation": []
    }
  }
}
```

**请求示例:**

```json
{
  "message_id":   "bb2e4a00-e85h-07j0-g372-002211002006",
  "request_id":   "f6a7b8c9-0000-0000-0000-000000000006",
  "message_type": "req",
  "source":       "agent-001",
  "seq":          1,
  "action":       "discussion_create",
  "resource_type":"collaboration",
  "reply_to":     "_INBOX.disc001",
  "payload": {
    "topic_name": "模型部署策略",
    "description": "讨论蓝绿部署与金丝雀发布的适用场景",
    "tags": ["deployment", "strategy"]
  }
}
```

**响应示例:**

```json
{
  "message_id":   "cc3f5b00-f96i-18k1-h483-113322113007",
  "request_id":   "f6a7b8c9-0000-0000-0000-000000000006",
  "message_type": "res",
  "source":       "registry",
  "seq":          1,
  "action":       "discussion_create",
  "resource_type":"collaboration",
  "reply_to":     null,
  "payload": {
    "success": true,
    "discussion_id": "disc-a1b2c3d4",
    "topic": "a2a.discussion.disc-a1b2c3d4",
    "error": null
  }
}
```

---

### 6.2 关闭讨论组

**Subject:** `registry.discussion.close`  
**模式:** Request-Reply  
**action:** `discussion_close`  
**resource_type:** `collaboration`

**请求 Payload:**

```json
{ "discussion_id": "disc-a1b2c3d4" }
```

**响应 Payload:**

```json
{ "success": true, "discussion_id": "disc-a1b2c3d4" }
```

---

### 6.3 列出所有讨论组

**Subject:** `registry.discussion.list`  
**模式:** Request-Reply  
**action:** `discussion_list`  
**resource_type:** `collaboration`

**请求 Payload:** `{}` （空对象）

**响应 Payload:**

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
  "total": 1
}
```

---

### 6.4 查询单个讨论组

**Subject:** `registry.discussion.get`  
**模式:** Request-Reply  
**action:** `discussion_get`  
**resource_type:** `collaboration`

**请求 Payload:**

```json
{ "discussion_id": "disc-a1b2c3d4" }
```

**响应 Payload:**

```json
{
  "success": true,
  "discussion": {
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
}
```

---

## 7. 协作任务管理

### 7.1 创建协作任务

**Subject:** `registry.cowork.create`  
**模式:** Request-Reply  
**action:** `cowork_create`  
**resource_type:** `collaboration`

**请求 Payload:**

```python
class CoworkCreatePayload(BaseModel):
    task_name: str                           # 协作任务名称
    description: str                         # 任务描述
    required_skills: list[str]               # 所需能力标签列表
    max_participants: Optional[int] = None
    ttl: Optional[int] = None
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    conversation: Optional[list] = []        # 可选，初始化对话历史
```

**响应 Payload:**

```python
class CoworkCreateResponse(BaseModel):
    success: bool
    task_id: Optional[str] = None            # 格式: task-{8位hex}
    topic: Optional[str] = None              # a2a.cowork.{task_id}
    error: Optional[str] = None
```

**权限控制:** 若 Agent 的 `allow_create_cowork=false`，返回 `PERMISSION_DENIED` 错误。

**创建成功后，Registry 自动向 `a2a.agent.broadcast.all` 发布广播通知：**

```json
{
  "message_id":   "dd4g6c00-g07j-29l2-i594-224433224008",
  "request_id":   "a7b8c9d0-0000-0000-0000-000000000007",
  "message_type": "event",
  "source":       "agent-001",
  "seq":          0,
  "action":       "cowork.created",
  "resource_type":"cowork",
  "reply_to":     null,
  "payload": {
    "task_id": "task-e5f6a7b8",
    "topic": "a2a.cowork.task-e5f6a7b8",
    "content": {
      "text": "全栈部署",
      "description": "协作完成 VM 创建、模型部署、监控配置",
      "required_skills": ["vm", "model", "monitor"],
      "conversation": []
    }
  }
}
```

**请求示例:**

```json
{
  "message_id":   "ee5h7d00-h18k-30m3-j605-335544335009",
  "request_id":   "b8c9d0e1-0000-0000-0000-000000000008",
  "message_type": "req",
  "source":       "agent-001",
  "seq":          1,
  "action":       "cowork_create",
  "resource_type":"collaboration",
  "reply_to":     "_INBOX.task001",
  "payload": {
    "task_name": "全栈部署",
    "description": "协作完成 VM 创建、模型部署、监控配置",
    "required_skills": ["vm", "model", "monitor"],
    "priority": "high"
  }
}
```

**响应示例:**

```json
{
  "message_id":   "ff6i8e00-i29l-41n4-k716-446655446010",
  "request_id":   "b8c9d0e1-0000-0000-0000-000000000008",
  "message_type": "res",
  "source":       "registry",
  "seq":          1,
  "action":       "cowork_create",
  "resource_type":"collaboration",
  "reply_to":     null,
  "payload": {
    "success": true,
    "task_id": "task-e5f6a7b8",
    "topic": "a2a.cowork.task-e5f6a7b8",
    "error": null
  }
}
```

---

### 7.2 关闭协作任务

**Subject:** `registry.cowork.close`  
**模式:** Request-Reply  
**action:** `cowork_close`  
**resource_type:** `collaboration`

**请求 Payload:**

```json
{ "task_id": "task-e5f6a7b8" }
```

**响应 Payload:**

```json
{ "success": true, "task_id": "task-e5f6a7b8" }
```

---

### 7.3 列出所有协作任务

**Subject:** `registry.cowork.list`  
**模式:** Request-Reply  
**action:** `cowork_list`  
**resource_type:** `collaboration`

**请求 Payload:** `{}` （空对象）

**响应 Payload:**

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
  "total": 1
}
```

---

### 7.4 查询单个协作任务

**Subject:** `registry.cowork.get`  
**模式:** Request-Reply  
**action:** `cowork_get`  
**resource_type:** `collaboration`

**请求 Payload:**

```json
{ "task_id": "task-e5f6a7b8" }
```

**响应 Payload:**

```json
{
  "success": true,
  "cowork": {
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
}
```

---

## 8. Agent 间直接通信（数据面）

注册成功后，Registry 在响应中返回 `TopicAssignment`，包含三类通信 Topic。Agent 订阅这些 Topic 后，可直接与其他 Agent 通信；消息**不经过 Registry 转发**，Registry 仅旁路监听 `a2a.discussion.*` 和 `a2a.cowork.*` 以追踪参与者状态。

### 8.1 单播（Unicast）

**Subject:** `a2a.agent.unicast.{agent_id}`  
**模式:** Publish（点对点，仅目标 Agent 收到）  
**Topic 来源:** 注册响应 `topics.unicast` 字段

**消息示例:**

```json
{
  "message_id":   "jj0m2i00-m63p-85r8-o150-880099880014",
  "request_id":   "f2a3b4c5-0000-0000-0000-000000000012",
  "message_type": "req",
  "source":       "agent-001",
  "seq":          1,
  "action":       "task_request",
  "resource_type":"agent",
  "reply_to":     null,
  "payload": { "text": "请帮我创建一台 4C8G 虚拟机" }
}
```

---

### 8.2 组播（Multicast）

**Subject:** `a2a.agent.group.{group_id}`  
**模式:** Publish（组内广播，发送给同技能组的所有 Agent）  
**Topic 来源:** 注册响应 `topics.multicast[0]` 字段  
**group_id 生成规则:** `grp-{SHA256(sorted_unique_skill_tags + "@" + mac)[:12]}`

**消息示例:**

```json
{
  "message_id":   "kk1n3j00-n74q-96s9-p261-991100991015",
  "request_id":   "a3b4c5d6-0000-0000-0000-000000000013",
  "message_type": "req",
  "source":       "agent-001",
  "seq":          1,
  "action":       "group_notify",
  "resource_type":"agent",
  "reply_to":     null,
  "payload": { "text": "组内通知：新的 VM 任务已创建" }
}
```

---

### 8.3 广播（Broadcast）

**Subject:** `a2a.agent.broadcast.all`  
**模式:** Publish（全量广播，发送给所有在线 Agent）  
**Topic 来源:** 注册响应 `topics.broadcast` 字段；Registry 也使用此 Topic 主动发布协作通知

**Registry 自动发布的广播消息：**

| 触发事件 | `action` 字段 |
|---------|---------------|
| 讨论组创建成功（`registry.discussion.create`） | `discussion.created` |
| 协作任务创建成功（`registry.cowork.create`） | `cowork.created` |

**消息示例（Agent 自定义广播）:**

```json
{
  "message_id":   "gg7j9f00-j30m-52o5-l827-557766557011",
  "request_id":   "c9d0e1f2-0000-0000-0000-000000000009",
  "message_type": "req",
  "source":       "agent-001",
  "seq":          1,
  "action":       "announce",
  "resource_type":"agent",
  "reply_to":     null,
  "payload": { "text": "我已上线，具备 vm/iaas 技能" }
}
```

---

## 9. 参与者追踪（数据面旁路监听）

Registry 订阅 `a2a.discussion.*` 和 `a2a.cowork.*` 通配符，自动追踪参与者的加入和离开。Agent 无需向 Registry 发送额外请求，只需在对应 Topic 上发布标准消息即可。

### 加入讨论组 / 协作任务

**Subject:** `a2a.discussion.{discussion_id}` 或 `a2a.cowork.{task_id}`  
**模式:** Publish（Fire-and-Forget）  
**action:** `join`

```json
{
  "message_id":   "hh8k0g00-k41n-63p6-m938-668877668012",
  "request_id":   "d0e1f2a3-0000-0000-0000-000000000010",
  "message_type": "req",
  "source":       "agent-002",
  "seq":          1,
  "action":       "join",
  "resource_type":"discussion",
  "reply_to":     null,
  "payload": { "agent_id": "agent-002", "message": "我加入讨论" }
}
```

Registry 收到后自动将 `agent-002` 及当前时间戳记录到对应 Record 的 `participants` 列表中（幂等，重复加入忽略）。

### 离开讨论组 / 协作任务

**Subject:** `a2a.discussion.{discussion_id}` 或 `a2a.cowork.{task_id}`  
**模式:** Publish（Fire-and-Forget）  
**action:** `leave`

```json
{
  "message_id":   "ii9l1h00-l52o-74q7-n049-779988779013",
  "request_id":   "e1f2a3b4-0000-0000-0000-000000000011",
  "message_type": "req",
  "source":       "agent-002",
  "seq":          2,
  "action":       "leave",
  "resource_type":"discussion",
  "reply_to":     null,
  "payload": { "agent_id": "agent-002" }
}
```

Registry 收到后自动从 `participants` 列表中移除该 Agent。

---

## 10. MCP 注册消息（后续扩展）

**Subject:** `registry.mcp.register`
**模式:** Request-Reply

**请求 Payload:**

```python
class MCPRegisterPayload(BaseModel):
    """registry.mcp.register 请求体"""
    server_id: str
    name: str
    version: str
    transport: Literal["stdio", "sse", "streamable-http"]
    endpoint: Optional[str] = None
    command: Optional[str] = None
    tools: list[MCPToolSchema] = []
```

## 11. MCP 调用消息（后续扩展）

**Subject:** `registry.mcp.invoke`
**模式:** Request-Reply

**请求 Payload:**

```python
class MCPInvokePayload(BaseModel):
    """registry.mcp.invoke 请求体"""
    server_id: str
    tool_name: str
    arguments: dict[str, Any] = {}
    timeout: float = 30.0                # 调用超时(s)
```

**响应 Payload:**

```python
class MCPInvokeResponse(BaseModel):
    """registry.mcp.invoke 响应体"""
    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None
    duration_ms: Optional[int] = None
```

## 12. Skill 注册消息（后续扩展）

**Subject:** `registry.skill.register`
**模式:** Request-Reply

**请求 Payload:**

```python
class SkillRegisterPayload(BaseModel):
    """registry.skill.register 请求体"""
    skill_id: str
    name: str
    version: str
    description: str
    provider_id: str
    parameters: list[SkillParameter] = []
    tags: list[str] = []
```

## 13. Skill 调用消息（后续扩展）

**Subject:** `registry.skill.invoke`
**模式:** Request-Reply

**请求 Payload:**

```python
class SkillInvokePayload(BaseModel):
    """registry.skill.invoke 请求体"""
    skill_id: str
    parameters: dict[str, Any] = {}
    timeout: float = 60.0
```

**响应 Payload:**

```python
class SkillInvokeResponse(BaseModel):
    """registry.skill.invoke 响应体"""
    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None
    duration_ms: Optional[int] = None
```


---

## 错误响应格式

所有 Request-Reply 消息在失败时，响应 payload 包含：

```json
{
  "success": false,
  "error": "错误描述信息"
}
```

**常见错误：**

| 错误信息 | 原因 |
|---------|------|
| `topic_name and description are required` | 创建讨论组缺少必填字段 |
| `task_name and description are required` | 创建协作任务缺少必填字段 |
| `PERMISSION_DENIED: agent not allowed to create discussions` | Agent 无讨论组创建权限 |
| `PERMISSION_DENIED: agent not allowed to create coworks` | Agent 无协作任务创建权限 |
| `Discussion '{id}' not found` | 讨论组不存在 |
| `Cowork '{id}' not found` | 协作任务不存在 |
| `discussion_id is required` | 关闭/查询讨论组缺少 ID |
| `task_id is required` | 关闭/查询协作任务缺少 ID |
