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

**新建文件：** `extensions/agent-registry/src/discussion-initiator.ts`

该模块封装向 AgentRegistry 发起协作的 NATS 请求，供 channel.ts 在 Agent 对话中调用。主要包含协作创建接口定义与 NATS 请求调用逻辑。

在 `channel.ts` 的 `startAccount` 中，将 `createCowork` 注入 `channelRuntime`，使 Agent 可通过工具调用触发。

---

### 第二部分：Agent Skill — 触发条件定义

在绑定 Agent 的工作区创建技能（`~/.openclaw/skills/create-discussion/SKILL.md`），定义何时及如何发起讨论：

主要触发条件为：

- 问题超出当前 Agent 的能力范围
- 用户明确请求：“帮我发起讨论”、“召集大家”、“多人协作”等
- 话题复杂度需要集体推理

调用方式：Agent 调用运行时注入的 `createCowork` 方法（Skill），并传入名称、描述、模式及对话上下文。协作完成后，由发起方的 Agent 主动汇总结论，并将**结果返回**给 mas4s Web UI 用户。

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
| P0     | `discussion-initiator.ts` — NATS 发起能力               | 1 天   |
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


**修改：** `ui/src/views/DiscussionListView.vue`

在讨论列表中新增“发起讨论”按钮，并实现创建弹窗，提交时调用 AgentRegistry 提供的 HTTP API。

---

## 实现优先级

| 优先级 | 工作项                                                  | 估时   |
| ------ | ------------------------------------------------------- | ------ |
| P0     | `discussion-initiator.ts` — NATS 发起能力               | 1 天   |
| P0     | Agent Skill 定义（触发条件 + 调用方式）                 | 0.5 天 |
| P1     | AgentRegistry `POST /discussions` + `POST /coworks` API | 0.5 天 |
| P1     | AgentRegistry Web UI 创建弹窗                                         | 1 天   |

P0 完成后，mas4s Web UI 场景可通过 Agent 自主识别发起讨论，P1 提供更友好的人工触发入口。

---

## 完整流程（P0 完成后）

```text
1. 用户在 mas4s Web UI 与 Agent A 对话
       ↓
2. Agent A 识别到需要多方协作
   （AGENTS.md 定义协作触发规则）
       ↓
3. Agent A 调用 runtime.agentRegistry.createDiscussion() 发起协作
       ↓
4. agent-registry 插件向 registry.discussion.create 发送 NATS 请求
       ↓
5. AgentRegistry 验证 Agent A 权限 → 创建 DiscussionRecord
   → 广播 discussion.created 至 a2a.agent.broadcast.all
   → createDiscussion() 返回后，Agent A 自动订阅 a2a.discussion.{id}
       ↓
6. 所有已注册 OpenClaw 实例收到广播
   → 各自 Arbiter 读取 AGENTS.md/TOOLS.md
   → LLM 决策"是否加入"
   → 肯定则 subscribe(a2a.discussion.{id}, routerHandler) + publish join
       ↓
7. 多 Agent 在 a2a.discussion.{id} topic 上协作
   → 消息通过 MessageRouter 路由至各 Agent 的讨论 AgentSession
   → LLM 处理后，回复发布至 a2a.discussion.{id}（discussion SessionContext）
       ↓
8. 讨论内容可通过 mas4s Web UI 的协作讨论面板实时查看
   （复用主会话已有通道推送，由 OpenClaw Gateway 插件直接将 NATS 消息转推给前端客户端）
```

---

## 第五部分：实时查看协作过程（mas4s UI）

### 架构选型

| 场景         | 方案                                   | 说明                              |
| ------------ | -------------------------------------- | --------------------------------- |
| mas4s Web UI | Gateway extension 复用现有对话通道推送 | 避免新建独立 SSE 带来的维护成本，利用现有双向流 |

```text
NATS a2a.discussion.{id}
  └─ OpenClaw Gateway (extension/agent-registry)
       └─ 监听消息并注入当前用户的 Gateway 会话流 → mas4s Web UI (现有连接)
```

---



### P1：OpenClaw Extension — NATS 消费与流式注入

在 `extensions/agent-registry` 插件中：
1. **直接订阅 NATS：** 当用户在界面打开某个讨论面板时，向插件发送指令，插件内部通过 NATS Client 动态订阅对应的 `a2a.discussion.{id}`。
2. **复用会话流推送：** 插件将接收到的 NATS 消息包装为特定的 Event/Message 类型，通过**现有的 OpenClaw Gateway 对话流通道**发送给前端。不新增独立的流媒体端点，避免维护代价过大。

---

### P2：mas4s UI — 讨论实时面板

mas4s UI 在现有的 Gateway 客户端长连接上进行拓展：

1. **协议解析：** 扩展现有的消息处理器，识别并解析来自 `agent-registry` 插件的讨论流事件。
2. **视图组件：** 新增 `discussion-panel` 组件，展示讨论列表并使用已解析的实时消息驱动面板更新。
3. **导航接入：** 将视图接入应用主导航。

---

### 实现优先级

| 优先级 | 工作项                                       | 估时   | 依赖    |
| ------ | -------------------------------------------- | ------ | ------- |
| P1     | extension 消费 NATS 并复用现有通道推送       | 1 天   | —       |
| P2     | 扩展现有消息解析与 `discussion-panel.ts`     | 1 天   | P1 后端 |
| P2     | mas4s 导航接入 + 样式完善                    | 0.5 天 | P2 前端 |

---

### 完整实时查看链路（P1 完成后）

```text
用户发起讨论
  └─ Agent A 调用 createDiscussion()
       └─ NATS registry.discussion.create → AgentRegistry 创建记录
            └─ 广播 a2a.agent.broadcast.all → 各 Agent Arbiter 决策
                 └─ 加入 Agent 发布消息到 a2a.discussion.{id}
                      └─ OpenClaw Gateway (extension/agent-registry)
                           └─ 动态订阅 NATS 消息并包装为特殊 Event
                                └─ (复用现有 Gateway 会话通道) → mas4s discussion-panel ← 用户实时查看
```

讨论消息的回传存在一个架构边界：**讨论频道（NATS pub/sub）与用户对话频道（mas4s Web UI）是两条独立的消息投递路径**，目前不自动互通。

| 场景                                                | 状态                          |
| --------------------------------------------------- | ----------------------------- |
| 讨论创建确认（"Discussion created!"）出现在用户对话 | ✅ 通过 Skill 返回值实现      |
| Agent B/C 的回复出现在 a2a.discussion.{id}          | ✅ Gaps 1-3 修复后正常工作    |
| Agent B/C 的回复实时呈现在 mas4s Web UI 协作讨论面板 | ✅ 已经通过复用主通道推送实现 |
| Agent B/C 的回复出现在 AgentRegistry Web UI         | ❌ 按最新设计，Registry 不持久化对话消息 |

**后续方案建议：**

- 在 AgentRegistry Web UI 的讨论详情页实时展示参与者消息
- 或在讨论结束后由 Agent A 主动汇总并在用户对话中发送摘要
- 或实现 Webhook/SSE 推送机制将讨论消息转发至用户渠道
