# 协作场景

> [!NOTE]
> 本文档定义了 AgentRegistry 核心的协作通信协议规范。
> 关于此协议在 **OpenClaw (mas4s) 平台**上的具体集成链路、Skill 定义以及前端 UI 落地实施方案，请参阅 [OpenClaw 协作发起机制](../openclaw/cowork.md)。如果本协议规范与平台实现方案存在冲突，以 [cowork.md](../openclaw/cowork.md) 的最新工程设计为准。

当前 Agent 间的通信以单播为主（源 Agent 直接向目的 Agent 发送消息）。为支持更丰富的多 Agent 协作模式，Registry 提供 **Cowork（协作）** 机制，通过 `mode` 字段区分两种协作模式：

- **discussion 模式**：开放式话题讨论，Agent 自愿加入
- **task 模式**：结构化多步骤协作任务，Agent 按能力加入

## 1. 协作机制 (Cowork)

### 1.1 流程时序图

```mermaid
sequenceDiagram
    participant Agent1 as Agent1 (发起方)
    participant Registry as Agent Registry
    participant MQ as NATS
    participant Agent2 as Agent2 (参与方)
    participant AgentN as AgentN (其他)

    Note over Agent1: 发起协作（discussion 或 task 模式）

    Agent1->>Registry: registry.cowork.create<br/>{name: "...", description: "...", mode: "discussion"|"task"}
    Registry->>Registry: 检查 Agent1 权限
    Registry->>Registry: 生成 coworkId，分配 Topic
    Registry-->>Agent1: 返回 {topic: "a2a.cowork.cw-xxxxxxxx"}

    Agent1->>MQ: 订阅 a2a.cowork.cw-xxxxxxxx
    Registry->>MQ: 广播到 a2a.agent.broadcast.all<br/>{action: "cowork.created",<br/> topic: "a2a.cowork.cw-xxxxxxxx",<br/> content: {text: "...", mode: "..."}}

    MQ->>Agent2: 收到广播
    Agent2->>Agent2: Arbiter 判断是否加入
    Note over Agent2: 决定加入

    Agent2->>MQ: 订阅 a2a.cowork.cw-xxxxxxxx
    Agent2->>MQ: 发布到 a2a.cowork.cw-xxxxxxxx<br/>{action: "join", agent_id: "agent2"}

    MQ->>AgentN: 收到广播
    AgentN->>AgentN: 判断不相关 → 忽略

    Note over Agent1, Agent2: 协作组内自由交流或结构化协作
    Agent1->>MQ: 发布到 a2a.cowork.cw-xxxxxxxx<br/>{action: "message", message: "..."}
    MQ->>Agent2: 收到消息
    Agent2->>MQ: 发布到 a2a.cowork.cw-xxxxxxxx<br/>{action: "message", message: "..."}
    MQ->>Agent1: 收到消息
```

### 1.2 Registry 管理面消息

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.cowork.create` | Agent → Registry | 创建协作会话 |
| `registry.cowork.close` | Agent → Registry | 关闭协作会话 |
| `registry.cowork.list` | Any → Registry | 查询活跃的协作会话列表 |
| `registry.cowork.get` | Any → Registry | 查询单个协作会话详情 |

### 1.3 创建协作请求/响应

**请求 Payload:**

```python
class ConversationMessage(BaseModel):
    """对话消息条目，用于携带触发协作的原始对话上下文"""
    role: Literal["user", "assistant", "system"]
    content: str
    timestamp: Optional[datetime] = None
    agent_id: Optional[str] = None

class CoworkCreatePayload(BaseModel):
    """registry.cowork.create 请求体"""
    name: str                              # 协作名称
    description: str                       # 协作内容描述
    mode: Literal["discussion", "task"] = "discussion"  # 协作模式
    max_participants: Optional[int] = None # 最大参与人数（None=不限）
    ttl: Optional[int] = None              # 存活时间(ms)，None=手动关闭
    conversation: list[ConversationMessage] = []  # 触发本次协作的原始对话内容
```

**响应 Payload:**

```python
class CoworkCreateResponse(BaseModel):
    """registry.cowork.create 响应体"""
    success: bool
    cowork_id: Optional[str] = None        # 格式: cowork-{8位hex}
    topic: Optional[str] = None            # 分配的协作 Topic: a2a.cowork.{coworkId}
    error: Optional[str] = None
```

### 1.4 协作组内消息格式

```python
class CoworkMessage(BaseModel):
    """a2a.cowork.{coworkId} 消息体"""
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent_id: str                          # 发送方 Agent ID
    action: Literal[
        "join",        # 加入协作
        "leave",       # 退出协作
        "message",     # 自由消息
        "assign",      # 分配子任务（task 模式）
        "progress",    # 进度上报（task 模式）
        "complete",    # 任务完成
        "abort"        # 任务中止
    ]
    message: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
```

### 1.5 广播通知格式

Agent 创建协作后，Registry 通过 `a2a.agent.broadcast.all` 广播通知。`content` 字段携带完整的协作上下文，供其他 Agent 自主判断是否加入：

```json
{
  "message_id": "...",
  "timestamp": 1784022000000,
  "source": "agent1",
  "seq": 1,
  "action": "cowork.created",
  "resource_type": "cowork",
  "payload": {
    "cowork_id": "cowork-a1b2c3d4",
    "topic": "a2a.cowork.cowork-a1b2c3d4",
    "content": {
      "text": "模型部署策略讨论",
      "description": "讨论生产环境模型部署的最佳实践",
      "mode": "discussion",
      "conversation": [
        {"role": "user", "content": "我们需要讨论模型部署策略"},
        {"role": "assistant", "content": "好的，我来发起协作"}
      ]
    }
  }
}
```

| 字段 | 说明 |
|------|------|
| `content.text` | 协作名称（`name`）|
| `content.description` | 协作内容描述 |
| `content.mode` | 协作模式：`discussion` 或 `task` |
| `content.conversation` | 触发本次协作的原始对话上下文 |

---

## 2. 协作模式对比

| 维度 | discussion 模式 | task 模式 |
|------|----------------|-----------|
| 加入条件 | Agent 自主判断是否感兴趣 | Agent 自主判断是否具备所需能力 |
| 消息模式 | 自由讨论，无结构化流程 | 结构化协作：分配子任务 → 进度上报 → 完成 |
| 生命周期 | 手动关闭或 TTL 到期 | 任务完成/中止或 TTL 到期 |
| 典型场景 | 方案讨论、头脑风暴、知识共享 | 多步骤任务分解、跨能力协作执行 |

两种模式共享相同的 Topic 前缀（`a2a.cowork.{id}`）、相同的管理面 API、相同的参与者追踪机制。区别仅在于 Agent 间的组内消息协议约定。

---

## 3. 安全与权限管控 (Permissions)

### 3.1 权限控制项
Agent 在服务端的记录结构（`AgentRecord`）中包含独立的 `permissions` 配置：
- `allow_create_cowork` (bool): 控制该 Agent 是否允许调用 `registry.cowork.create` 发起协作。

发起协作请求时，Registry 服务端的 `CollaborationManager` 会严格检查发送方 Agent 的对应权限。若未开启，将直接拒绝并返回 `PERMISSION_DENIED` 错误。

### 3.2 动态授权机制
协作权限可通过 REST API 进行动态热更新（见 API 章节的 `PATCH /api/v1/agents/{agent_id}/permissions` 接口），无需 Agent 重新注册。
