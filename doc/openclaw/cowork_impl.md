# 讨论发起 — 实现分析

本文档完整梳理讨论发起链路的实现：

```
[Web/飞书用户] → [Agent 会话] → skill → [registry.discussion.create] → [AgentRegistry]
```

两条入口路径最终汇聚到同一业务逻辑：`CollaborationManager.handle_discussion_create()`。

---

## 架构总览

```
路径 A（NATS — Agent 主动发起）：
  用户
    └─ OpenClaw（Web UI / 飞书频道）
         └─ Agent LLM 会话
              └─ runtime.agentRegistry.createDiscussion()        [discussion-initiator.ts]
                   └─ natsClient.request("registry.discussion.create")   [nats-client.ts]
                        └─ NATS Broker
                             └─ CollaborationManager._on_discussion_create()  [collaboration.py]
                                  └─ handle_discussion_create()
                                       ├─ InMemoryStorage.put_discussion()
                                       ├─ mq.publish("a2a.agent.broadcast.all", ...)
                                       └─ _reply(msg, ...) → NATS inbox → natsClient.request() 解决

路径 B（HTTP — Web UI 直接调用）：
  浏览器
    └─ POST /api/v1/discussions                                   [routes.py]
         └─ create_discussion_http()
              └─ CollaborationManager.handle_discussion_create()  [与路径 A 共用同一业务逻辑]
                   ├─ InMemoryStorage.put_discussion()
                   └─ mq.publish("a2a.agent.broadcast.all", ...)
```

---

## 路径 A：NATS 请求-回复（Agent 主动发起）

### 第 1 步 — 用户消息进入 OpenClaw

用户通过 OpenClaw Web UI 或飞书频道发送消息。OpenClaw 将其分发给绑定 Agent 的 LLM 会话。Agent 根据 `SKILL.md` 中定义的触发短语（"帮我发起讨论"、"召集其他Agent"等）识别协作意图，调用：

```typescript
// runtime.agentRegistry 在 channel.ts startAccount() 中注入
const result = await runtime.agentRegistry.createDiscussion({
  topicName: "...",
  description: "...",
  tags: [...],
  conversation: [...],
})
```

`agentRegistry` 对象在插件启动时注入到 `channelRuntime`，位于 `channel.ts`：

```typescript
// channel.ts — natsClient.connect() 成功之后
if (channelRuntime) {
  const rt = channelRuntime as Record<string, unknown>;
  rt["agentRegistry"] = {
    createDiscussion: (params) => createDiscussion(params, config.agentId, natsClient),
    createCowork:     (params) => createCowork(params, config.agentId, natsClient),
  };
}
```

此注入在频道启动时执行一次。同一 OpenClaw 实例内所有后续 Agent 会话共享同一 `natsClient` 引用。

### 第 2 步 — 构造信封并发送 NATS 请求

`discussion-initiator.ts` 中的 `createDiscussion()` 构建 `RegistryEnvelope`：

```typescript
const envelope = createEnvelope({
  request_id: uuidv4(),        // 每次请求生成新 UUID
  message_type: "req",
  source: agentId,             // 例如 "agent-abc123"
  seq: 0,
  action: "discussion_create",
  resource_type: "collaboration",
  payload: {
    topic_name: params.topicName,
    description: params.description ?? "",
    tags: params.tags ?? [],
    conversation: params.conversation ?? [],
  },
  reply_to: null,              // 使用 NATS 原生 inbox（见第 4 步）
});
```

`createEnvelope()` 自动生成 `message_id`（UUID v4）和 `timestamp`（Date.now()）。信封通过 `serializeEnvelope()` 序列化为 UTF-8 字节。

随后发出 NATS 请求：

```typescript
const responseBytes = await natsClient.request(
  "registry.discussion.create",
  serializeEnvelope(envelope),
  10_000,   // 10 秒超时
);
```

在 `nats-client.ts` 内部，直接映射到 nats.js 的 `nc.request()`：

```typescript
const msg = await nc.request(subject, payload, { timeout: timeoutMs });
return msg.data;
```

**关键机制**：nats.js 的 `nc.request()` 会：
1. 在内部创建临时 inbox subject（如 `_INBOX.xxxxxxxx`）
2. 将该 inbox 设置到 NATS 协议级别的 `reply` 字段
3. 订阅该 inbox
4. 阻塞等待回复到达（或超时）

注意 `RegistryEnvelope.reply_to` 为 `null`，这是有意为之 —— 回复地址由 NATS 原生 inbox 机制（而非应用层 `reply_to`）承载。

### 第 3 步 — AgentRegistry 接收请求

`CollaborationManager.start()` 在启动时订阅管理面 subject：

```python
# collaboration.py — CollaborationManager.start()
await self._mq.subscribe(self._topics.discussion_create, self._on_discussion_create)
# topics.discussion_create == "registry.discussion.create"（来自配置）
```

NATS 消息到达时，`_on_discussion_create` 被调用：

```python
async def _on_discussion_create(self, msg: Any) -> None:
    envelope = RegistryEnvelope.model_validate_json(msg.data)
    response = await self.handle_discussion_create(envelope)
    await self._reply(msg, envelope, "discussion_create", response.model_dump())
```

### 第 4 步 — `handle_discussion_create()` 业务逻辑

处理器按顺序执行验证与创建：

| 检查项 | 拒绝原因 |
|---|---|
| `storage.get_agent(agent_id)` 返回 None | `AGENT_NOT_REGISTERED` |
| `agent_record.card.status == "offline"` | `AGENT_OFFLINE` |
| `agent_record.permissions.allow_create_discussion == False` | `PERMISSION_DENIED` |
| `topic_name` 或 `description` 为空 | `"topic_name and description are required"` |

验证通过后：

```python
discussion_id = f"disc-{uuid.uuid4().hex[:8]}"   # 例如 "disc-a1b2c3d4"
topic = f"a2a.discussion.{discussion_id}"          # 例如 "a2a.discussion.disc-a1b2c3d4"

record = DiscussionRecord(
    discussion_id=discussion_id,
    topic=topic,
    creator_id=agent_id,
    topic_name=topic_name,
    description=description,
    tags=...,
    created_at=datetime.now(UTC),
)
await self._storage.put_discussion(discussion_id, record)
```

### 第 5 步 — 广播至所有 Agent + 创建方自动订阅

持久化记录后，向 `a2a.agent.broadcast.all` 发布 `discussion.created` 事件：

```python
broadcast_envelope = RegistryEnvelope(
    source=agent_id,
    message_type="event",
    action="discussion.created",
    resource_type="discussion",
    payload={
        "discussion_id": discussion_id,
        "topic": topic,
        "content": {
            "text": topic_name,
            "description": description,
            "tags": [...],
            "conversation": [...],   # 原始对话上下文
        },
    },
)
await self._mq.publish("a2a.agent.broadcast.all", broadcast_envelope.model_dump_json().encode())
```

此 publish 为"即发即忘"——Registry 不等待任何 Agent 确认。

**同时**（在 OpenClaw 侧，`createDiscussion()` 返回成功后）：

```typescript
// channel.ts — agentRegistry 注入块（messageRouter 创建之后）
if (result.ok) {
  // 创建方订阅讨论 topic，使其 MessageRouter 能处理加入 Agent 的消息
  const handler = messageRouter.createInboundHandler(result.topic);
  activeSubscriptions.push(natsClient.subscribe(result.topic, handler));
}
```

这解决了"创建方无法接收其他 Agent 消息"的问题（Gap 2 修复）。

### 第 6 步 — 回复返回 OpenClaw

`_reply()` 确定回复 subject：

```python
@staticmethod
def _get_reply_subject(msg, envelope) -> str | None:
    if envelope.reply_to:               # 此处为 None
        return envelope.reply_to
    reply = getattr(msg, "reply", None)
    if reply and not reply.startswith("$JS.ACK."):  # 使用 NATS 原生 inbox
        return reply
    return None
```

由于 `envelope.reply_to` 为 `None`，转而使用 `msg.reply` —— 即第 2 步中 `nc.request()` 创建的 NATS 协议级 inbox（如 `_INBOX.xxxxxxxx`）。`$JS.ACK.` 检查用于防止误将 JetStream ACK subject 用作回复地址。

响应信封结构：

```python
RegistryEnvelope(
    source="registry",
    request_id=envelope.request_id,   # 从请求复制，用于链路追踪
    message_type="res",
    action="discussion_create",
    resource_type="collaboration",
    payload={
        "success": True,
        "discussion_id": "disc-a1b2c3d4",
        "topic": "a2a.discussion.disc-a1b2c3d4",
    },
)
```

发布至 `_INBOX.xxxxxxxx` → nats.js 接收 → `nc.request()` 解决 → 返回 `msg.data` 字节。

### 第 7 步 — discussion-initiator.ts 解析响应

```typescript
const response = deserializeEnvelope(responseBytes);
const p = response.payload as {
  success?: boolean;
  discussion_id?: string;
  topic?: string;
  error?: string;
};

if (p.success && p.discussion_id) {
  return { ok: true, discussionId: p.discussion_id, topic: p.topic! };
}
return { ok: false, error: p.error ?? "registry returned success=false" };
```

Agent skill 收到 `{ ok: true, discussionId: "disc-a1b2c3d4", topic: "a2a.discussion.disc-a1b2c3d4" }` 后向用户反馈创建结果。

---

## 路径 B：HTTP（Web UI 直接发起）

### 入口

Vue 组件 `DiscussionListView.vue` 调用：

```typescript
// api/registry.ts
await createDiscussion({
  agent_id: form.agentId,
  topic_name: form.topicName,
  description: form.description,
  tags: form.tags,
})
// → POST /api/v1/discussions
```

### 路由处理器

```python
# routes.py
@router.post("/discussions")
async def create_discussion_http(body: CreateDiscussionRequest, request: Request):
    collaboration = request.app.state.collaboration  # CollaborationManager 实例
    envelope = RegistryEnvelope(
        source=body.agent_id,
        message_type="req",
        action="discussion_create",
        resource_type="collaboration",
        payload={
            "topic_name": body.topic_name,
            "description": body.description,
            "tags": body.tags,
            "conversation": body.conversation,
        },
    )
    result = await collaboration.handle_discussion_create(envelope)
    if not result.success:
        raise HTTPException(status_code=400, detail={"error": result.error, ...})
    return {"success": True, "discussion_id": result.discussion_id, "topic": result.topic}
```

HTTP 路径调用与 NATS 路径**完全相同**的 `handle_discussion_create()`，验证、存储、广播行为一致。区别在于无需 NATS 往返 —— 响应直接以 HTTP 200 JSON 返回。

`CollaborationManager` 通过 `app.py` 注入到 `app.state.collaboration`：

```python
app.state.collaboration = kwargs.get("collaboration")
```

在 `main.py` 中传入：

```python
app = create_app(api_config, mq=mq, storage=storage, topics=..., collaboration=collaboration_manager)
```

---

## 广播接收 — Arbiter 决策流程

创建完成后，每个注册的 OpenClaw 实例独立处理广播：

### 1. 订阅

`channel.ts` 的 `subscribeToTopics()` 订阅 `a2a.agent.broadcast.all`：

```typescript
const broadcastSub = natsClient.subscribe(
  topicAssignment.broadcast,   // "a2a.agent.broadcast.all"
  messageRouter.createInboundHandler(topicAssignment.broadcast),
);
```

### 2. Router 路由分发

`router.ts` 的 `createInboundHandler()` 反序列化信封并路由：

```typescript
// router.ts — createInboundHandler
if (matchesPrefix("a2a.agent.broadcast.", topic)) {
  handlerPromise = handleBroadcast(envelope);
}

// handleBroadcast
switch (envelope.action) {
  case "discussion.created":
    await arbiter.processDiscussionCreated(envelope.payload);
    break;
}
```

### 3. Arbiter 串行队列

`processDiscussionCreated()` 将决策任务加入串行 Promise 链（保证逐一按到达顺序处理）：

```typescript
// arbiter.ts
queue = queue.then(() => {
  if (disposed) return;
  return processDiscussionCreatedTask(payload);
}).catch(...);
```

### 4. LLM 决策

`processDiscussionCreatedTask()` 执行：

1. 调用 `getCapabilityContext()` → 读取绑定 Agent 工作区的 AGENTS.md（≤3000 字符）+ TOOLS.md（≤1000 字符）
2. 构建 Prompt：
   ```
   ## Agent Capability Context
   [AGENTS.md 内容]
   [TOOLS.md 内容]
   ---
   ## Collaboration Request
   A new discussion has been created:
   - Topic: '...'
   - Description: ...
   - Tags: ...
   Reply "yes" if you can contribute meaningfully, or "no" if this is outside your scope.
   ```
3. 调用 `session.sendAndAwaitResponse(prompt, 30_000)` → `runtime.llm.complete()`，30 秒超时
4. 判断响应首词是否为 "yes"（不区分大小写）

### 5. 肯定则加入

Agent 决定加入时：

```typescript
// arbiter.ts — processDiscussionCreatedTask()，肯定分支
const topic = `a2a.discussion.${discussionId}`;

// 使用 MessageRouter 的 inbound handler 作为订阅回调（Gap 1 修复）。
// createCollaborationTopicHandler 通过闭包捕获 messageRouterRef，
// 在调用时（广播到达后，远早于此处）messageRouter 已完成初始化。
natsClient.subscribe(topic, createCollaborationTopicHandler(topic));

// 发布 join 控制事件
const joinEnvelope = createEnvelope({
  action: "join",
  resource_type: "collaboration",
  payload: { discussion_id: discussionId },
  ...
});
natsClient.publish(`a2a.discussion.${discussionId}`, serializeEnvelope(joinEnvelope));
```

`createCollaborationTopicHandler` 由 `channel.ts` 注入到 `CollaborationArbiterOptions`：

```typescript
// channel.ts — arbiter 创建时传入
createCollaborationTopicHandler: (topic: string) => {
  return (bytes: Uint8Array): void => {
    if (messageRouterRef) {
      messageRouterRef.createInboundHandler(topic)(bytes);
    }
  };
},
```

这使得加入 Agent 收到的 `a2a.discussion.{id}` 消息被正确路由到 `handleCollaborationTopic` → `getOrCreateSession` → `AgentSession.dispatch`，而不再被 `() => {}` 静默丢弃（Gap 1 修复）。

AgentRegistry 的通配订阅 `a2a.discussion.*` 在 `_on_discussion_message()` 中接收 join 事件，验证 Agent 已注册且在线，然后调用 `storage.add_discussion_participant(discussion_id, agent_id)`。

---

## 消息信封格式

所有消息统一使用 `RegistryEnvelope`（TypeScript 和 Python 定义的 schema 完全一致）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `message_id` | UUID v4 | 每条消息自动生成 |
| `request_id` | UUID v4 | 请求方生成；响应方从请求复制 |
| `message_type` | `"req"` \| `"res"` \| `"event"` | 方向标识 |
| `timestamp` | int（epoch ms） | 自动生成 |
| `source` | string | 发送方 agent_id 或 `"registry"` |
| `seq` | int | 会话内单调递增 |
| `action` | string | 如 `"discussion_create"`、`"discussion.created"`、`"join"` |
| `resource_type` | string | `"collaboration"` \| `"discussion"` \| `"cowork"` \| `"agent"` |
| `payload` | object | 操作相关数据 |
| `reply_to` | string \| null | 应用层回复 subject（null = 使用 NATS 原生 inbox） |

---

## 错误处理汇总

| 失败点 | 行为 |
|---|---|
| 请求时 NATS 连接断开 | `natsClient.request()` 抛出 → `createDiscussion()` 返回 `{ ok: false, error }` |
| 10 秒 NATS 超时 | nats.js reject → 同上 |
| Agent 未注册或离线 | Registry 返回 `success=false` + 错误字符串 → `{ ok: false, error }` |
| 权限不足 | Registry 返回 `success=false` → `{ ok: false, error }` |
| topic_name 或 description 为空 | Registry 返回 `success=false` → `{ ok: false, error }` |
| HTTP 侧 `collaboration` 为 None | 503 SERVICE_UNAVAILABLE |
| HTTP 侧 Agent 验证失败 | 400 CREATE_FAILED，含错误详情 |
| Arbiter LLM 超时（30 秒） | 决策丢弃，不发布 join |
| Arbiter LLM 会话异常 | 会话置为无效，下次广播前重建 |

---

### 关键设计要点

### 双平面架构

- **管理面**（`registry.discussion.create`）：请求-回复，同步返回结果，承载创建 payload
- **数据面**（`a2a.discussion.*`）：发布-订阅，承载 Agent 间消息和参与者控制事件（join/leave）

### 回复路由：NATS Inbox 与 `reply_to` 的关系

TypeScript 侧发起的讨论创建请求中，`RegistryEnvelope.reply_to` 为 `null`。回复路由依赖 NATS 协议级 inbox（`msg.reply`），由 `nc.request()` 自动设置。`_get_reply_subject()` 辅助函数优先使用 `reply_to`，其次回退到 `msg.reply`，并通过 `$JS.ACK.*` 前缀检查排除 JetStream ACK subject。

### 讨论消息的 SessionContext 路由（Gap 3 修复）

`createAgentSession` 的 `deliver` 回调根据 `sessionContextKind` 选择正确的 `SessionContext`，确保 LLM 的回复发布到正确的 NATS subject：

```typescript
const sessionContext =
  sessionContextKind === "discussion"
    ? { kind: "discussion", discussionId: sessionKey }
    : sessionContextKind === "cowork"
      ? { kind: "cowork", taskId: sessionKey, isComplete: false }
      : { kind: "unicast", sourceAgentId: envelope.source };
```

`getOrCreateSession` 从 key 前缀检测 kind：`disc-*` → discussion，`task-*` → cowork，其他 → unicast。

### HTTP 路径绕过 NATS 往返

`POST /discussions` 直接在进程内构造 `RegistryEnvelope` 并调用 `handle_discussion_create()`，创建操作本身无需 NATS 消息。广播仍走 NATS，因此创建操作本身对 NATS 可用性无依赖，但广播仍需要 NATS 正常工作。

### Arbiter 实例隔离

每个 OpenClaw 实例拥有唯一的 `CollaborationArbiter` 和唯一的长生命周期 `ArbiterSession`。决策通过 Promise 队列串行执行（单并发），防止会话竞态。若短时间内大量讨论被创建，每个 Agent 将按到达顺序逐一评估，无并行。

### 架构边界：用户对话 vs 讨论频道（Gap 4）

讨论消息在 NATS `a2a.discussion.{id}` 上流通，Agent A 通过 `dispatchInboundDirectDmWithRuntime` 处理这些消息，LLM 回复经 OutboundAdapter 发布回 `a2a.discussion.{id}`。这两条路径均在 **agent-registry 频道** 内完成，与用户的飞书/Web 对话频道相互独立：

| 投递路径 | 可见方 |
|---|---|
| `a2a.discussion.{id}` 上的 Agent 消息 | 所有订阅该 topic 的 Agent |
| AgentRegistry Web UI 讨论详情 | 查看 Web UI 的用户 |
| 用户飞书/Web 对话窗口 | ❌ 需专用桥接（未实现） |

如需将讨论消息推送至用户对话，需在 Skill 中实现汇总报告，或添加 SSE/Webhook 推送机制。

### Skill 注入时机

`runtime.agentRegistry` 在 `messageRouter` 创建完成后立即注入 `channelRuntime`，发生在第一个 Agent 会话创建之前。闭包中捕获的 `natsClient` 和 `messageRouter` 引用在插件整个生命周期内有效，所有 `createDiscussion()` 调用共用同一连接和路由器。
