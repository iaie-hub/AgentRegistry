# RegistryEnvelope 添加 `session` 字段 — 完整实现方案

## 一、设计目标

使 agent 支持多会话并行发起协作和响应协作。具体场景：

1. **OpenClaw 对话中发起协作**：用户在 OpenClaw 的某个 session 中与 agent 对话，agent 通过 `send_message_to_agent` 或 `create_cowork` 发起 A2A 通信。接收方需要知道响应应路由回哪个 session。
2. **aiemas UI 中发起协作**：用户在 aiemas 的某个 session（格式 `agent:{agentId}:group:{sessionUuid}`）中对话，agent 发起 A2A 通信。接收方的响应需要路由回发起方的正确 session。
3. **接收方响应路由**：接收方 agent 收到带 `session` 字段的消息后，需要将响应路由到自身对应的 session（由级联创建机制保证存在）。

---

## 二、`session` 字段定义

### 格式

采用 aiemas 的 sessionKey 格式：`agent:{agentId}:group:{sessionUuid}`

### 语义

标识发送方 agent 当前所在的 OpenClaw session key。接收方可据此：
- 确定响应应路由回发送方的哪个 session
- 在自身找到对应的 session（通过共享的 `sessionUuid` 部分）

### 字段规则

| 场景 | session 值 |
|------|-----------|
| Agent 从 aiemas 级联 session 发出消息 | `agent:{agentId}:group:{sessionUuid}` |
| Agent 从 OpenClaw 普通 session 发出消息 | 当前 OpenClaw session key（如 `agent:{agentId}:main` 或 `agent:{agentId}:agent-registry:direct:{peerId}`） |
| Registry 自身发出的消息 | `null` |
| 旧版 Agent 不支持此字段 | `null`（缺省） |

### 信封示例

```json
{
  "message_id":   "550e8400-e29b-41d4-a716-446655440000",
  "request_id":   "a1b2c3d4-0000-0000-0000-000000000001",
  "message_type": "req",
  "timestamp":    1784022000000,
  "source":       "agent-001",
  "session":      "agent:agent-001:group:550e8400-e29b-41d4-a716-446655440000",
  "seq":          1,
  "action":       "message",
  "resource_type":"agent",
  "payload":      { "text": "请帮我创建一台 4C8G 虚拟机" },
  "reply_to":     "a2a.agent.unicast.agent-001"
}
```

### 字段说明（新增行）

| 字段 | 类型 | 说明 |
|------|------|------|
| `session` | `string?` | 发送方当前 session key。格式为 `agent:{agentId}:group:{sessionUuid}`。用于多会话并行场景下标识消息所属的会话上下文。Registry 发送时为 `null`；Agent 发送时填写当前 session key |

---

## 三、修改范围

### 3.1 AgentRegistry 服务端（Python）

#### `src/agent_registry/models/envelope.py`

```python
class RegistryEnvelope(BaseModel):
    # ... 现有字段 ...
    session: Optional[str] = None  # 新增：发送方 session key
```

- 可选字段，默认 `null`
- 不加入 `_validate_non_empty_fields` 校验（允许为 null）
- Registry 自身构造的响应/事件信封中 `session` 保持 `null`

#### `src/agent_registry/core/registry_service.py`

无逻辑修改。session 字段透传，Registry 构造响应时不设置 session。

#### `src/agent_registry/core/collaboration.py`

无逻辑修改。session 字段透传。

#### `src/agent_registry/core/message.py`

无逻辑修改。

---

### 3.2 AgentRegistry 测试（Python）

#### `tests/test_models.py` 新增用例

```python
class TestRegistryEnvelope:
    # ... 现有测试 ...

    def test_session_field_defaults_to_none(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs())
        assert env.session is None

    def test_session_field_accepts_valid_session_key(self):
        env = RegistryEnvelope(
            **self._valid_envelope_kwargs(
                session="agent:agent-001:group:550e8400-e29b-41d4-a716-446655440000"
            )
        )
        assert env.session == "agent:agent-001:group:550e8400-e29b-41d4-a716-446655440000"

    def test_session_field_accepts_null(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs(session=None))
        assert env.session is None

    def test_session_field_round_trip_serialization(self):
        session_key = "agent:orchestrator:group:abc12345-def6-7890-abcd-ef1234567890"
        env = RegistryEnvelope(**self._valid_envelope_kwargs(session=session_key))
        json_bytes = env.model_dump_json().encode()
        restored = RegistryEnvelope.model_validate_json(json_bytes)
        assert restored.session == session_key
```

#### `tests/test_registry_service.py` / `tests/test_collaboration.py`

- 验证带 session 字段的信封能正常被解析和处理
- 验证响应信封中 session 字段为 null（Registry 自身不产生 session）

---

### 3.3 AgentRegistry 文档

#### `doc/registry/api_mq.md`

- 消息信封 JSON 示例中新增 `"session": null` 字段
- 字段说明表新增 `session` 行
- 所有消息示例中补充 `"session"` 字段（Registry 发出的为 `null`，Agent 发出的可示例为具体值）

---

### 3.4 AieClaw 插件端 — 类型与序列化

#### `extensions/agent-registry/src/types.ts`

```typescript
export interface RegistryEnvelope {
  // ... 现有字段 ...
  /** 发送方 session key; null if not in a session context */
  session: string | null;
}
```

#### `extensions/agent-registry/src/envelope.ts`

`deserializeEnvelope()`：`session` 不在 `REQUIRED_NON_NULL_FIELDS` 中；缺失时默认为 `null`（与 `reply_to` 相同处理）：

```typescript
// 在 deserializeEnvelope 中，与 reply_to 相同处理
if (obj.session === undefined) {
  obj.session = null;
}
```

`createEnvelope()`：签名新增可选 `session` 参数，默认 `null`：

```typescript
export function createEnvelope(
  fields: Omit<RegistryEnvelope, "message_id" | "timestamp"> &
    Partial<Pick<RegistryEnvelope, "message_id" | "timestamp" | "session">>,
): RegistryEnvelope {
  return {
    message_id: fields.message_id ?? uuidv4(),
    timestamp: fields.timestamp ?? Date.now(),
    request_id: fields.request_id,
    message_type: fields.message_type,
    source: fields.source,
    seq: fields.seq,
    action: fields.action,
    resource_type: fields.resource_type,
    payload: fields.payload,
    reply_to: fields.reply_to,
    session: fields.session ?? null,
  };
}
```

---

### 3.5 AieClaw 插件端 — 发送时填充 session

#### `extensions/agent-registry/src/types.ts` — `OutboundSendParams` 新增

```typescript
export interface OutboundSendParams {
  // ... 现有字段 ...
  /** 当前 session 的 key，填入 outbound envelope 的 session 字段 */
  senderSessionKey?: string;
}
```

#### `extensions/agent-registry/src/outbound.ts` — `send()` 构造 envelope 时

```typescript
const envelope = createEnvelope({
  request_id: uuidv4(),
  message_type: "req",
  source: getAgentId(),
  seq,
  action,
  resource_type: resourceType,
  payload,
  reply_to: null,
  session: params.senderSessionKey ?? null,  // 新增
});
```

#### `extensions/agent-registry/src/unicast-sender.ts` — `SendMessageParams` 新增

```typescript
export interface SendMessageParams {
  // ... 现有字段 ...
  /** 发送方当前 session key，填入 envelope.session */
  senderSessionKey?: string;
}
```

构造 envelope 时：

```typescript
const envelope = createEnvelope({
  request_id: uuidv4(),
  message_type: "req",
  source: agentId,
  seq: 0,
  action,
  resource_type: "agent",
  payload: { text, ...metadata },
  reply_to: replyTo,
  session: params.senderSessionKey ?? null,  // 新增
});
```

#### `extensions/agent-registry/src/cowork-initiator.ts` — `CreateCoworkParams` 新增

```typescript
export interface CreateCoworkParams {
  // ... 现有字段 ...
  /** 发起方当前 session key */
  senderSessionKey?: string;
}
```

构造 envelope 时：

```typescript
const envelope = createEnvelope({
  // ... 现有字段 ...
  session: params.senderSessionKey ?? null,  // 新增
});
```

---

### 3.6 AieClaw 插件端 — 接收时利用 session 路由

#### 核心问题

接收方收到带 `envelope.session` 的消息后，如何路由到自身正确的 session？

#### 路由逻辑

1. 收到 inbound envelope，提取 `envelope.session`（如 `agent:agent-001:group:abc123`）
2. 从中提取 `sessionUuid`（`abc123`）
3. 用接收方自身的 `boundAgentId` + 相同的 `sessionUuid` 构造本地 session key：`agent:{boundAgentId}:group:abc123`
4. 检查该 session 是否存在（由级联创建机制保证）
5. 若存在，使用该 key 作为 `route.sessionKey`；若不存在，回退到默认路由

#### `extensions/agent-registry/src/channel.ts` — `createAgentSession` 修改

在 `dispatch` 方法中，解析 `envelope.session` 并设置路由 override：

```typescript
async dispatch(envelope: RegistryEnvelope): Promise<void> {
  activeTaskCount++;
  try {
    // 解析 envelope.session → 构造本地 session key
    let sessionKeyOverride: string | undefined;
    if (envelope.session) {
      const parts = envelope.session.split(":");
      // 格式: agent:{agentId}:group:{sessionUuid}
      if (parts.length >= 4 && parts[0] === "agent" && parts[2] === "group") {
        const sessionUuid = parts.slice(3).join(":");  // 支持 UUID 中含冒号的情况
        sessionKeyOverride = `agent:${boundAgentId}:group:${sessionUuid}`;
      }
    }

    // 设置 pending override，让 resolveAgentRoute 使用
    pendingSessionKeyOverride = sessionKeyOverride;
    try {
      await dispatchInboundDirectDmWithRuntime({ ... });
    } finally {
      pendingSessionKeyOverride = undefined;
    }
  } finally {
    activeTaskCount--;
  }
}
```

#### `extensions/agent-registry/src/channel.ts` — `resolveAgentRoute` override 修改

```typescript
// 模块级变量（在 createAgentSession 工厂函数的闭包中）
let pendingSessionKeyOverride: string | undefined;

// resolveAgentRoute override
resolveAgentRoute: (routeParams: any) => {
  const route = channelRuntime.routing.resolveAgentRoute(routeParams);
  if (boundAgentId) {
    route.agentId = boundAgentId;

    if (pendingSessionKeyOverride) {
      // 使用 envelope.session 派生的 session key
      route.sessionKey = pendingSessionKeyOverride;
      route.mainSessionKey = buildAgentMainSessionKey({
        agentId: boundAgentId,
        mainKey: "main",
      }).toLowerCase();
      route.lastRoutePolicy = "session";
    } else {
      // 原有逻辑：按 channel/peer 路由
      const dmScope = routeParams.cfg?.session?.dmScope ?? "main";
      const identityLinks = routeParams.cfg?.session?.identityLinks;
      route.sessionKey = buildAgentSessionKey({
        agentId: boundAgentId,
        channel: routeParams.channel,
        accountId: routeParams.accountId,
        peer: routeParams.peer,
        dmScope,
        identityLinks,
      }).toLowerCase();
      route.mainSessionKey = buildAgentMainSessionKey({
        agentId: boundAgentId,
        mainKey: "main",
      }).toLowerCase();
      route.lastRoutePolicy = route.sessionKey === route.mainSessionKey ? "main" : "session";
    }
  }
  return route;
},
```

---

### 3.7 AieClaw 插件端 — 回复时携带 session

当 agent 处理完消息并通过 outbound 发送回复时，将自身当前 session key 填入 outbound envelope 的 `session` 字段。

#### `channel.ts` 中 `deliver` 回调修改

```typescript
deliver: async (payload) => {
  const responseText = /* ... 现有逻辑 ... */;

  if (responseText) {
    const sessionContext = /* ... 现有逻辑 ... */;

    await outboundAdapter.send({
      responseText,
      inboundEnvelope: envelope,
      sessionContext,
      sessionSeq: 0,
      isSessionComplete: false,
      // 新增：填入自身 session key
      senderSessionKey: sessionKeyOverride ?? undefined,
    });
  }
},
```

---

### 3.8 AieClaw 插件端 — 工具层传递 session

#### 问题

`send_message_to_agent` 工具在执行时，需要获取当前 session 的 key 以填入 envelope.session。

#### 方案 A：runtime 注入（推荐）

在 `AgentRegistryToolRuntime` 中新增获取当前 session key 的能力：

```typescript
// types 或 tools.ts 中
export interface AgentRegistryToolRuntime {
  createCowork(params: CreateCoworkParams): Promise<CreateCoworkResult>;
  sendMessage(params: SendMessageParams): SendMessageResult;
  discoverAgents(params?: DiscoverAgentsParams): Promise<DiscoverAgentsResult>;
  /** 获取当前执行上下文的 session key */
  getCurrentSessionKey?: () => string | undefined;
}
```

在 `channel.ts` 注入时，通过 OpenClaw 的 tool execution context 获取当前 session key：

```typescript
const agentRegistryApi = {
  // ... 现有方法 ...
  getCurrentSessionKey: () => {
    // 从 tool execution context 获取当前 session key
    // 具体实现取决于 OpenClaw 的 tool context 传递机制
    return currentToolSessionKey;
  },
};
```

`tools.ts` 中 `send_message_to_agent` 执行时：

```typescript
async execute(_toolCallId: string, params: unknown) {
  const rt = getRuntime();
  const senderSessionKey = rt.getCurrentSessionKey?.();

  const result = rt.sendMessage({
    targetAgentId,
    text,
    action,
    senderSessionKey,
  });
  // ...
}
```

#### 方案 B：工具参数显式传入（备选）

在 `send_message_to_agent` 工具参数中新增可选的 `session_key` 字段：

```typescript
parameters: {
  type: "object",
  properties: {
    // ... 现有参数 ...
    session_key: {
      type: "string",
      description: "当前 session key（可选）。如果在级联 session 中，填入当前 session key 以支持多会话路由。",
    },
  },
  required: ["target_agent_id", "text"],
},
```

由 agent 的 AGENTS.md 指导其在调用时传入当前 session key。

---

### 3.9 AieClaw 测试

#### `__tests__/envelope.test.ts` 新增

```typescript
// arbRegistryEnvelope arbitrary 新增 session 字段
const arbRegistryEnvelope: fc.Arbitrary<RegistryEnvelope> = fc.record({
  // ... 现有字段 ...
  session: fc.oneof(fc.constant(null), arbNonEmptyString),
});

// round-trip 测试验证 session 字段
it("deserializeEnvelope(serializeEnvelope(e)) preserves session field", () => {
  fc.assert(
    fc.property(arbRegistryEnvelope, (envelope) => {
      const bytes = serializeEnvelope(envelope);
      const parsed = deserializeEnvelope(bytes);
      expect(parsed.session).toBe(envelope.session);
    }),
  );
});

// 单元测试
it("allows missing 'session' and defaults it to null", () => {
  const incomplete = { ...validEnvelopeObj } as Record<string, unknown>;
  delete incomplete.session;
  const bytes = new TextEncoder().encode(JSON.stringify(incomplete));
  const result = deserializeEnvelope(bytes);
  expect(result.session).toBeNull();
});

it("accepts session as a valid sessionKey string", () => {
  const withSession = {
    ...validEnvelopeObj,
    session: "agent:agent-001:group:abc12345-def6-7890-abcd-ef1234567890",
  };
  const bytes = new TextEncoder().encode(JSON.stringify(withSession));
  const result = deserializeEnvelope(bytes);
  expect(result.session).toBe("agent:agent-001:group:abc12345-def6-7890-abcd-ef1234567890");
});
```

#### `__tests__/outbound.test.ts` 新增

- 验证 `senderSessionKey` 传入时，outbound envelope 的 `session` 字段正确填充
- 验证 `senderSessionKey` 未传入时，outbound envelope 的 `session` 为 `null`

---

## 四、消息流程示例

### 场景：aiemas 用户在 session 中发起 A2A 通信

```
用户 → aiemas UI → chat.send(sessionKey="agent:orchestrator:group:abc123", text="查询虚拟机列表")
  │
  ▼
OpenClaw session (agent:orchestrator:group:abc123) 处理
  │  agent 决定需要调用 aieiaas-resource
  │
  ▼
agent 调用 send_message_to_agent(target="aieiaas-resource", text="列出所有VM")
  │
  ▼
unicast-sender 构造 envelope:
  {
    source: "orchestrator",
    session: "agent:orchestrator:group:abc123",   ← 新增
    action: "message",
    payload: { text: "列出所有VM" },
    reply_to: "a2a.agent.unicast.orchestrator"
  }
  │  publish → a2a.agent.unicast.aieiaas-resource
  ▼
aieiaas-resource 的 agent-registry 插件收到消息
  │
  ├─ 解析 envelope.session = "agent:orchestrator:group:abc123"
  ├─ 提取 sessionUuid = "abc123"
  ├─ 构造本地 session key = "agent:aieiaas-resource:group:abc123"
  │   （由级联创建机制保证该 session 已存在）
  ├─ 路由到该 session 处理消息
  │
  ▼
aieiaas-resource 处理完毕，通过 outbound 回复:
  {
    source: "aieiaas-resource",
    session: "agent:aieiaas-resource:group:abc123",  ← 自身 session
    action: "message",
    payload: { text: "VM列表: ..." }
  }
  │  publish → a2a.agent.unicast.orchestrator
  ▼
orchestrator 的 agent-registry 插件收到回复
  │
  ├─ 解析 envelope.session = "agent:aieiaas-resource:group:abc123"
  ├─ 提取 sessionUuid = "abc123"
  ├─ 构造本地 session key = "agent:orchestrator:group:abc123"
  ├─ 路由到该 session（即用户正在对话的 session）
  │
  ▼
用户在 aiemas UI 中看到回复
```

### 场景：OpenClaw 普通对话中发起协作

```
用户 → OpenClaw UI → chat.send(sessionKey="agent:main:main", text="帮我部署模型")
  │
  ▼
OpenClaw session (agent:main:main) 处理
  │  agent 决定发起协作
  │
  ▼
agent 调用 create_cowork(name="模型部署策略")
  │
  ▼
cowork-initiator 构造 envelope:
  {
    source: "main-agent",
    session: "agent:main:main",   ← 当前 session key
    action: "cowork_create",
    ...
  }
  │
  ▼
Registry 创建协作 → 广播 cowork.created
  │
  ▼
其他 agent 收到广播，决定加入
  │  join 消息中 session 为各自的 session key
  │
  ▼
协作消息中每个 agent 都携带自己的 session key
  → 接收方据此路由到正确的 session
```

---

## 五、向后兼容性

| 场景 | 行为 |
|------|------|
| 旧版 Agent 不发送 `session` | 接收方 `envelope.session` 为 `null`，回退到默认路由（按 `source` 路由），行为与当前一致 |
| 新版 Agent 发送 `session` 给旧版 Registry | Pydantic 有默认值，不报错；字段被忽略 |
| 新版 Registry 响应带 `session: null` 给旧版 Agent | 旧版 Agent 解析 JSON 时忽略未知字段 |
| 非级联 session 场景（无 `group:` 格式） | `session` 字段仍可填入 OpenClaw 标准 session key（如 `agent:main:main`），接收方直接使用 |
| 接收方找不到对应 session | 回退到默认路由（按 source 路由到 per-peer session），不报错 |

---

## 六、不涉及的修改

- **AgentRegistry UI**（`ui/`）：不解析 RegistryEnvelope，无需修改
- **NATS 适配器**（`mq/nats_adapter.py`）：纯传输层，不感知字段
- **存储层**（`core/storage.py`）：不存储信封
- **aiemas gateway-bridge**：当前 A2A 通信通过 agent-registry 插件的 tools 发起，session 信息由插件层自动填充，gateway-bridge 无需修改

---

## 七、待确认事项

1. **tool execution context 传递 session key**：OpenClaw 的 tool 执行上下文是否能获取当前 session key？如果不能，需要在 `send_message_to_agent` 工具参数中显式要求 agent 传入（方案 B）。
2. **非级联 session 的路由回退**：当 `envelope.session` 中的 sessionUuid 在接收方不存在对应 session 时（例如未执行级联创建），建议回退到默认路由而非报错。
3. **cowork 场景的 session**：协作会话中多个 agent 发言时，`session` 字段应填写各自的 session key，这样其他 agent 回复时知道路由目标。

---

## 八、实施顺序建议

1. **Phase 1 — 协议层** ✅：修改 envelope 模型（Python + TypeScript）、文档、测试。纯 additive，不影响现有行为。
2. **Phase 2 — 发送端** ✅：修改 outbound / unicast-sender / cowork-initiator，在发送时填充 session 字段。
3. **Phase 3 — 接收端** ✅：修改 channel.ts 的路由逻辑，利用 envelope.session 路由到正确 session。
4. **Phase 4 — 工具层** ✅：工具改为 factory 模式注册，从 `ctx.sessionKey` 获取当前 session key 并传入发送方法。
