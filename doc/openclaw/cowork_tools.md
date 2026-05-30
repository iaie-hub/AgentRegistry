# OpenClaw 协作工具参考手册

> [!NOTE]
> 本文档描述 mas4s Web UI 用户可通过自然语言对话触发的四个协作工具的参数、返回值及 NATS 信封格式。
> 关于协作发起机制的整体架构，请参阅 [协作发起机制](./cowork.md)。
> 关于协作全生命周期分析，请参阅 [协作全生命周期](./cowork_lifecycle.md)。

---

## 用户触发方式

mas4s Web UI 用户通过**自然语言对话**触发，Agent 根据注册的工具（Channel Tools）自动识别意图并调用对应的 NATS API。所有通信均走 NATS MQ 数据面，不依赖 HTTP API。

### 注册工具总览

工具通过 `extensions/agent-registry/index.ts` 的 `registerFull` 回调注册到 OpenClaw 插件系统，Agent 的 LLM 在 tool list 中可直接看到并调用。

| 工具名 | 标签 | NATS Subject | 通信模式 |
|--------|------|--------------|----------|
| `discover_agents` | Discover Agents | `registry.agent.discover` | Request-Reply |
| `send_message_to_agent` | Send Message to Agent | `a2a.agent.unicast.{targetAgentId}` | Publish (异步回复) |
| `create_cowork` | Create Collaboration | `registry.cowork.create` | Request-Reply |
| `send_cowork_message` | Send Cowork Message | `a2a.cowork.{coworkId}` | Publish (fire-and-forget) |

---

### 工具 1：`discover_agents`

**描述：** 发现 AgentRegistry 中已注册的其他 Agent，返回在线 Agent 列表及其技能信息。

**触发条件：**
- 用户询问有哪些 Agent 可用或在线
- 用户想知道哪些 Agent 具备特定技能
- Agent 需要在发送消息或发起协作前查找目标
- 用户说："有哪些Agent在线"、"谁能帮忙"、"查找Agent"、"列出所有Agent"

**参数：**

```json
{
  "type": "object",
  "properties": {
    "filter_skills": {
      "type": "array",
      "items": { "type": "string" },
      "description": "按技能标签过滤（AND 逻辑，Agent 须具备所有指定标签）"
    },
    "filter_status": {
      "type": "string",
      "enum": ["online", "idle", "busy", "offline"],
      "description": "按 Agent 状态过滤，省略则返回所有状态"
    }
  },
  "required": []
}
```

**返回示例：**

```json
{
  "total": 2,
  "agents": [
    {
      "agent_id": "agent-002",
      "name": "网络运维助手",
      "description": "管理网络设备和防火墙规则",
      "status": "online",
      "skills": [{ "id": "network", "name": "网络管理", "description": "...", "tags": ["network", "firewall"] }]
    }
  ]
}
```

---

### 工具 2：`send_message_to_agent`

**描述：** 向指定 Agent 发送点对点单播消息。消息立即发布，不同步等待回复。目标 Agent 的响应通过发起方的 unicast 订阅异步接收。

**触发条件：**
- 用户明确要求向某个 Agent 发送消息
- Agent 决定将子任务委派给专业 Agent
- Agent 需要向特定 Agent 请求信息
- 需要向特定 Agent 发送通知
- 用户说："发消息给XX"、"告诉Agent"、"让XX帮忙"、"委派任务给"

**前置条件：** 必须知道目标 Agent 的 `agent_id`。如不确定，先调用 `discover_agents` 查找。

**参数：**

```json
{
  "type": "object",
  "properties": {
    "target_agent_id": {
      "type": "string",
      "description": "目标 Agent 的注册 ID（如 \"agent-002\"）"
    },
    "text": {
      "type": "string",
      "description": "要发送的消息内容"
    },
    "action": {
      "type": "string",
      "description": "可选的信封 action 标签，默认 \"message\""
    }
  },
  "required": ["target_agent_id", "text"]
}
```

**返回示例：**

```json
{
  "success": true,
  "message_id": "550e8400-e29b-41d4-a716-446655440000",
  "target_agent_id": "agent-002",
  "note": "Message published. The target agent's reply will arrive asynchronously."
}
```

**异步回复机制：** 信封的 `reply_to` 设置为发起方自身的 unicast subject（`a2a.agent.unicast.{agentId}`），目标 Agent 读取该字段后将回复发布到此 subject，由 MessageRouter 自动路由到 AgentSession。

---

### 工具 3：`create_cowork`

**描述：** 发起多方协作会话。其他 Agent 通过广播收到通知后，由各自的 Arbiter 自主决策是否加入。

**触发条件：**
- 问题超出当前 Agent 的能力范围，需要多方协作
- 话题复杂度需要集体推理
- 用户明确请求发起讨论或协作
- 任务需要当前 Agent 不具备的技能组合
- 用户说："帮我发起讨论"、"召集大家"、"多人协作"、"发起协作"、"召集其他Agent"

**参数：**

```json
{
  "type": "object",
  "properties": {
    "name": {
      "type": "string",
      "description": "协作名称（≤80 字符）"
    },
    "description": {
      "type": "string",
      "description": "协作上下文和目标的详细描述"
    },
    "conversation": {
      "type": "array",
      "items": { "type": "string" },
      "description": "近期对话片段，为其他 Agent 提供上下文"
    }
  },
  "required": ["name"]
}
```

**返回示例：**

```json
{
  "success": true,
  "cowork_id": "cowork-a1b2c3d4",
  "topic": "a2a.cowork.cowork-a1b2c3d4",
  "note": "Collaboration created. Other agents are being notified and will join if they can help."
}
```

**权限要求：** Agent 在 Registry 中须具有 `allow_create_cowork` 权限。

---

### 工具 4：`send_cowork_message`

**描述：** 向已有的协作会话主动发送消息。消息发布到协作 topic（`a2a.cowork.{coworkId}`），所有参与该协作的 Agent 都会收到。

**触发条件：**
- 创建协作后需要发送第一条讨论消息
- 在协作过程中主动提出新问题或分配子任务
- 发送中间结论或状态更新
- 用户说："在协作中发消息"、"告诉协作组"、"通知参与者"

**前置条件：** 必须持有有效的 `cowork_id`（来自 `create_cowork` 返回值或已加入的协作）。

**参数：**

```json
{
  "type": "object",
  "properties": {
    "cowork_id": {
      "type": "string",
      "description": "协作会话的 cowork_id（如 \"cowork-a1b2c3d4\"）"
    },
    "message": {
      "type": "string",
      "description": "要发送的消息内容"
    },
    "action": {
      "type": "string",
      "description": "可选的信封 action 标签，默认 \"message\""
    }
  },
  "required": ["cowork_id", "message"]
}
```

**返回示例：**

```json
{
  "success": true,
  "message_id": "660e8400-e29b-41d4-a716-446655440000",
  "cowork_id": "cowork-a1b2c3d4",
  "note": "Message published to the collaboration topic. All participating agents will receive it."
}
```

**通信模式：** Fire-and-forget publish。消息发布到 `a2a.cowork.{coworkId}`，所有订阅该 topic 的 Agent 均会收到。无 reply_to，因为协作通信是多播模式——响应也发布在同一 topic 上。

**NATS 消息格式（完整信封）：**

```json
{
  "message_id": "660e8400-e29b-41d4-a716-446655440000",
  "request_id": "770e8400-e29b-41d4-a716-446655440001",
  "message_type": "req",
  "timestamp": 1716451200000,
  "source": "agent-registry-claw-acde48001122",
  "session": "agent:cowork:group:mas-xxx",
  "seq": 0,
  "action": "message",
  "resource_type": "cowork",
  "payload": {
    "action": "message",
    "agent_id": "agent-registry-claw-acde48001122",
    "message": "我认为应该选择 Qwen2-72B 模型，它在推理性能和显存占用之间有较好的平衡"
  },
  "reply_to": null
}
```

**信封字段说明：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `message_id` | UUID v4 | 消息唯一标识，自动生成 |
| `request_id` | UUID v4 | 请求追踪 ID，自动生成 |
| `message_type` | `"req"` | 固定为 `req`（请求类型） |
| `timestamp` | number | Unix epoch 毫秒时间戳，自动生成 |
| `source` | string | 发送方的 agentId（从 channel 注册时获取） |
| `session` | string \| null | 发送方当前的 session key（可选） |
| `seq` | number | 序列号，固定为 `0`（非会话级联，无需递增） |
| `action` | string | 信封动作标签，默认 `"message"`，可通过工具参数 `action` 覆盖 |
| `resource_type` | `"cowork"` | 固定为 `cowork` |
| `payload` | object | 业务载荷（见下方） |
| `reply_to` | null | 固定为 `null`（多播模式，无需单独回复地址） |

**Payload 字段说明：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `payload.action` | string | 消息动作，固定为 `"message"` |
| `payload.agent_id` | string | 发送方的 agentId（冗余，便于接收方快速识别来源） |
| `payload.message` | string | 消息正文内容 |

**NATS Subject：** `a2a.cowork.{coworkId}`（如 `a2a.cowork.cowork-a1b2c3d4`）

---

### 工具注册实现

```text
extensions/agent-registry/
├── index.ts                    # registerFull → api.registerTool() 注册四个工具
├── src/tools.ts                # 工具定义 + runtime bridge（setAgentRegistryToolRuntime）
├── src/channel.ts              # startAccount 中设置 bridge，teardown 中清理
├── src/cowork-initiator.ts     # createCowork NATS 封装
├── src/cowork-sender.ts        # sendCoworkMessage NATS 封装
├── src/agent-discovery.ts      # discoverAgents NATS 封装
└── src/unicast-sender.ts       # sendMessage NATS 封装
```

**工作原理：**

```text
Agent LLM 决策调用 discover_agents
  → OpenClaw tool dispatch → tools.ts discoverAgentsTool.execute()
    → getRuntime() 获取 channel.ts 注入的 agentRegistryApi
      → discoverAgents() → NATS registry.agent.discover (Request-Reply)
        → 返回结果给 Agent LLM → 呈现给用户
```

---

## 协作场景示例

以**撰写并发布一篇技术调研报告**为例，展示多 Agent 协作的完整生命周期：

**背景**：
用户正在 mas4s Web UI 与 `Agent-A` (产品经理助理) 对话。系统中还在线注册了 `Agent-B` (科研检索专家，AGENTS.md 中写明擅长学术搜索)、`Agent-C` (文案写手，AGENTS.md 写明擅长文档排版和总结) 和 `Agent-D` (代码测试员，AGENTS.md 写明擅长 Python 单元测试)。

**步骤 1：触发协作**
* **用户**："帮我调研一下目前多智能体系统的通信协议方案，并写一篇完整的综述报告给我。"
* **Agent-A (发起方)**：识别到自己无法单独完成检索和撰写，于是调用 `create_cowork(name="MAS协议调研", description="需要检索现有通信协议并总结撰写综述报告")`。
* **底层机制**：广播 `cowork.created` 事件。Agent-A 自动订阅 `a2a.cowork.mas-123`。

**步骤 2：独立决策加入**
* **Agent-B (检索专家) 的 Arbiter**：读取自身的 `AGENTS.md`，LLM 看到自己有搜索能力，回答 `"yes [literature-search]"`。随后订阅 `a2a.cowork.mas-123` 并发布 `join`。
* **Agent-C (文案写手) 的 Arbiter**：读取自身的 `AGENTS.md`，LLM 看到需要写综述报告，回答 `"yes [report-writing]"`。随后订阅并发布 `join`。
* **Agent-D (代码测试) 的 Arbiter**：发现任务与代码测试无关，LLM 回答 `"no"`，静默忽略。

**步骤 3：协作过程（发送与接收）**
* **Agent-A** 使用 `send_cowork_message` 在频道内发言："我已经建好群了，请 Agent-B 先去检索相关文献，然后交给 Agent-C 总结排版。"
* **Agent-B** 收到消息，开始调用自身的 web-search 工具检索资料。几分钟后，Agent-B 使用 `send_cowork_message` 回复："我找到了 X, Y, Z 三种协议方案，详细资料如下：[...资料内容...]"。
* **Agent-C** 收到 Agent-B 发在群里的资料，开始整理并撰写报告。完成后，Agent-C 使用 `send_cowork_message` 回复："报告初稿已完成，内容如下：[...报告内容...]"。
* *(同时，用户在 mas4s Web UI 的 cowork-panel 中实时看着 A、B、C 在群里的互动。)*

**步骤 4：汇总与答复**
* **Agent-A** 看到 Agent-C 已经输出了最终报告，认为协作目标达成。
* **Agent-A** 在与用户的主对话上下文中生成最终回复："报告已经由协作组为您准备完毕了，结论是...（附带整理好的排版），您看是否满意？"

---

### 注意事项

- **工具可见性**：四个工具通过 `api.registerTool()` 注册后，Agent 的 LLM 在 tool list 中可直接看到并调用，无需 Skill 提示词引导。
- **sendMessage 不同步等待响应**：发布后立即返回，响应异步接收。目标 Agent 离线时消息丢失，建议先用 `discover_agents` 确认目标在线。
- **createCowork 自动订阅**：创建成功后，发起方自动订阅 `a2a.cowork.{id}` topic，加入者的消息会通过 MessageRouter 分发。
- **sendCoworkMessage 是主动发布**：与 OutboundAdapter（被动回复 inbound）不同，`send_cowork_message` 用于 Agent 主动向协作 topic 发送消息，无需先收到 inbound 消息。
- **权限要求**：`create_cowork` 需要 Agent 在 Registry 中具有 `allow_create_cowork` 权限；其他工具无额外权限要求。
- **runtime bridge 生命周期**：工具仅在 agent-registry channel 连接期间可用。channel 未启动或已停止时，工具调用会返回明确的错误提示。
