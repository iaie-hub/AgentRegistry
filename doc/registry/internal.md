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

## 2. Registry 内部存储

### 2.1 数据模型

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

### 2.2 存储策略

- **开发/单节点**: 内存存储 (dict) + NATS KV Store
- **生产/多节点**: 可扩展为 Redis / etcd 持久化存储

---

## 3. 错误处理与容错

| 场景 | 处理策略 |
|------|----------|
| MQ 连接失败 | 指数退避重连，最大重试间隔 30s |
| 注册消息格式错误 | 返回错误响应，记录日志，不中断服务 |
| Agent 心跳超时 | 标记 offline，广播离线事件，保留记录 30min 后清理 |
| Registry 重启 | Agent 检测到连接断开后自动重新注册 |
| 重复注册 | 幂等处理，更新已有记录，返回当前Topic分配 |
