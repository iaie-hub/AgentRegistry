# 协作场景

> [!NOTE]
> 本文档定义了 AgentRegistry 核心的协作通信协议规范。
> 关于此协议在 **OpenClaw (mas4s) 平台**上的具体集成链路、Skill 定义以及前端 UI 落地实施方案，请参阅 [OpenClaw 协作发起机制](../openclaw/cowork.md)。如果本协议规范与平台实现方案存在冲突，以 [cowork.md](../openclaw/cowork.md) 的最新工程设计为准。

当前 Agent 间的通信以单播为主（源 Agent 直接向目的 Agent 发送消息）。为支持更丰富的多 Agent 协作模式，Registry 额外提供 **通用讨论** 和 **协作任务 (Cowork)** 两种场景的 Topic 动态分配能力。

## 1. 通用讨论 (Discussion)

通用讨论允许 Agent 发起一个开放式话题，其他感兴趣的 Agent 自愿加入讨论组。

### 1.1 流程时序图

```mermaid
sequenceDiagram
    participant Agent1 as Agent1 (发起方)
    participant Registry as Agent Registry
    participant MQ as NATS
    participant Agent2 as Agent2 (参与方)
    participant AgentN as AgentN (其他)

    Note over Agent1: 希望发起关于"模型部署策略"的讨论

    Agent1->>Registry: registry.discussion.create<br/>{topic_name: "模型部署策略", description: "..."}
    Registry->>Registry: 检查 Agent1 权限
    Registry->>Registry: 生成 discussionId，分配 Topic
    Registry-->>Agent1: 返回 {topic: "a2a.discussion.deploy-strategy-01"}

    Agent1->>MQ: 订阅 a2a.discussion.deploy-strategy-01
    Agent1->>MQ: 发布到 a2a.agent.broadcast.all<br/>{action: "discussion.created",<br/> topic: "a2a.discussion.deploy-strategy-01",<br/> content: {text: "模型部署策略"}}

    MQ->>Agent2: 收到广播
    Agent2->>Agent2: 判断是否感兴趣
    Note over Agent2: 感兴趣 → 加入

    Agent2->>MQ: 订阅 a2a.discussion.deploy-strategy-01
    Agent2->>MQ: 发布到 a2a.discussion.deploy-strategy-01<br/>{action: "join", agent_id: "agent2", message: "我加入讨论"}

    MQ->>AgentN: 收到广播
    AgentN->>AgentN: 判断不感兴趣 → 忽略

    Note over Agent1, Agent2: 讨论组内自由交流
    Agent1->>MQ: 发布到 a2a.discussion.deploy-strategy-01<br/>{message: "我认为应该采用蓝绿部署..."}
    MQ->>Agent2: 收到讨论消息
    Agent2->>MQ: 发布到 a2a.discussion.deploy-strategy-01<br/>{message: "同意，但需要考虑GPU资源..."}
    MQ->>Agent1: 收到讨论消息
```

### 1.2 Registry 管理面消息

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.discussion.create` | Agent → Registry | 申请创建讨论组 |
| `registry.discussion.close` | Agent → Registry | 关闭讨论组 |
| `registry.discussion.list` | Any → Registry | 查询活跃的讨论组列表 |

### 1.3 创建讨论请求/响应

**请求 Payload:**

```python
class ConversationMessage(BaseModel):
    """对话消息条目，用于携带触发协作的原始对话上下文"""
    role: Literal["user", "assistant", "system"]  # 消息角色
    content: str                                   # 消息内容
    timestamp: Optional[datetime] = None           # 消息时间戳（可选）
    agent_id: Optional[str] = None                 # 发送方 Agent ID（可选）

class DiscussionCreatePayload(BaseModel):
    """registry.discussion.create 请求体"""
    topic_name: str                        # 讨论主题名称
    description: str                       # 讨论内容描述
    tags: list[str] = []                   # 讨论标签（便于其他 Agent 判断是否感兴趣）
    max_participants: Optional[int] = None # 最大参与人数（None=不限）
    ttl: Optional[int] = None              # 讨论组存活时间(ms)，None=手动关闭
    conversation: list[ConversationMessage] = []  # 触发本次讨论的原始对话内容，用于可视化
```

**响应 Payload:**

```python
class DiscussionCreateResponse(BaseModel):
    """registry.discussion.create 响应体"""
    success: bool
    discussion_id: Optional[str] = None
    topic: Optional[str] = None            # 分配的讨论 Topic: a2a.discussion.{discussionId}
    error: Optional[str] = None
```

### 1.4 讨论组内消息格式

```python
class DiscussionMessage(BaseModel):
    """a2a.discussion.{discussionId} 消息体"""
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent_id: str                          # 发送方 Agent ID
    action: Literal["join", "leave", "message", "conclude"]
    message: Optional[str] = None          # 消息内容
    metadata: Optional[dict[str, Any]] = None
```

### 1.5 广播通知格式（发起讨论）

Agent 创建讨论组后，Registry 通过 `a2a.agent.broadcast.all` 广播通知。`content` 字段携带完整的讨论上下文，供其他 Agent 自主判断是否感兴趣并加入：

```json
{
  "message_id": "...",
  "timestamp": 1784022000000,
  "source": "agent1",
  "seq": 1,
  "action": "discussion.created",
  "resource_type": "discussion",
  "payload": {
    "discussion_id": "deploy-strategy-01",
    "topic": "a2a.discussion.deploy-strategy-01",
    "content": {
      "text": "模型部署策略",
      "description": "讨论生产环境模型部署的最佳实践，包括蓝绿部署、金丝雀发布等方案",
      "tags": ["deployment", "model", "strategy"],
      "conversation": [
        {"role": "user", "content": "我们需要讨论模型部署策略"},
        {"role": "assistant", "content": "好的，我来发起一个讨论组"}
      ]
    }
  }
}
```

| 字段 | 说明 |
|------|------|
| `content.text` | 讨论主题名称（`topic_name`）|
| `content.description` | 讨论内容描述，帮助 Agent 判断话题相关性 |
| `content.tags` | 标签列表，可用于能力/兴趣匹配过滤 |
| `content.conversation` | 触发本次讨论的原始对话上下文，供 Agent 了解背景 |

---

## 2. 协作任务 (Cowork)

协作任务允许 Agent 发起一个需要多方协作完成的任务，具备所需能力的 Agent 加入协作组。

### 2.1 流程时序图

```mermaid
sequenceDiagram
    participant Agent1 as Agent1 (发起方)
    participant Registry as Agent Registry
    participant MQ as NATS
    participant Agent2 as Agent2 (协作方)
    participant AgentN as AgentN (其他)

    Note over Agent1: 需要协作完成"全栈部署"任务

    Agent1->>Registry: registry.cowork.create<br/>{task_name: "全栈部署", required_skills: ["vm", "model", "monitor"]}
    Registry->>Registry: 检查 Agent1 权限
    Registry->>Registry: 生成 taskId，分配 Topic
    Registry-->>Agent1: 返回 {topic: "a2a.cowork.fullstack-deploy-01"}

    Agent1->>MQ: 订阅 a2a.cowork.fullstack-deploy-01
    Agent1->>MQ: 发布到 a2a.agent.broadcast.all<br/>{action: "cowork.created",<br/> topic: "a2a.cowork.fullstack-deploy-01",<br/> content: {text: "全栈部署"}}

    MQ->>Agent2: 收到广播
    Agent2->>Agent2: 检查自身能力是否匹配 required_skills
    Note over Agent2: 具备 "vm" 能力 → 加入

    Agent2->>MQ: 订阅 a2a.cowork.fullstack-deploy-01
    Agent2->>MQ: 发布到 a2a.cowork.fullstack-deploy-01<br/>{action: "join", agent_id: "agent2",<br/> offered_skills: ["vm", "network"]}

    MQ->>AgentN: 收到广播
    AgentN->>AgentN: 不具备所需能力 → 忽略

    Note over Agent1, Agent2: 协作任务执行
    Agent1->>MQ: 发布到 a2a.cowork.fullstack-deploy-01<br/>{action: "assign", target: "agent2",<br/> sub_task: "创建 4C8G 虚拟机"}
    MQ->>Agent2: 收到子任务分配
    Agent2->>MQ: 发布到 a2a.cowork.fullstack-deploy-01<br/>{action: "progress", sub_task: "创建虚拟机",<br/> status: "completed", result: {...}}
    MQ->>Agent1: 收到子任务完成通知
```

### 2.2 Registry 管理面消息

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.cowork.create` | Agent → Registry | 申请创建协作任务 |
| `registry.cowork.close` | Agent → Registry | 关闭协作任务 |
| `registry.cowork.list` | Any → Registry | 查询活跃的协作任务列表 |

### 2.3 创建协作任务请求/响应

**请求 Payload:**

```python
class CoworkCreatePayload(BaseModel):
    """registry.cowork.create 请求体"""
    task_name: str                         # 协作任务名称
    description: str                       # 任务描述
    required_skills: list[str]             # 所需能力标签列表
    max_participants: Optional[int] = None # 最大协作人数
    ttl: Optional[int] = None              # 任务存活时间(ms)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    conversation: list[ConversationMessage] = []  # 触发本次协作任务的原始对话内容，用于可视化
```

**响应 Payload:**

```python
class CoworkCreateResponse(BaseModel):
    """registry.cowork.create 响应体"""
    success: bool
    task_id: Optional[str] = None
    topic: Optional[str] = None            # 分配的协作 Topic: a2a.cowork.{taskId}
    error: Optional[str] = None
```

### 2.4 协作任务内消息格式

```python
class CoworkMessage(BaseModel):
    """a2a.cowork.{taskId} 消息体"""
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent_id: str                          # 发送方 Agent ID
    action: Literal[
        "join",        # 加入协作
        "leave",       # 退出协作
        "assign",      # 分配子任务
        "progress",    # 进度上报
        "message",     # 自由消息
        "complete",    # 任务完成
        "abort"        # 任务中止
    ]
    # join 时携带
    offered_skills: Optional[list[str]] = None
    # assign 时携带
    target: Optional[str] = None           # 目标 Agent ID
    sub_task: Optional[str] = None         # 子任务描述
    # progress 时携带
    status: Optional[Literal["in_progress", "completed", "failed"]] = None
    result: Optional[dict[str, Any]] = None
    # 通用
    message: Optional[str] = None
```

### 2.5 广播通知格式（发起协作任务）

Agent 创建协作任务后，Registry 通过 `a2a.agent.broadcast.all` 广播通知。`content` 字段携带完整的任务上下文，供其他 Agent 自主判断是否具备所需能力并加入：

```json
{
  "message_id": "...",
  "timestamp": 1784022000000,
  "source": "agent1",
  "seq": 1,
  "action": "cowork.created",
  "resource_type": "cowork",
  "payload": {
    "task_id": "fullstack-deploy-01",
    "topic": "a2a.cowork.fullstack-deploy-01",
    "content": {
      "text": "全栈部署",
      "description": "完成一次完整的全栈应用部署，包括虚拟机创建、模型部署和监控配置",
      "required_skills": ["vm", "model", "monitor"],
      "conversation": [
        {"role": "user", "content": "帮我完成全栈部署任务"},
        {"role": "assistant", "content": "好的，我来发起协作任务"}
      ]
    }
  }
}
```

| 字段 | 说明 |
|------|------|
| `content.text` | 协作任务名称（`task_name`）|
| `content.description` | 任务内容描述，帮助 Agent 理解任务目标 |
| `content.required_skills` | 所需能力标签列表，Agent 据此判断自身是否具备加入条件 |
| `content.conversation` | 触发本次协作任务的原始对话上下文，供 Agent 了解背景 |

## 3. 安全与权限管控 (Permissions)

为了确保协作环境的有序性，Registry 实现了专门的 Agent 权限管控机制。

### 3.1 权限控制项
Agent 在服务端的记录结构（`AgentRecord`）中包含独立的 `permissions` 配置：
- `allow_create_discussion` (bool): 控制该 Agent 是否允许调用 `registry.discussion.create` 发起通用讨论。
- `allow_create_cowork` (bool): 控制该 Agent 是否允许调用 `registry.cowork.create` 发起协作任务。

发起协作请求时，Registry 服务端的 `CollaborationManager` 会严格检查发送方 Agent 的对应权限。若未开启，将直接拒绝并返回 `PERMISSION_DENIED` 错误。

### 3.2 动态授权机制
协作权限可通过 REST API 进行动态热更新（见 API 章节的 `PATCH /api/v1/agents/{agent_id}/permissions` 接口），无需 Agent 重新注册。

## 4. 协作场景对比

| 维度 | 通用讨论 (Discussion) | 协作任务 (Cowork) |
|------|----------------------|-------------------|
| Topic 前缀 | `a2a.discussion.{id}` | `a2a.cowork.{id}` |
| 加入条件 | Agent 自主判断是否感兴趣 | Agent 自主判断是否具备所需能力 |
| 消息模式 | 自由讨论，无结构化流程 | 结构化协作：分配子任务 → 进度上报 → 完成 |
| 生命周期 | 手动关闭或 TTL 到期 | 任务完成/中止或 TTL 到期 |
| 典型场景 | 方案讨论、头脑风暴、知识共享 | 多步骤任务分解、跨能力协作执行 |
| 广播内容 | `content.text` 话题名称 | `content.text` 任务名称 |
