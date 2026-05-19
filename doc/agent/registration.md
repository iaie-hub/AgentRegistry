# Agent 注册与心跳

## 1. Registry 启动流程

```mermaid
sequenceDiagram
    participant Registry as Agent Registry
    participant Config as 配置文件
    participant MQ as NATS JetStream
    participant Agent as Agent调度器

    Registry->>Config: 1. 读取MQ配置
    Config-->>Registry: 返回连接参数(url, credentials, stream)
    Registry->>MQ: 2. 连接MQ并侦听注册Topic (registry.agent.register)
    MQ-->>Registry: 连接成功，开始侦听

    Agent->>MQ: 发送注册消息到 registry.agent.register
    MQ->>Registry: 3. 转发注册消息

    alt Agent已注册
        Registry->>Registry: 增量更新Agent状态和能力
    else Agent未注册
        Registry->>Registry: 创建新Agent记录
    end

    Registry->>Registry: 4. 分配Topic (单播/组播/广播)
    Registry->>MQ: 发送注册响应到Agent的reply topic
    MQ->>Agent: 返回分配的Topic列表
```

### 1.1 步骤详解

#### Step 1: 读取MQ配置

Registry 启动时读取 MQ 配置，当前采用 NATS JetStream，后续扩展支持 RabbitMQ 和 Kafka。

```python
from pydantic import BaseModel
from typing import Optional, Literal

class StreamConfig(BaseModel):
    name: str = "AGENT_REGISTRY"
    subjects: list[str] = ["registry.>"]
    retention: Literal["limits", "interest", "workqueue"] = "limits"
    max_age: int = 86400  # 24h in seconds

class MQCredentials(BaseModel):
    user: Optional[str] = None
    password: Optional[str] = None
    token: Optional[str] = None

class MQConfig(BaseModel):
    type: Literal["nats", "rabbitmq", "kafka"] = "nats"
    url: str = "nats://localhost:4222"
    credentials: Optional[MQCredentials] = None
    stream: StreamConfig = StreamConfig()
```

配置文件示例 (`config/registry.yaml`)：

```yaml
mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: ${NATS_TOKEN}
  stream:
    name: AGENT_REGISTRY
    subjects:
      - "registry.>"
    retention: limits
    max_age: 86400  # 24h in seconds
```

#### Step 2: 侦听Agent注册Topic

Registry 连接 MQ 后，订阅全局注册 Topic：

- **注册请求 Topic**: `registry.agent.register`
- **心跳 Topic**: `registry.agent.heartbeat`
- **注销 Topic**: `registry.agent.deregister`

#### Step 3: 处理Agent注册消息

收到注册消息后执行以下逻辑：

```
收到注册消息
    │
    ├─ 提取 Agent Card (agentId, skills, mac, metadata)
    │
    ├─ 查询 Registry 存储
    │     │
    │     ├─ 已注册 → 增量更新
    │     │     ├─ 更新 status (online/idle/busy)
    │     │     ├─ 合并 skills 列表
    │     │     ├─ 更新 lastSeen 时间戳
    │     │     └─ 重新评估分组（若能力变化）
    │     │
    │     └─ 未注册 → 新建记录
    │           ├─ 生成唯一注册ID
    │           ├─ 存储 Agent Card
    │           ├─ 计算分组归属
    │           └─ 标记 status = online
    │
    └─ 进入 Step 4: 分配Topic
```

#### Step 4: 分配通信Topic

注册成功后，Registry 为 Agent 分配三类 Topic 并返回。详见 [Topic 分配方案](../protocol/subjects.md)。

---

## 2. Agent 注册交互时序图

```mermaid
sequenceDiagram
    participant Agent as Agent调度器
    participant MQ as NATS JetStream
    participant Registry as Agent Registry

    Note over Agent: Agent启动，完成本地初始化

    Agent->>Agent: 构建 Agent Card
    Agent->>MQ: 发布注册请求到 registry.agent.register<br/>(携带reply subject)
    MQ->>Registry: 转发注册消息

    Registry->>Registry: 验证 Agent Card
    Registry->>Registry: 检查是否已注册

    alt 新Agent
        Registry->>Registry: 创建记录 + 计算分组
    else 已注册
        Registry->>Registry: 增量更新状态和能力
    end

    Registry->>Registry: 分配 Topic (单播/组播/广播)
    Registry->>MQ: 发送注册响应到 Agent 的 reply subject
    MQ->>Agent: 返回 Topic 列表

    Agent->>MQ: 订阅单播Topic: a2a.agent.unicast.{agentId}
    Agent->>MQ: 订阅组播Topic: a2a.agent.group.{groupId}
    Agent->>MQ: 订阅广播Topic: a2a.agent.broadcast.all

    Note over Agent: Agent正式加入A2A通信网络
```

## 3. Agent Card 数据结构

Agent Card 遵循 A2A（Agent-to-Agent）协议规范，是一份标准化的 JSON 自描述清单，用于向外部智能体声明 **"我是谁、我能做什么、如何访问我"** 三大核心信息。

### 3.1 设计原则

| 原则 | 具体含义 |
|------|----------|
| **身份可识别** | 明确 agent 的名称、描述、版本、提供方 |
| **能力可发现** | 通过技能（Skills）列表详细说明可执行的任务，包括 ID、描述、示例问法 |
| **入口可访问** | 指定服务端点 URL、支持的传输协议、认证方式 |
| **交互可协商** | 声明支持的能力特征（如流式响应、长时运行）、默认输入输出模态 |

### 3.2 核心字段定义

| 字段 | 类型 | 必填 | 描述 |
|------|------|------|------|
| `name` | string | ✅ | 智能体名称 |
| `description` | string | ✅ | 智能体能力的自然语言描述 |
| `version` | string | ✅ | 语义化版本号 |
| `url` | string | ✅ | A2A 服务端点地址 |
| `capabilities` | object | ✅ | 支持的能力标志 |
| `skills` | array | ✅ | 技能列表（AgentSkill 对象数组） |
| `defaultInputModes` | array | ❌ | 默认输入媒体类型，如 `["text/plain"]` |
| `defaultOutputModes` | array | ❌ | 默认输出媒体类型 |
| `securitySchemes` | object | ❌ | 认证方式配置（apiKey、oauth2 等） |
| `authentication` | object | ❌ | 简化的认证方案声明 |
| `icon` | string | ❌ | 智能体图标 URL |

**Registry 扩展字段（非 A2A 标准，用于 Registry 内部管理）：**

| 字段 | 类型 | 必填 | 描述 |
|------|------|------|------|
| `agent_id` | string | ✅ | Agent 唯一标识（Registry 内部索引键） |
| `mac` | string | ✅ | 所在机器 MAC 地址（用于分组） |
| `transport` | string | ✅ | 传输协议: `"mq"` / `"http"` |
| `endpoint` | string | 条件 | transport=http 时必填，Webhook 回调地址 |
| `status` | string | ❌ | 当前状态: online / idle / busy / offline |

### 3.3 技能（AgentSkill）子结构

| 字段 | 类型 | 描述 |
|------|------|------|
| `id` | string | 唯一标识符，推荐格式 `{agent_name}-{skill_name}` |
| `name` | string | 人类可读的技能名称 |
| `description` | string | 技能功能的详细说明 |
| `tags` | array | 分类/发现关键词 |
| `examples` | array | 示例提示词或使用场景 |
| `inputModes` | array | 支持的输入媒体类型 |
| `outputModes` | array | 支持的输出媒体类型 |

### 3.4 能力标志（capabilities）

| 标志 | 类型 | 描述 |
|------|------|------|
| `streaming` | boolean | 是否支持流式响应（SSE） |
| `pushNotifications` | boolean | 是否支持推送通知 |
| `longRunningOperations` | boolean | 是否支持长时运行任务 |
| `stateTransitionHistory` | boolean | 是否保留状态转换历史 |

### 3.5 Pydantic 模型定义

```python
from pydantic import BaseModel, Field
from typing import Optional, Literal, Any
from datetime import datetime

AgentStatus = Literal["online", "idle", "busy", "offline"]
TransportType = Literal["mq", "http"]


class AgentSkill(BaseModel):
    """A2A 技能定义"""
    id: str                                    # 唯一标识: {agent_name}-{skill_name}
    name: str                                  # 人类可读名称
    description: str                           # 技能功能详细说明
    tags: list[str] = []                       # 分类/发现关键词
    examples: list[str] = []                   # 示例提示词
    inputModes: list[str] = ["text/plain"]     # 支持的输入媒体类型
    outputModes: list[str] = ["text/plain"]    # 支持的输出媒体类型


class AgentCapabilities(BaseModel):
    """A2A 能力标志"""
    streaming: bool = False                    # 是否支持流式响应
    pushNotifications: bool = False            # 是否支持推送通知
    longRunningOperations: bool = False        # 是否支持长时运行任务
    stateTransitionHistory: bool = False       # 是否保留状态转换历史


class AgentCard(BaseModel):
    """
    A2A 协议 Agent Card — 智能体的数字名片
    遵循 A2A 标准 + Registry 扩展字段
    """
    # === A2A 标准字段 ===
    name: str                                  # 智能体名称
    description: str                           # 能力的自然语言描述
    version: str = "1.0.0"                     # 语义化版本号
    url: str                                   # A2A 服务端点地址
    capabilities: AgentCapabilities = AgentCapabilities()
    skills: list[AgentSkill] = []              # 技能列表
    defaultInputModes: list[str] = ["text/plain"]
    defaultOutputModes: list[str] = ["text/plain"]
    securitySchemes: Optional[dict[str, Any]] = None
    authentication: Optional[dict[str, Any]] = None
    icon: Optional[str] = None

    # === Registry 扩展字段 ===
    agent_id: str                              # Agent 唯一标识（Registry 索引键）
    mac: str                                   # 所在机器 MAC 地址（用于分组）
    transport: TransportType = "mq"            # 传输协议: mq / http
    endpoint: Optional[str] = None             # transport=http 时的 Webhook 回调地址
    status: AgentStatus = "online"             # 当前状态
    timestamp: datetime = Field(default_factory=datetime.utcnow)
```

**transport 字段说明：**
- `"mq"` — Agent 原生支持 MQ，注册后直接订阅分配的 Topic（原生接入）
- `"http"` — Agent 仅支持 HTTP，需声明 `endpoint` 作为 Webhook 回调地址（桥接接入）。当有消息发往该 Agent 的 Topic 时，Registry 的 Egress 组件自动将 MQ 消息转为 HTTP POST 推送至 endpoint

### 3.6 Agent Card 完整 JSON 示例

**示例 1: IaaS 资源管理 Agent（MQ 原生接入）**

```json
{
  "name": "IaaS 资源管理助手",
  "description": "管理虚拟机、网络、存储等 IaaS 基础设施资源，支持创建、查询、启停等操作",
  "version": "1.0.0",
  "url": "nats://a2a.agent.unicast.aieiaas-resource",
  "capabilities": {
    "streaming": false,
    "pushNotifications": true,
    "longRunningOperations": true,
    "stateTransitionHistory": false
  },
  "defaultInputModes": ["text/plain", "application/json"],
  "defaultOutputModes": ["application/json"],
  "skills": [
    {
      "id": "aieiaas-resource-list_vms",
      "name": "查询虚拟机列表",
      "description": "查询所有虚拟机或按状态过滤，返回虚拟机详细信息列表",
      "tags": ["vm", "query", "iaas"],
      "examples": ["列出所有运行中的虚拟机", "查看可用的云主机", "有哪些机器在跑？"],
      "inputModes": ["text/plain"],
      "outputModes": ["application/json"]
    },
    {
      "id": "aieiaas-resource-create_vm",
      "name": "创建虚拟机",
      "description": "根据指定的镜像和规格创建一台新的虚拟机实例",
      "tags": ["vm", "create", "iaas"],
      "examples": ["用 Ubuntu 22.04 创建一台 4C8G 的虚拟机", "帮我开一台新机器"],
      "inputModes": ["text/plain", "application/json"],
      "outputModes": ["application/json"]
    }
  ],
  "agent_id": "aieiaas-resource",
  "mac": "AA:BB:CC:DD:EE:01",
  "transport": "mq",
  "status": "online"
}
```

**示例 2: 传统监控 Agent（HTTP 接入）**

```json
{
  "name": "Legacy 监控告警助手",
  "description": "对接传统监控系统，提供指标查询、告警规则管理和告警事件处理能力",
  "version": "2.1.0",
  "url": "http://192.168.1.200:9090/a2a",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false,
    "longRunningOperations": false,
    "stateTransitionHistory": false
  },
  "skills": [
    {
      "id": "legacy-monitor-query_metrics",
      "name": "查询监控指标",
      "tags": ["monitoring", "metrics", "query"]
    }
  ],
  "agent_id": "legacy-monitor",
  "mac": "AA:BB:CC:DD:EE:02",
  "transport": "http",
  "endpoint": "http://192.168.1.200:9090/task",
  "status": "online"
}
```

### 3.7 Python 构造示例

```python
from agent_registry.models import AgentCard, AgentSkill, AgentCapabilities

# 定义技能
list_vms = AgentSkill(
    id="aieiaas-resource-list_vms",
    name="查询虚拟机列表",
    description="查询所有虚拟机或按状态过滤",
    tags=["vm", "query", "iaas"],
    examples=["列出所有运行中的虚拟机", "查看可用的云主机"],
    inputModes=["text/plain"],
    outputModes=["application/json"],
)

# 组装 Agent Card
card = AgentCard(
    name="IaaS 资源管理助手",
    description="管理虚拟机、网络、存储等 IaaS 基础设施资源",
    version="1.0.0",
    url="nats://a2a.agent.unicast.aieiaas-resource",
    capabilities=AgentCapabilities(
        streaming=False,
        pushNotifications=True,
        longRunningOperations=True,
    ),
    skills=[list_vms],
    agent_id="aieiaas-resource",
    mac="AA:BB:CC:DD:EE:01",
    transport="mq",
    status="online",
)

# 序列化为 JSON 用于注册
register_payload = card.model_dump_json(indent=2)
```

### 3.8 Agent Card 发现流程

Agent Card 注册到 Registry 后，其他智能体通过标准流程发现和调用：

```python
import nats
import json

async def discover_agents_by_skill(nc, tag: str) -> list[dict]:
    """通过技能标签发现 Agent"""
    payload = json.dumps({
        "message_id": str(uuid.uuid4()),
        "source": "orchestrator",
  "seq": 1,
        "action": "discover",
        "resource_type": "agent",
        "payload": {"filter_skills": [tag]}
    }).encode()

    response = await nc.request("registry.agent.discover", payload, timeout=5.0)
    result = json.loads(response.data)
    return result["payload"]["agents"]
```

## 4. 注册请求/响应协议

**注册请求** (Agent → Registry):

```python
class AgentRegisterPayload(BaseModel):
    """
    实际请求时平铺 AgentCard 的所有字段（见 3.5 节）
    """
    name: str
    description: str
    version: str
    url: str
    capabilities: AgentCapabilities
    skills: list[AgentSkill]
    # ... (其他 A2A 标准字段)
    
    agent_id: str
    mac: str
    transport: TransportType
    endpoint: Optional[str]
    status: AgentStatus
```

**注册响应** (Registry → Agent):

```python
class TopicAssignment(BaseModel):
    unicast: str                    # 分配的单播Topic
    multicast: list[str]            # 分配的组播Topic列表
    broadcast: str                  # 广播Topic

class RegisterResponse(BaseModel):
    success: bool
    registration_id: Optional[str] = None
    topics: Optional[TopicAssignment] = None
    ttl: int = 30000                # 注册有效期(ms)，需在TTL内发送心跳续约
    error: Optional[str] = None
```

## 5. Agent 侦听流程

Agent 收到注册响应后，立即建立对分配 Topic 的订阅：

```python
import nats

async def on_registration_success(response: RegisterResponse, nc: nats.NATS):
    topics = response.topics

    # 订阅单播Topic - 接收点对点消息
    await nc.subscribe(topics.unicast, cb=handle_unicast_message)

    # 订阅组播Topic - 接收组内任务分发
    for multicast_topic in topics.multicast:
        await nc.subscribe(multicast_topic, cb=handle_multicast_message)

    # 订阅广播Topic - 接收系统级通知
    await nc.subscribe(topics.broadcast, cb=handle_broadcast_message)

    # 启动心跳定时器
    asyncio.create_task(heartbeat_loop(nc, response.ttl))
```

---

## 6. 心跳与健康检查

### 6.1 心跳机制

Agent 注册成功后需定期发送心跳，维持注册状态有效：

```mermaid
sequenceDiagram
    participant Agent as Agent
    participant MQ as NATS
    participant Registry as Registry

    loop 每 TTL/3 间隔
        Agent->>MQ: 发送心跳到 registry.agent.heartbeat
        MQ->>Registry: 转发心跳
        Registry->>Registry: 更新 lastSeen 时间戳
    end

    Note over Registry: 若超过 TTL 未收到心跳
    Registry->>Registry: 标记 Agent 为 offline
    Registry->>MQ: 广播 Agent 离线事件
```

### 6.2 心跳消息结构

```python
class AgentLoad(BaseModel):
    cpu: float = 0.0
    memory: float = 0.0
    active_task_count: int = 0

class HeartbeatMessage(BaseModel):
    action: Literal["heartbeat"] = "heartbeat"
    agent_id: str
    status: AgentStatus
    load: Optional[AgentLoad] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
```
