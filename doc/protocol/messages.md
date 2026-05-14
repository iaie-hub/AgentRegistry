# MQ 消息定义

本文档定义所有 Registry MQ 消息的完整 Payload 结构。所有消息均封装在 `RegistryEnvelope` 信封内（参见 [消息命名空间与 Topic 规范](../protocol/subjects.md)）。

## 1. Agent 注册消息

**Subject:** `registry.agent.register`
**模式:** Request-Reply（Agent 发送请求，Registry 回复响应）

**请求 Payload:**

```python
class AgentRegisterPayload(BaseModel):
    """registry.agent.register 请求体 — 即完整的 Agent Card"""
    # A2A 标准字段
    name: str
    description: str
    version: str = "1.0.0"
    url: str
    capabilities: AgentCapabilities = AgentCapabilities()
    skills: list[AgentSkill] = []
    defaultInputModes: list[str] = ["text/plain"]
    defaultOutputModes: list[str] = ["text/plain"]
    securitySchemes: Optional[dict[str, Any]] = None
    authentication: Optional[dict[str, Any]] = None
    icon: Optional[str] = None
    # Registry 扩展字段
    agent_id: str
    mac: str
    transport: TransportType = "mq"
    endpoint: Optional[str] = None
    status: AgentStatus = "online"
```

**响应 Payload:**

```python
class AgentRegisterResponse(BaseModel):
    """registry.agent.register 响应体"""
    success: bool
    registration_id: Optional[str] = None
    topics: Optional[TopicAssignment] = None
    ttl: int = 30000                     # ms
    error: Optional[str] = None
```

**完整消息示例 (请求):**

```json
{
  "message_id": "550e8400-e29b-41d4-a716-446655440000",
  "timestamp": "2026-05-13T10:30:00Z",
  "source": "aieiaas-resource",
  "action": "register",
  "resource_type": "agent",
  "payload": {
    "name": "IaaS 资源管理助手",
    "description": "管理虚拟机、网络、存储等 IaaS 基础设施资源",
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
        "description": "查询所有虚拟机或按状态过滤",
        "tags": ["vm", "query", "iaas"],
        "examples": ["列出所有运行中的虚拟机"],
        "inputModes": ["text/plain"],
        "outputModes": ["application/json"]
      }
    ],
    "agent_id": "aieiaas-resource",
    "mac": "AA:BB:CC:DD:EE:01",
    "transport": "mq",
    "status": "online"
  }
}
```

**完整消息示例 (响应):**

```json
{
  "message_id": "660f9500-f30c-52e5-b827-557766550001",
  "timestamp": "2026-05-13T10:30:01Z",
  "source": "registry-01",
  "action": "register_response",
  "resource_type": "agent",
  "payload": {
    "success": true,
    "registration_id": "reg-aieiaas-resource-20260513",
    "topics": {
      "unicast": "a2a.agent.unicast.aieiaas-resource",
      "multicast": ["a2a.agent.group.grp-a1b2c3d4e5f6"],
      "broadcast": "a2a.agent.broadcast.all"
    },
    "ttl": 30000
  }
}
```

## 2. Agent 心跳消息

**Subject:** `registry.agent.heartbeat`
**模式:** Fire-and-Forget（Agent 单向发送，无需响应）

**Payload:**

```python
class AgentHeartbeatPayload(BaseModel):
    """registry.agent.heartbeat 消息体"""
    agent_id: str
    status: AgentStatus
    load: Optional[AgentLoad] = None
```

**消息示例:**

```json
{
  "message_id": "770a0600-a41d-63f6-c938-668877660002",
  "timestamp": "2026-05-13T10:31:00Z",
  "source": "aieiaas-resource",
  "action": "heartbeat",
  "resource_type": "agent",
  "payload": {
    "agent_id": "aieiaas-resource",
    "status": "idle",
    "load": { "cpu": 0.35, "memory": 0.62, "active_task_count": 2 }
  }
}
```

## 3. Agent 注销消息

**Subject:** `registry.agent.deregister`
**模式:** Request-Reply

**请求 Payload:**

```python
class AgentDeregisterPayload(BaseModel):
    """registry.agent.deregister 请求体"""
    agent_id: str
    reason: Optional[str] = None         # 注销原因: shutdown, maintenance, error
```

**响应 Payload:**

```python
class AgentDeregisterResponse(BaseModel):
    """registry.agent.deregister 响应体"""
    success: bool
    error: Optional[str] = None
```

## 4. Agent 发现消息

**Subject:** `registry.agent.discover`
**模式:** Request-Reply

**请求 Payload:**

```python
class AgentDiscoverPayload(BaseModel):
    """registry.agent.discover 请求体"""
    filter_skills: Optional[list[str]] = None    # 按能力过滤
    filter_status: Optional[AgentStatus] = None  # 按状态过滤
    filter_mac: Optional[str] = None             # 按机器过滤
```

**响应 Payload:**

```python
class AgentDiscoverResponse(BaseModel):
    """registry.agent.discover 响应体"""
    agents: list[AgentRecord] = []
    total: int = 0
```

## 5. Agent 事件消息

**Subject:** `registry.agent.event.online` / `registry.agent.event.offline`
**模式:** Publish（Registry 广播，所有订阅者接收）

**Payload:**

```python
class AgentEventPayload(BaseModel):
    """registry.agent.event.* 事件体"""
    agent_id: str
    event: Literal["online", "offline"]
    topics: Optional[TopicAssignment] = None   # online 事件携带 Topic 信息
    reason: Optional[str] = None               # offline 事件携带原因
```

## 6. MCP 注册消息（后续扩展）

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

## 7. MCP 调用消息（后续扩展）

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

## 8. Skill 注册消息（后续扩展）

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

## 9. Skill 调用消息（后续扩展）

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
