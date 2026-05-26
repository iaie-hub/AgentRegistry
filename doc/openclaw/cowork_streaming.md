# 多 Agent 实时显示流机制（带外追加协议）

> [!NOTE]
> 本文档描述 Gateway 层的带外追加协议（Out-of-band Message Append），用于在多 Agent 协同中实时呈现异步响应。
> 关于协作发起机制的整体架构，请参阅 [协作发起机制](./cowork.md)。
> 关于协作全生命周期分析，请参阅 [协作全生命周期](./cowork_lifecycle.md)。

---

在多 Agent 协同和 A2A 消息通信中，外部被调用的 Agent 异步回传的响应消息（`message_type === "res"`）通过 NATS 消息平面回到 Gateway。为了在主会话及参与者的活动会话中实时、高频地呈现这些响应，网关引入了**带外追加协议（Out-of-band Message Append）**。

## 1. 实时流架构

```text
NATS 响应 (res, request_id = A)
  → MessageRouter (extensions/agent-registry) 捕获并绕过大模型
       └─ [核心实时流] 触发标准的 "chat" 带外事件，通过独立的 runId 进行闭环广播：
            1. 触发 stream="assistant" 流式输入事件 (runId = msg_id, senderLabel = envelope.source)
            2. 触发 stream="lifecycle" 结束事件 (phase="end")
                 → Gateway 转换为 chat-final 消息 (state = "final", runId = msg_id)
                      → Web UI 接收后，自动在会话底部增量追加（Append）独立气泡！
            3. 持久化到 transcript (emitSessionTranscriptUpdate)
                 → content 使用 array 格式与 emitChatFinal 对齐
                 → 确保 preserveOptimisticTailMessages 签名匹配去重
```

## 2. 核心技术优势

- **零前端修改：** 充分利用了前端 UI 既有的带外消息处理逻辑（`ui/src/ui/controllers/chat.ts` 中对非当前活跃 `chatRunId` 的 `final` 事件进行气泡增量追加的机制），不需要对前端页面进行任何代码变动。
- **防止槽位覆盖（Slot Collision）：** 使用每条响应消息唯一的 `message_id` 代替父级 `request_id` 作为事件的 `runId` 发送。前端会为每个响应创建全新的、独立的对话气泡，彻底避免了多个 Agent 响应流在同一个气泡中相互覆盖的情况。
- **绕过延迟加载锁：** 由于大模型最终会输出主会话的最终结论，前端会为了防抖自动延迟（Deferred）常规的数据库历史加载。本带外协议通过直接分发标准的 `chat` WS 实时帧实现毫秒级实时弹出，无需等待数据库历史重新拉取，确保多智能体协同讨论过程极速顺畅呈现在用户面前。

## 3. 去重机制与 content 格式对齐（双渲染修复）

> [!IMPORTANT]
> `emitSessionTranscriptUpdate` 的 `content` 字段必须使用 **array 格式**（`[{ type: "text", text }]`），与 `emitChatFinal` 产生的消息格式一致。

**问题根因：**

`res` 消息的处理产生两条路径同时向前端输出消息：

| 路径 | 机制 | 输出格式 |
|------|------|----------|
| 路径 1：实时流 | `emitAgentEvent(stream="assistant")` + `emitAgentEvent(stream="lifecycle" phase="end")` → `emitChatFinal` → WS `chat` 事件 `state="final"` | `content: [{ type: "text", text }]` |
| 路径 2：DB 持久化 | `emitSessionTranscriptUpdate` → 写入 transcript → 触发历史重载 | 必须与路径 1 一致 |

前端通过 `preserveOptimisticTailMessages` 进行去重，核心比较逻辑是 `messageDisplaySignature`：

```typescript
// ui/src/ui/controllers/chat.ts
function messageDisplaySignature(message: unknown): string | null {
  const role = normalizeLowercaseStringOrEmpty(message.role);
  const text = extractText(message)?.trim();
  if (text) return `${role}:text:${text}`;
  // ...
}
```

如果路径 2 使用 `content: text`（string 格式），而路径 1 使用 `content: [{ type: "text", text }]`（array 格式），`extractText` 可能产生不同结果，导致签名不匹配，历史重载时无法去重，消息被重复追加 → **双渲染**。

**修复措施：**

1. **移除冗余的 `stream: "agent"` 观测事件**：之前代码同时发送 `stream: "agent"`（使用 `runId: request_id`）和 `stream: "assistant"`（使用 `runId: message_id`），产生多余的 WS 广播。
2. **统一 content 格式**：`emitSessionTranscriptUpdate` 的 `content` 从 `text`（string）改为 `[{ type: "text", text }]`（array），与 `emitChatFinal` 输出格式完全一致。

```diff
 emitSessionTranscriptUpdate({
   sessionFile: envelope.session,
   sessionKey: envelope.session,
   messageId: envelope.message_id,
   message: {
     role: "assistant",
-    content: text,
+    content: [{ type: "text", text }],
     timestamp: Date.now(),
     sourceAgentId: envelope.source,
     senderLabel: envelope.source,
   },
 });
```
