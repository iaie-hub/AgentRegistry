# OpenClaw 协作发起机制

> [!NOTE]
> 本文档描述了协作机制在 OpenClaw 端的工程集成细节。
> 关于核心的 NATS 主题拓扑、消息载荷 (Payload) 的 Pydantic 结构体以及权限管控细节，请参阅 [AgentRegistry 协作协议规范](../agent/collaboration.md)。

本文档说明 OpenClaw Agent 如何通过 mas4s Web UI 对话**主动发起**协作（Cowork），以及当前缺失项与完整实现方案。

> 相关文档：[加入决策机制](./join_cowork.md) — 说明其他 Agent 如何决策是否加入已发起的协作。

---

## 现状分析

### 当前链路

协作的创建目前**仅支持通过 NATS 消息平面触发**，入口如下：

| 操作         | NATS Subject             | 处理方                                        |
| ------------ | ------------------------ | --------------------------------------------- |
| 发起协作     | `registry.cowork.create` | `CollaborationManager.handle_cowork_create()`  |

AgentRegistry 收到请求后：

1. 验证发起方 Agent 已注册、在线、具有 `allow_create_cowork` 权限
2. 生成 `cowork_id`（格式：`cowork-{uuid8}`）及 topic（`a2a.cowork.{id}`）
3. 广播 `cowork.created` 事件至 `a2a.agent.broadcast.all`
4. 其他 OpenClaw 实例通过 Arbiter 自主决策是否加入

### 缺失项

| 缺失项                    | 具体位置                              | 说明                                       |
| ------------------------- | ------------------------------------- | ------------------------------------------ |
| Agent 发起能力            | `extensions/agent-registry/src/`      | 无任何代码向 `registry.cowork.create` 发布 |
| HTTP POST 接口            | `src/agent_registry/api/routes.py`    | 只有 `GET /coworks`，无 `POST`             |
| Web UI 创建入口           | `ui/src/views/CoworkListView.vue`     | 只读，无创建按钮                           |

---

## 目标链路

### 1. 协作的建立及结果返回
```text
[mas4s Web UI 用户]
       ↓
[Agent 对话] (Agent 识别协作意图)
       ↓
[Skill] (调用 createCowork 工具)
       ↓
[registry.cowork.create]
       ↓
[AgentRegistry] (验证权限 + 创建记录 + 广播事件)
       ↓
[多 Agent 协同] (其他 Agent 经 Arbiter 决策加入)
       ↓
[Agent 汇总结果] (协作完成后，发起方 Agent 返回结论)
       ↓
[mas4s Web UI 用户]
```

### 2. 协作过程实时显示
```text
[多 Agent 协同 (NATS a2a.cowork.{id})]
       ↓
[OpenClaw Gateway (extension/agent-registry)] (直接消费 NATS 消息)
       ↓ (复用主会话已有的消息推送通道)
           [mas4s Web UI (cowork-panel)] (前端组件渲染更新)
                ↓
           [用户实时查看协作过程]
```

---

## 实现方案

### 第一部分：OpenClaw — 新增 `CoworkInitiator` 模块

**新建文件：** `extensions/agent-registry/src/cowork-initiator.ts`

该模块封装向 AgentRegistry 发起协作的 NATS 请求，供 channel.ts 在 Agent 对话中调用。主要包含协作创建接口定义与 NATS 请求调用逻辑。

在 `channel.ts` 的 `startAccount` 中，将 `createCowork` 注入 `channelRuntime`，使 Agent 可通过工具调用触发。

---

### 第二部分：Agent Skill — 触发条件定义

在绑定 Agent 的工作区创建技能（`~/.openclaw/skills/create-cowork/SKILL.md`），定义何时及如何发起讨论：

主要触发条件为：

- 问题超出当前 Agent 的能力范围
- 用户明确请求：“帮我发起讨论”、“召集大家”、“多人协作”等
- 话题复杂度需要集体推理

调用方式：Agent 调用运行时注入的 `createCowork` 方法（Skill），并传入名称、描述及对话上下文。协作完成后，由发起方的 Agent 主动汇总结论，并将**结果返回**给 mas4s Web UI 用户。

---

### 第三部分：AgentRegistry — HTTP API 新增创建端点

**修改：** `src/agent_registry/api/routes.py`

提供 HTTP 触发协作创建的接口（供 mas4s Web UI 或其他客户端使用）。内部复用与 NATS 路径相同的业务层逻辑。

---

### 第四部分：AgentRegistry Web UI — 新增创建弹窗

**修改：** `ui/src/views/CoworkListView.vue`

在协作列表中新增"发起协作"按钮，并实现创建弹窗，提交时调用 AgentRegistry 提供的 HTTP API。

---

## 实现优先级

| 优先级 | 工作项                                                  | 估时   |
| ------ | ------------------------------------------------------- | ------ |
| P0     | `cowork-initiator.ts` — NATS 发起能力               | 1 天   |
| P0     | Agent Skill 定义（触发条件 + 调用方式）                 | 0.5 天 |
| P1     | AgentRegistry `POST /coworks` API                       | 0.5 天 |
| P1     | AgentRegistry Web UI 创建弹窗                           | 1 天   |

P0 完成后，mas4s Web UI 场景可通过 Agent 自主识别发起协作，P1 提供更友好的人工触发入口。

---

## 完整流程（P0 完成后）

```text
1. 用户在 mas4s Web UI 与 Agent A 对话
       ↓
2. Agent A 识别到需要多方协作
   （AGENTS.md 定义协作触发规则）
       ↓
3. Agent A 调用 runtime.agentRegistry.createCowork() 发起协作
       ↓
4. agent-registry 插件向 registry.cowork.create 发送 NATS 请求
       ↓
5. AgentRegistry 验证 Agent A 权限 → 创建 CoworkRecord
   → 广播 cowork.created 至 a2a.agent.broadcast.all
   → createCowork() 返回后，Agent A 自动订阅 a2a.cowork.{id}
       ↓
6. 所有已注册 OpenClaw 实例收到广播
   → 各自 Arbiter 读取 AGENTS.md/TOOLS.md
   → LLM 决策"是否加入"
   → 肯定则 subscribe(a2a.cowork.{id}, routerHandler) + publish join
       ↓
7. 多 Agent 在 a2a.cowork.{id} topic 上协作
   → 消息通过 MessageRouter 路由至各 Agent 的协作 AgentSession
   → LLM 处理后，回复发布至 a2a.cowork.{id}（cowork SessionContext）
       ↓
8. 协作内容可通过 mas4s Web UI 的协作面板实时查看
   （复用主会话已有通道推送，由 OpenClaw Gateway 插件直接将 NATS 消息转推给前端客户端）
```

---

## 第五部分：实时查看协作过程（mas4s UI）

### 架构选型

| 场景         | 方案                                   | 说明                              |
| ------------ | -------------------------------------- | --------------------------------- |
| mas4s Web UI | Gateway extension 复用现有对话通道推送 | 避免新建独立 SSE 带来的维护成本，利用现有双向流 |

```text
NATS a2a.cowork.{id}
  └─ OpenClaw Gateway (extension/agent-registry)
       └─ 监听消息并注入当前用户的 Gateway 会话流 → mas4s Web UI (现有连接)
```

---

### P1：OpenClaw Extension — NATS 消费与流式注入

在 `extensions/agent-registry` 插件中：
1. **直接订阅 NATS：** 当用户在界面打开某个协作面板时，向插件发送指令，插件内部通过 NATS Client 动态订阅对应的 `a2a.cowork.{id}`。
2. **复用会话流推送：** 插件将接收到的 NATS 消息包装为特定的 Event/Message 类型，通过**现有的 OpenClaw Gateway 对话流通道**发送给前端。不新增独立的流媒体端点，避免维护代价过大。

---

### P2：mas4s UI — 协作实时面板

mas4s UI 在现有的 Gateway 客户端长连接上进行拓展：

1. **协议解析：** 扩展现有的消息处理器，识别并解析来自 `agent-registry` 插件的协作流事件。
2. **视图组件：** 新增 `cowork-panel` 组件，展示协作列表并使用已解析的实时消息驱动面板更新。
3. **导航接入：** 将视图接入应用主导航。

---

### 实现优先级

| 优先级 | 工作项                                       | 估时   | 依赖    |
| ------ | -------------------------------------------- | ------ | ------- |
| P1     | extension 消费 NATS 并复用现有通道推送       | 1 天   | —       |
| P2     | 扩展现有消息解析与 `cowork-panel.ts`         | 1 天   | P1 后端 |
| P2     | mas4s 导航接入 + 样式完善                    | 0.5 天 | P2 前端 |

---

### 完整实时查看链路（P1 完成后）

```text
用户发起协作
  └─ Agent A 调用 createCowork()
       └─ NATS registry.cowork.create → AgentRegistry 创建记录
            └─ 广播 a2a.agent.broadcast.all → 各 Agent Arbiter 决策
                 └─ 加入 Agent 发布消息到 a2a.cowork.{id}
                      └─ OpenClaw Gateway (extension/agent-registry)
                           └─ 动态订阅 NATS 消息并包装为特殊 Event
                                └─ (复用现有 Gateway 会话通道) → mas4s cowork-panel ← 用户实时查看
```

协作消息的回传存在一个架构边界：**协作频道（NATS pub/sub）与用户对话频道（mas4s Web UI）是两条独立的消息投递路径**，目前不自动互通。

| 场景                                                | 状态                          |
| --------------------------------------------------- | ----------------------------- |
| 协作创建确认（"Cowork created!"）出现在用户对话     | ✅ 通过 Skill 返回值实现      |
| Agent B/C 的回复出现在 a2a.cowork.{id}              | ✅ Gaps 1-3 修复后正常工作    |
| Agent B/C 的回复实时呈现在 mas4s Web UI 协作面板     | ✅ 已经通过复用主通道推送实现 |
| Agent B/C 的回复出现在 AgentRegistry Web UI         | ❌ 按最新设计，Registry 不持久化对话消息 |

**后续方案建议：**

- 在 AgentRegistry Web UI 的协作详情页实时展示参与者消息
- 或在协作结束后由 Agent A 主动汇总并在用户对话中发送摘要
- 或实现 Webhook/SSE 推送机制将协作消息转发至用户渠道

---

## 第六部分：mas4s Web UI 用户触发方式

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

### 典型组合流程

```text
用户: "帮我找一个擅长网络配置的Agent，让它帮我检查防火墙规则"

Agent 执行:
  1. discover_agents({ filter_skills: ["network"] })
     → 返回 agent-003 (网络运维助手, status: online)

  2. send_message_to_agent({ target_agent_id: "agent-003", text: "请检查防火墙规则..." })
     → 消息发布到 a2a.agent.unicast.agent-003，reply_to 指向本 Agent

  3. 等待 agent-003 回复
     → agent-003 的回复异步到达本 Agent 的 unicast 订阅
     → MessageRouter 路由至 AgentSession → Agent 处理

  4. 将结果呈现给 mas4s Web UI 用户
```

---

### 注意事项

- **工具可见性**：四个工具通过 `api.registerTool()` 注册后，Agent 的 LLM 在 tool list 中可直接看到并调用，无需 Skill 提示词引导。
- **sendMessage 不同步等待响应**：发布后立即返回，响应异步接收。目标 Agent 离线时消息丢失，建议先用 `discover_agents` 确认目标在线。
- **createCowork 自动订阅**：创建成功后，发起方自动订阅 `a2a.cowork.{id}` topic，加入者的消息会通过 MessageRouter 分发。
- **sendCoworkMessage 是主动发布**：与 OutboundAdapter（被动回复 inbound）不同，`send_cowork_message` 用于 Agent 主动向协作 topic 发送消息，无需先收到 inbound 消息。
- **权限要求**：`create_cowork` 需要 Agent 在 Registry 中具有 `allow_create_cowork` 权限；其他工具无额外权限要求。
- **runtime bridge 生命周期**：工具仅在 agent-registry channel 连接期间可用。channel 未启动或已停止时，工具调用会返回明确的错误提示。

