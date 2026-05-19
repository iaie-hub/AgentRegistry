# 消息命名空间与 Topic 规范

## 1. Subject 命名规则

所有 Registry 相关的消息统一使用 `registry.` 前缀，按资源类型划分命名空间：

```
registry.{resource_type}.{action}
```

| 前缀 | 资源类型 | 说明 |
|------|----------|------|
| `registry.agent.*` | Agent | Agent 注册、心跳、注销等生命周期管理 |
| `registry.mcp.*` | MCP Server | MCP Server 注册、发现、反向代理（后续扩展） |
| `registry.skill.*` | Skill | Skill 注册、发现、调用路由（后续扩展） |

## 2. Agent 消息 Subject 列表

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.agent.register` | Agent → Registry | Agent 注册/更新请求 |
| `registry.agent.heartbeat` | Agent → Registry | Agent 心跳上报 |
| `registry.agent.deregister` | Agent → Registry | Agent 主动注销 |
| `registry.agent.discover` | Any → Registry | 查询已注册的 Agent 列表 |
| `registry.agent.event.online` | Registry → Broadcast | Agent 上线事件通知 |
| `registry.agent.event.offline` | Registry → Broadcast | Agent 离线事件通知 |

## 3. MCP 消息 Subject 列表（后续扩展）

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.mcp.register` | MCP Server → Registry | MCP Server 注册 |
| `registry.mcp.heartbeat` | MCP Server → Registry | MCP Server 心跳 |
| `registry.mcp.deregister` | MCP Server → Registry | MCP Server 注销 |
| `registry.mcp.discover` | Agent → Registry | 查询可用 MCP Server |
| `registry.mcp.invoke` | Agent → Registry (Proxy) | 通过 Registry 反向代理调用 MCP Tool |

## 4. Skill 消息 Subject 列表（后续扩展）

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.skill.register` | Provider → Registry | Skill 能力注册 |
| `registry.skill.heartbeat` | Provider → Registry | Skill Provider 心跳 |
| `registry.skill.deregister` | Provider → Registry | Skill 注销 |
| `registry.skill.discover` | Agent → Registry | 查询可用 Skill |
| `registry.skill.invoke` | Agent → Registry (Proxy) | 通过 Registry 反向代理调用 Skill |

## 5. 协作场景消息 Subject 列表

| Subject | 方向 | 说明 |
|---------|------|------|
| `registry.discussion.create` | Agent → Registry | 申请创建讨论组 |
| `registry.discussion.close` | Agent → Registry | 关闭讨论组 |
| `registry.discussion.list` | Any → Registry | 查询活跃的讨论组列表 |
| `registry.cowork.create` | Agent → Registry | 申请创建协作任务 |
| `registry.cowork.close` | Agent → Registry | 关闭协作任务 |
| `registry.cowork.list` | Any → Registry | 查询活跃的协作任务列表 |

## 6. 消息体通用信封格式

所有 Registry 消息遵循统一的信封结构：

```python
from pydantic import BaseModel, Field
from typing import Any, Optional
import time
import uuid

class RegistryEnvelope(BaseModel):
    """Registry 消息通用信封"""
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: int = Field(default_factory=lambda: int(time.time() * 1000))
    source: str                    # 发送方标识
    seq: int = Field(default=0)    # 消息序列号，用于幂等消费
    action: str                    # 动作类型: register, heartbeat, deregister, discover
    resource_type: str             # 资源类型: agent, mcp, skill
    payload: dict[str, Any]        # 具体业务数据（详见 ../registry/api_mq.md）
    reply_to: Optional[str] = None # 响应 subject（NATS request-reply 模式时自动填充）
```

## 7. Topic 命名规范

Registry 分配给 Agent 的通信 Topic 统一使用 `a2a.` 前缀，按通信模式和协作场景划分：

```
a2a.{scope}.{type}.{identifier}
```

**Agent 通信 Topic（点对点/组播/广播）：**

| 前缀 | 通信模式 | 说明 |
|------|----------|------|
| `a2a.agent.unicast.*` | 单播 | 点对点私有通信，与 Agent 唯一绑定 |
| `a2a.agent.group.*` | 组播 | 同能力 Agent 组内任务分发/负载均衡 |
| `a2a.agent.broadcast.*` | 广播 | 系统级全局通知 |

**协作场景 Topic（讨论/协作任务）：**

| 前缀 | 协作模式 | 说明 |
|------|----------|------|
| `a2a.discussion.*` | 通用讨论 | Agent 发起的开放式讨论组，感兴趣的 Agent 自愿加入 |
| `a2a.cowork.*` | 协作任务 | Agent 发起的协作任务，具备所需能力的 Agent 加入协作 |

**完整 Topic 列表：**

| Topic | 唯一性 | 用途 |
|-------|--------|------|
| `a2a.agent.unicast.{agentId}` | 全局唯一，与 Agent 一一绑定 | 向特定 Agent 发送专属指令或私有消息 |
| `a2a.agent.group.{groupId}` | 每组唯一 | 向同能力 Agent 组派发任务 |
| `a2a.agent.broadcast.all` | 全局固定 | 系统级通知、心跳探测、全局事件 |
| `a2a.discussion.{discussionId}` | 每讨论组唯一 | 通用讨论组内消息交换 |
| `a2a.cowork.{taskId}` | 每协作任务唯一 | 协作任务组内消息交换 |

**命名空间对比：**

| 命名空间 | 用途 | 方向 |
|----------|------|------|
| `registry.*` | Registry 管理面消息（注册、心跳、发现） | Agent ↔ Registry |
| `a2a.agent.*` | Agent 间数据面通信（单播任务、结果） | Agent ↔ Agent |
| `a2a.discussion.*` | 通用讨论组通信 | Agent ↔ Agent (多对多) |
| `a2a.cowork.*` | 协作任务组通信 | Agent ↔ Agent (多对多) |

> **设计原则**：管理面（registry）与数据面（a2a）分离。Registry 负责注册和 Topic 分配，Agent 间的实际业务通信走 `a2a.*` 命名空间，互不干扰。

## 8. Topic 分配方案

### 8.1 Topic 类型总览

| Topic类型 | 命名规则 | 唯一性 | 用途 |
|-----------|----------|--------|------|
| 单播 (Unicast) | `a2a.agent.unicast.{agentId}` | 全局唯一，与Agent一一绑定 | 点对点私有通信 |
| 组播 (Multicast) | `a2a.agent.group.{groupId}` | 每组唯一 | 同能力Agent间的任务分发/负载均衡 |
| 广播 (Broadcast) | `a2a.agent.broadcast.all` | 全局固定 | 系统级通知、心跳探测、全局事件 |

### 8.2 单播Topic

- **规则**: 与 Agent 唯一绑定，全局绝对唯一
- **命名**: `a2a.agent.unicast.{agentId}`
- **示例**: `a2a.agent.unicast.aieiaas-resource`
- **用途**: 其他 Agent 或组件向该特定 Agent 发送专属指令或私有消息

```python
def allocate_unicast_topic(agent_id: str) -> str:
    return f"a2a.agent.unicast.{agent_id}"
```

### 8.3 组播Topic

- **规则**: Registry 根据 Agent 的能力（依据 skill tags 和 mac）进行动态分组，每组对应一个组播 Topic
- **命名**: `a2a.agent.group.{groupId}`
- **分组算法**: 基于 Agent Card 中所有 skill 的 tags 集合 + mac 地址计算 groupId

```python
import hashlib

class GroupingCriteria(BaseModel):
    skill_tags: list[str]   # 从 Agent Card skills[].tags 聚合去重
    mac: str                # Agent所在机器MAC地址

def extract_skill_tags(card: AgentCard) -> list[str]:
    """从 Agent Card 的 skills 中提取所有唯一 tags"""
    tags = set()
    for skill in card.skills:
        tags.update(skill.tags)
    return sorted(tags)

def compute_group_id(criteria: GroupingCriteria) -> str:
    """按skill tags排序后拼接，结合mac生成确定性groupId"""
    tag_key = ":".join(sorted(criteria.skill_tags))
    group_seed = f"{tag_key}@{criteria.mac}"
    hash_hex = hashlib.sha256(group_seed.encode()).hexdigest()[:12]
    return f"grp-{hash_hex}"

def allocate_multicast_topic(group_id: str) -> str:
    return f"a2a.agent.group.{group_id}"
```

**分组示例**:

| Agent | Skills | MAC | GroupId | 组播Topic |
|-------|--------|-----|---------|-----------|
| aieiaas-resource-01 | [vm, network] | AA:BB:CC:01 | grp-vm-net-01 | a2a.agent.group.grp-vm-net-01 |
| aieiaas-resource-02 | [vm, network] | AA:BB:CC:01 | grp-vm-net-01 | a2a.agent.group.grp-vm-net-01 |
| aieiaas-model-01 | [model, inference] | AA:BB:CC:02 | grp-model-02 | a2a.agent.group.grp-model-02 |

### 8.4 广播Topic

- **规则**: 系统全局固定
- **命名**: `a2a.agent.broadcast.all`
- **用途**: 系统级通知、心跳探测、全局配置变更广播

## 9. NATS Stream 配置

Registry 管理的 JetStream Stream 需覆盖 `registry.>` 和 `a2a.>` 两个命名空间：

```yaml
stream:
  name: AGENT_REGISTRY
  subjects:
    - "registry.>"       # 覆盖所有 registry 管理面消息
    - "a2a.>"            # 覆盖所有 a2a 数据面消息
  retention: limits
  max_age: 86400  # 24h
```
