# Registry 内部实现

## 1. MQ 适配器抽象层

为支持多种 MQ 后端，采用适配器模式（Python ABC）：

```python
from abc import ABC, abstractmethod
from typing import Callable

class MQAdapter(ABC):
    @abstractmethod
    async def connect(self, config: MQConfig) -> None: ...
    @abstractmethod
    async def disconnect(self) -> None: ...
    @abstractmethod
    async def publish(self, subject: str, data: bytes) -> None: ...
    @abstractmethod
    async def subscribe(self, subject: str, handler: Callable) -> "Subscription": ...
    @abstractmethod
    async def request(self, subject: str, data: bytes, timeout: float = 5.0) -> bytes: ...

class Subscription(ABC):
    @abstractmethod
    async def unsubscribe(self) -> None: ...
    @abstractmethod
    async def drain(self) -> None: ...
```

### 1.1 当前实现: NATS JetStream Adapter

```python
import nats
from nats.js import JetStreamContext

class NatsJetStreamAdapter(MQAdapter):
    def __init__(self):
        self._nc: nats.NATS | None = None
        self._js: JetStreamContext | None = None

    async def connect(self, config: MQConfig) -> None:
        self._nc = await nats.connect(servers=config.url, token=config.credentials.token if config.credentials else None)
        self._js = self._nc.jetstream()
        await self._js.add_stream(name=config.stream.name, subjects=config.stream.subjects, retention=config.stream.retention, max_age=config.stream.max_age)

    async def publish(self, subject: str, data: bytes) -> None:
        await self._js.publish(subject, data)

    async def subscribe(self, subject: str, handler: Callable) -> Subscription:
        sub = await self._nc.subscribe(subject, cb=handler)
        return NatsSubscription(sub)

    async def request(self, subject: str, data: bytes, timeout: float = 5.0) -> bytes:
        response = await self._nc.request(subject, data, timeout=timeout)
        return response.data

    async def disconnect(self) -> None:
        if self._nc:
            await self._nc.drain()
```

### 1.2 后续扩展

| MQ类型 | Adapter类 | Python 客户端 | 状态 |
|--------|-----------|--------------|------|
| NATS JetStream | `NatsJetStreamAdapter` | `nats-py` | ✅ 当前实现 |
| RabbitMQ | `RabbitMQAdapter` | `aio-pika` | 🔲 待实现 |
| Kafka | `KafkaAdapter` | `aiokafka` | 🔲 待实现 |

---

## 2. Registry 订阅的 Topic 列表

Registry 启动后订阅以下 NATS subject，按功能模块分组。

### 2.1 Agent 管理面（RegistryService）

| Subject | 默认值 | 处理器 | 说明 |
|---------|--------|--------|------|
| `agent_register` | `registry.agent.register` | `_on_register` | Agent 注册 |
| `agent_deregister` | `registry.agent.deregister` | `_on_deregister` | Agent 注销 |
| `agent_discover` | `registry.agent.discover` | `_on_discover` | Agent 发现/查询 |

### 2.2 心跳管理（HeartbeatManager）

| Subject | 默认值 | 处理器 | 说明 |
|---------|--------|--------|------|
| `agent_heartbeat` | `registry.agent.heartbeat` | `_on_heartbeat` | Agent 心跳上报 |

### 2.3 讨论组管理面（CollaborationManager）

| Subject | 默认值 | 处理器 | 说明 |
|---------|--------|--------|------|
| `discussion_create` | `registry.discussion.create` | `_on_discussion_create` | 创建讨论组 |
| `discussion_close` | `registry.discussion.close` | `_on_discussion_close` | 关闭讨论组 |
| `discussion_list` | `registry.discussion.list` | `_on_discussion_list` | 列出所有讨论组 |
| `discussion_get` | `registry.discussion.get` | `_on_discussion_get` | 查询讨论组详情 |

### 2.4 协作任务管理面（CollaborationManager）

| Subject | 默认值 | 处理器 | 说明 |
|---------|--------|--------|------|
| `cotask_create` | `registry.cotask.create` | `_on_cotask_create` | 创建协作任务 |
| `cotask_close` | `registry.cotask.close` | `_on_cotask_close` | 关闭协作任务 |
| `cotask_list` | `registry.cotask.list` | `_on_cotask_list` | 列出所有协作任务 |
| `cotask_get` | `registry.cotask.get` | `_on_cotask_get` | 查询协作任务详情 |

### 2.5 数据面通配符订阅（CollaborationManager）

| Subject 模式 | 处理器 | 处理的 action | 说明 |
|-------------|--------|--------------|------|
| `a2a.discussion.*` | `_on_discussion_message` | `join`、`leave` | 追踪讨论组参与者加入/离开 |
| `a2a.cotask.*` | `_on_cotask_message` | `join`、`leave` | 追踪协作任务参与者加入/离开 |

> **注意**：数据面通配符订阅虽然会收到发往对应 topic 的所有消息，但处理器只响应 `join`/`leave` 控制动作。`action="message"` 等 agent 间通信消息会在处理器入口处被过滤丢弃，同时对不存在的 `discussion_id`/`task_id` 的控制动作也会记录 warning 并忽略。

### 2.6 Egress 单播订阅（WebhookEgress，动态）

| Subject 模式 | 说明 |
|-------------|------|
| 每 agent 独立的单播 topic | Agent 注册时动态创建，用于向 agent 推送 registry 事件（如广播、任务分配通知等） |

### 2.7 Subject 默认值汇总

所有管理面 subject 均通过 `TopicsConfig`（`src/agent_registry/models/config.py`）统一配置，支持覆盖。

```
registry.agent.register
registry.agent.heartbeat
registry.agent.deregister
registry.agent.discover
registry.discussion.create
registry.discussion.close
registry.discussion.list
registry.discussion.get
registry.cotask.create
registry.cotask.close
registry.cotask.list
registry.cotask.get
a2a.discussion.*          # 通配符，数据面，仅处理控制动作
a2a.cotask.*              # 通配符，数据面，仅处理控制动作
```

---

## 3. Registry 内部存储

### 3.1 数据模型

```python
class AgentRecord(BaseModel):
    registration_id: str
    card: AgentCard
    topics: TopicAssignment
    group_ids: list[str] = []
    last_seen: datetime
    registered_at: datetime
    ttl: int  # ms

class GroupRecord(BaseModel):
    group_id: str
    topic: str
    criteria: GroupingCriteria
    members: list[str] = []  # agentId列表
```

### 3.2 存储策略

- **开发/单节点**: 内存存储 (dict) + NATS KV Store
- **生产/多节点**: 可扩展为 Redis / etcd 持久化存储

---

## 4. 错误处理与容错

| 场景 | 处理策略 |
|------|----------|
| MQ 连接失败 | 指数退避重连，最大重试间隔 30s |
| 注册消息格式错误 | 返回错误响应，记录日志，不中断服务 |
| Agent 心跳超时 | 标记 offline，广播离线事件，保留记录 30min 后清理 |
| Registry 重启 | Agent 检测到连接断开后自动重新注册 |
| 重复注册 | 幂等处理，更新已有记录，返回当前Topic分配 |
