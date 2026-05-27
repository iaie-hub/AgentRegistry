# 接收 send_message_to_agent / send_cowork_message 时的 Session 创建分析

> 本文档分析 `extensions/agent-registry` 中，当接收方 Agent 收到通过 `send_message_to_agent` 或 `send_cowork_message` 发送的 NATS 消息时，如何创建 Session 并触发 LLM 处理。
> 
> **附录 A** 包含基于 `source + session` 的 SessionTracker key 改进方案。

---

## 1. 发送侧调用链（发起方）

### 1.1 send_message_to_agent

```
Agent LLM 调用 send_message_to_agent tool
  → tools.ts: sendMessageToolFactory.execute()
    → getRuntime() → AgentRegistryToolRuntime.sendMessage()
      → channel.ts: agentRegistryApi.sendMessage()
        → unicast-sender.ts: sendMessage(params, effectiveAgentId, natsClient)
          → createEnvelope({ message_type: "req", reply_to: "a2a.agent.unicast.{self}" })
          → natsClient.publish("a2a.agent.unicast.{targetAgentId}", serializedEnvelope)
```

### 1.2 send_cowork_message

```
Agent LLM 调用 send_cowork_message tool
  → tools.ts: sendCoworkMessageToolFactory.execute()
    → getRuntime() → AgentRegistryToolRuntime.sendCoworkMessage()
      → channel.ts: agentRegistryApi.sendCoworkMessage()
        → cowork-sender.ts: sendCoworkMessage(params, effectiveAgentId, natsClient)
          → createEnvelope({ message_type: "req", reply_to: null })
          → natsClient.publish("a2a.cowork.{coworkId}", serializedEnvelope)
```

---

## 2. 接收侧调用链（Session 创建）

### 2.1 NATS 消息到达接收方

```
NATS 消息到达订阅的 topic
  → channel.ts: natsClient.subscribe() 注册的 handler 回调
    → worker thread 收到消息 → postMessage({ type: "MESSAGE", subject, payload })
      → 主线程 handlers Map 中对应 subject 的 handler 被调用
        → router.ts: createInboundHandler(topic) 返回的闭包
```

### 2.2 Router 解析与分发

```
createInboundHandler(topic) 闭包执行:
  → deserializeEnvelope(bytes)                    // 解析 RegistryEnvelope
  → 判断 message_type === "res" ?                 // 响应消息直接推送 UI，跳过 LLM
  → 防环检测 (source === self ?)                   // 过滤自身回显
  → 根据 topic 前缀分发:
      "a2a.agent.unicast.*"  → handleUnicast(envelope)
      "a2a.cowork.*"         → handleCollaborationTopic(coworkId, envelope)
```

### 2.3 handleUnicast — 单播消息的 Session 创建

```
handleUnicast(envelope):
  → getOrCreateSession(envelope.source, boundAgentId)
    → sessionTracker.get(envelope.source)         // 查找已有 session
    → 若不存在: createAgentSession({
        sessionKey: envelope.source,              // key = sourceAgentId
        sessionContextKind: "unicast",
        ...
      })
      → new AgentSession 加入 sessionTracker
  → session.dispatch(envelope)
```

### 2.4 handleCollaborationTopic — 协作消息的 Session 创建

```
handleCollaborationTopic(topicId, envelope):
  → getOrCreateSession(topicId, boundAgentId)
    → sessionTracker.get(topicId)                 // 查找已有 session (key = coworkId)
    → 若不存在: 判断 key 前缀 "cw-" 或 "cowork-"
      → createAgentSession({
          sessionKey: topicId,                    // key = coworkId
          sessionContextKind: "cowork",
          ...
        })
      → new AgentSession 加入 sessionTracker
  → session.dispatch(envelope)
```

---

## 3. Session.dispatch — 触发 LLM 处理

```
AgentSession.dispatch(envelope):
  → activeTaskCount++
  → sessionTracker.clearIdleTimer(sessionKey)

  → 解析 envelope.session → resolvedSessionKeyOverride
    // 格式: "agent:{agentId}:group:{sessionUuid}"
    // 映射为: "agent:{boundAgentId}:group:{sessionUuid}"
    // 验证 session 是否存在 (readSessionUpdatedAt)

  → 提取 messageText (payload.text || payload.message || JSON.stringify)

  → sessionOverrideCtrl.set(resolvedSessionKeyOverride)

  → dispatchInboundDirectDmWithRuntime({
      cfg, runtime: directDmRuntime,
      channel: "agent-registry",
      peer: { kind: "direct", id: envelope.source },
      senderId: envelope.source,
      rawBody: messageText,
      messageId: envelope.message_id,
      deliver: async (payload) → outboundAdapter.send(...)
    })

  → sessionOverrideCtrl.set(undefined)
  → activeTaskCount--
  → 若 activeTaskCount === 0 → scheduleIdleCleanup
```

---

## 4. dispatchInboundDirectDmWithRuntime — OpenClaw 标准入站管线

```
dispatchInboundDirectDmWithRuntime(params):
  → resolveInboundRouteEnvelopeBuilderWithRuntime({...})
    → directDmRuntime.channel.routing.resolveAgentRoute(routeParams)
      // 自定义 resolveAgentRoute:
      //   若有 pendingSessionKeyOverride → route.sessionKey = override
      //   否则 → buildAgentSessionKey({ agentId, channel, peer, dmScope })
    → 返回 { route: { agentId, sessionKey }, buildEnvelope }

  → buildEnvelope({ channel, from, body, timestamp })
    → resolveStorePath → storePath
    → formatAgentEnvelope → body (格式化后的消息体)

  → finalizeInboundContext({...})
    → 构建 ctxPayload (FinalizedMsgContext)

  → recordInboundSessionAndDispatchReply({...})
    → recordChannelMessageReplyDispatch({...})
```

---

## 5. recordChannelMessageReplyDispatch — 记录 Session 并触发 Agent 回复

```
recordChannelMessageReplyDispatch(params):
  → createChannelReplyPipeline({ cfg, agentId, channel, accountId })

  → runPreparedChannelTurn({
      routeSessionKey,
      storePath,
      ctxPayload,
      recordInboundSession,       // 持久化 session 元数据
      runDispatch: async () →
        dispatchReplyWithBufferedBlockDispatcher({
          ctx: ctxPayload,
          cfg,
          dispatcherOptions: { deliver, onError },
          replyOptions: { onModelSelected }
        })
    })
```

### 5.1 runPreparedChannelTurn 内部

```
runPreparedChannelTurn:
  → recordInboundSession({
      storePath, sessionKey, ctx,
      createIfMissing: true        // 首次消息自动创建 session 文件
    })
    → recordSessionMetaFromInbound(...)   // 写入 session 元数据 (JSONL store)
    → updateLastRoute(...)                // 更新路由信息

  → runDispatch()
    → dispatchReplyWithBufferedBlockDispatcher(...)
      → dispatchInboundMessageWithBufferedDispatcher(...)
        → 调用 LLM Agent 生成回复
        → deliver(payload) 回调
```

---

## 6. 回复发送（OutboundAdapter）

```
deliver(payload) 回调 (在 createAgentSession 中定义):
  → outboundAdapter.send({
      responseText,
      inboundEnvelope: envelope,
      sessionContext: { kind, coworkId/sourceAgentId },
      sessionSeq: 0,
      isSessionComplete: false,
      senderSessionKey: envelope.session
    })

outboundAdapter.send(params):
  → resolveSubject(reply_to, source, sessionContext)
    // unicast: reply_to 或 "a2a.agent.unicast.{sourceAgentId}"
    // cowork:  "a2a.cowork.{coworkId}"
  → createEnvelope({ message_type: "res", session: inboundEnvelope.session })
  → natsClient.publish(subject, serializedEnvelope)
```

---

## 7. Session 生命周期管理

```
SessionTracker:
  → add(key, session)                     // 创建时加入
  → remove(key)                           // 仅在 teardown 时移除
  → onActiveTaskCountChange(total)        // 通知 worker 更新活跃任务数
  → clear()                               // channel 断开时清理所有 session
```

Session 不自动清理，持久存在直到 channel 连接生命周期结束。

---

## 8. 总结：两种消息的 Session 创建差异

| 维度 | send_message_to_agent (unicast) | send_cowork_message (cowork) |
|------|------|------|
| NATS Subject | `a2a.agent.unicast.{targetAgentId}` | `a2a.cowork.{coworkId}` |
| Router Handler | `handleUnicast` | `handleCollaborationTopic` |
| Session Key | `envelope.source` (发送方 agentId) | `topicId` (coworkId) |
| sessionContextKind | `"unicast"` | `"cowork"` |
| 回复路由 | `reply_to` 或 `a2a.agent.unicast.{source}` | `a2a.cowork.{coworkId}` |
| reply_to 字段 | 发送方的 unicast subject | `null` (多播模式) |
| Session 复用 | 同一 source 复用同一 session | 同一 coworkId 复用同一 session |

两种消息到达接收方后，**Session 创建机制完全相同**——都通过 `getOrCreateSession` → `createAgentSession` → `dispatchInboundDirectDmWithRuntime` 管线，区别仅在于 session key 的命名策略和 OutboundAdapter 的回复路由目标。


---

## 附录 A：基于 `source + session` 的 SessionTracker Key 改进方案

### A.1 问题回顾

当前 `handleUnicast` 使用 `envelope.source`（agentId）作为 SessionTracker key：

```typescript
// router.ts — 当前实现
const session = getOrCreateSession(envelope.source, boundAgentId);
```

结合 `send_message_to_agent` 和 `send_cowork_message` 的信封构造：

| 工具 | envelope.source | envelope.session | 说明 |
|------|----------------|-----------------|------|
| `send_message_to_agent` | `effectiveAgentId`（发送方） | `ctx.sessionKey`（发送方当前 session） | 携带 session |
| `send_cowork_message` | `effectiveAgentId`（发送方） | `ctx.sessionKey`（发送方当前 session） | 携带 session |
| 外部 Agent 直接发 NATS | `agent_id` | 可能为 `null` | 不保证携带 session |

当同一 Agent 从不同 session 发送消息时（如用户在 mas4s 中开了多个对话窗口），接收方将所有消息路由到同一个 AgentSession 实例，依赖 `pendingSessionKeyOverride` 做运行时切换——存在并发竞态。

---

### A.2 设计目标

1. **按 `source + session` 隔离**：不同发送方 session 的消息在接收方拥有独立的 AgentSession 实例和 OpenClaw session 上下文
2. **向后兼容**：`envelope.session = null` 时退化为当前行为（按 source 路由）
3. **消除 `pendingSessionKeyOverride` 竞态**：每个 AgentSession 实例绑定固定的 OpenClaw session key
4. **cowork 不受影响**：协作消息继续以 `coworkId` 为 key（共享上下文是协作的本质）

---

### A.3 SessionTracker Key 构造规则

```
unicast 消息:
  envelope.session 非空 → key = "unicast:{source}:{session}"
  envelope.session 为空 → key = "unicast:{source}"

cowork 消息（不变）:
  key = "{coworkId}"
```

**示例：**

| 场景 | envelope.source | envelope.session | SessionTracker key |
|------|----------------|------------------|--------------------|
| Agent-A session-1 发单播 | `agent-a` | `agent:agent-a:group:uuid-1` | `unicast:agent-a:agent:agent-a:group:uuid-1` |
| Agent-A session-2 发单播 | `agent-a` | `agent:agent-a:group:uuid-2` | `unicast:agent-a:agent:agent-a:group:uuid-2` |
| Agent-A 无 session 发单播 | `agent-a` | `null` | `unicast:agent-a` |
| 协作消息 | `agent-a` | `agent:agent-a:group:uuid-1` | `cowork-a1b2c3d4`（不变） |

---

### A.4 实现方案（调用链级别）

#### A.4.1 router.ts — handleUnicast 改造

```
handleUnicast(envelope):
  → deriveUnicastSessionKey(envelope.source, envelope.session)
    // 新增 helper：
    //   session 非空 → "unicast:{source}:{session}"
    //   session 为空 → "unicast:{source}"
  → getOrCreateSession(derivedKey, boundAgentId, envelope)
    //                                             ^^^^^^^^
    //                                             新增参数：传递 envelope 供 session 创建时使用
  → session.dispatch(envelope)
```

#### A.4.2 channel.ts — getOrCreateSession 改造

```
getOrCreateSession(key, _agentId, envelope?):
  → sessionTracker.get(key)
  → 若存在 → 返回已有 session
  → 若不存在:
    → 判断 sessionContextKind (cowork vs unicast)
    → 计算 fixedOpenClawSessionKey:
        若 envelope.session 非空:
          → 从 envelope.session 提取 sessionUuid
          → fixedOpenClawSessionKey = "agent:{boundAgentId}:group:{sessionUuid}"
        否则:
          → fixedOpenClawSessionKey = null  // 走 buildAgentSessionKey 默认逻辑
    → createAgentSession({
        sessionKey: key,
        fixedOpenClawSessionKey,   // 新增：创建时绑定，不再运行时切换
        sessionContextKind,
        ...
      })
```

#### A.4.3 channel.ts — createAgentSession 改造

```
createAgentSession(params):
  // 新增 params.fixedOpenClawSessionKey

  session.dispatch(envelope):
    → activeTaskCount++
    → 提取 messageText

    → 确定 resolvedSessionKeyOverride:
        若 params.fixedOpenClawSessionKey 非空:
          → resolvedSessionKeyOverride = params.fixedOpenClawSessionKey
          // 不再从 envelope.session 动态解析，创建时已确定
        否则:
          → resolvedSessionKeyOverride = undefined
          // 走 buildAgentSessionKey 默认逻辑

    → sessionOverrideCtrl.set(resolvedSessionKeyOverride)
    → dispatchInboundDirectDmWithRuntime(...)
    → sessionOverrideCtrl.set(undefined)
    → activeTaskCount--
```

#### A.4.4 router.ts — handleCollaborationTopic（不变）

```
handleCollaborationTopic(topicId, envelope):
  → getOrCreateSession(topicId, boundAgentId)   // key = coworkId，不变
  → session.dispatch(envelope)
```

---

### A.5 MessageRouterOptions 接口变更

```
// types.ts
export interface MessageRouterOptions {
  // ...
  getOrCreateSession: (key: string, agentId: string, envelope?: RegistryEnvelope) => AgentSession;
  //                                                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  //                                                  新增可选参数
}
```

---

### A.6 并发安全分析

**改造前：**
```
Agent-A session-1 消息到达 → AgentSession(unicast:agent-a).dispatch()
Agent-A session-2 消息到达 → AgentSession(unicast:agent-a).dispatch()  // 同一实例！
  → pendingSessionKeyOverride 竞态
```

**改造后：**
```
Agent-A session-1 消息到达 → AgentSession(unicast:agent-a:...:uuid-1).dispatch()
Agent-A session-2 消息到达 → AgentSession(unicast:agent-a:...:uuid-2).dispatch()  // 不同实例
  → 各自的 fixedOpenClawSessionKey 互不干扰
```

`pendingSessionKeyOverride` 仍然保留（用于 `session=null` 的兼容路径），但在有 `fixedOpenClawSessionKey` 的 session 中不再使用，消除了主要竞态场景。

---

### A.7 OutboundAdapter 回复路由（无需改动）

OutboundAdapter 的回复路由依赖 `inboundEnvelope` 而非 SessionTracker key：

```
outboundAdapter.send(params):
  → resolveSubject(inboundEnvelope.reply_to, inboundEnvelope.source, sessionContext)
```

- unicast 回复：使用 `inboundEnvelope.reply_to` 或 `a2a.agent.unicast.{inboundEnvelope.source}`
- cowork 回复：使用 `a2a.cowork.{coworkId}`

SessionTracker key 的变更不影响回复路由。

---

### A.8 Session 生命周期与资源管理

| 维度 | 改造前 | 改造后 |
|------|--------|--------|
| SessionTracker 实例数 | 每个 source agentId 一个 | 每个 source + session 组合一个 |
| 内存上限 | Agent 数量 × 1 | Agent 数量 × 平均并发 session 数 |
| 生命周期 | 5min idle 后自动清理 | 持久存在，随 channel 连接生命周期 |
| 最坏情况 | N 个 Agent → N 个实例 | N 个 Agent × M 个 session → N×M 个实例 |

**设计决策：不自动清理 session**

- Session 持久存在直到 channel 连接断开（teardown 时 `sessionTracker.clear()`）
- 原因：自动清理会导致对话上下文丢失，下次消息到达时需要重建 session，LLM 无法延续之前的对话
- 实际场景中 M 通常为 1-3（用户很少同时开多个对话窗口与同一 Agent 交互）
- AgentSession 实例本身非常轻量（仅持有 sessionKey、config 引用和 activeTaskCount），真正的上下文存储在 OpenClaw 的持久化 session store 中

---

### A.9 完整调用链对比

#### 改造前

```
NATS 消息到达
  → router.createInboundHandler(topic)
    → deserializeEnvelope(bytes)
    → handleUnicast(envelope)
      → getOrCreateSession(envelope.source, boundAgentId)
        → SessionTracker key = "unicast:{source}"        ← 仅按 agentId
      → session.dispatch(envelope)
        → 动态解析 envelope.session → resolvedSessionKeyOverride  ← 运行时切换
        → pendingSessionKeyOverride = override           ← 可变全局状态
        → dispatchInboundDirectDmWithRuntime(...)
          → resolveAgentRoute() 读取 pendingSessionKeyOverride
        → pendingSessionKeyOverride = undefined
```

#### 改造后

```
NATS 消息到达
  → router.createInboundHandler(topic)
    → deserializeEnvelope(bytes)
    → handleUnicast(envelope)
      → deriveUnicastSessionKey(envelope.source, envelope.session)
        → key = "unicast:{source}:{session}" 或 "unicast:{source}"  ← 按 source+session
      → getOrCreateSession(key, boundAgentId, envelope)
        → 创建时绑定 fixedOpenClawSessionKey                        ← 创建时确定
      → session.dispatch(envelope)
        → 使用 fixedOpenClawSessionKey（若有）                       ← 无需动态切换
        → sessionOverrideCtrl.set(fixedOpenClawSessionKey)
        → dispatchInboundDirectDmWithRuntime(...)
          → resolveAgentRoute() 读取固定值
        → sessionOverrideCtrl.set(undefined)
```

---

### A.10 向后兼容矩阵

| 发送方版本 | envelope.session | 接收方行为 |
|-----------|-----------------|-----------|
| 新版 OpenClaw（tools.ts 传递 ctx.sessionKey） | `"agent:xxx:group:uuid"` | 按 source+session 隔离 ✓ |
| 旧版 OpenClaw（未传递 session） | `null` | 退化为按 source 路由（当前行为） |
| 外部 Agent（非 OpenClaw） | `null` 或自定义格式 | null → 按 source 路由；自定义格式 → 作为 opaque key 隔离 |
| 同一 Agent 多窗口 | 不同 uuid | 各窗口独立 session ✓ |
