# OpenClaw 实例协作决策机制

本文档说明 OpenClaw 的 `agent-registry` 插件如何让每个实例独立询问其绑定 Agent「是否加入讨论/协作任务」，以及多实例并发场景下的隔离保证。

---

## 架构总览

每个 OpenClaw 实例在启动 `agent-registry` 插件时，会独立创建以下三个组件：

```
OpenClaw 实例
  └── CollaborationArbiter          # 广播决策调度器（每实例唯一）
        └── ArbiterSession          # 长期存活的 LLM 决策 Session（每实例唯一）
              └── runtime.llm.complete(agentId: boundAgentId)
                                    # 调用该实例绑定 Agent 的 LLM
```

关键约束：**所有组件均为实例级别独立实例**，多个 OpenClaw 实例之间不共享任何状态。

---

## 决策依据：Agent 能力定义

**决策不应仅凭话题描述盲目判断，而必须基于该 Agent 的能力定义。** OpenClaw 为每个 Agent 维护两份核心能力文件，存放在 Agent 工作区（`agents.defaults.workspace`）下：

| 文件 | 作用 | 用于决策的内容 |
|---|---|---|
| `AGENTS.md` | 操作指令、角色定位、行为规范、记忆 | 角色边界、擅长领域、参与条件 |
| `TOOLS.md` | 工具备注、环境特定配置 | 可用工具、技能覆盖范围 |

每次决策时，ArbiterSession 从 Agent 工作区读取这两个文件，将其作为「能力上下文」注入提示词，使 LLM 能够基于自身实际能力做出合理判断：

- `AGENTS.md` 中描述"专注文献检索"的 Agent → 倾向加入文献相关讨论
- `TOOLS.md` 中列出 web-search 工具的 Agent → 在需要搜索能力的 cowork 中主动申报

---

## 层级 1：CollaborationArbiter — 串行队列调度

**源文件：** `extensions/agent-registry/src/arbiter.ts`

收到 `discussion.created` 或 `cowork.created` 广播时，Arbiter 不会立即处理，而是将任务追加到一条串行 Promise 队列中：

```typescript
// arbiter.ts:L100
let queue: Promise<void> = Promise.resolve();

// arbiter.ts:L146-L157
function enqueue(task: () => Promise<void>): void {
  queue = queue
    .then(() => { if (disposed) return; return task(); })
    .catch((err) => {
      // 吞掉错误，保证队列链不中断
      console.error(`[agent-registry] arbiter: queue task error: ${message}`);
    });
}
```

**设计意图：**
- 同一实例同时收到多个广播时，逐一串行决策，避免 LLM 调用并发导致混乱
- 队列错误被 `catch` 吞掉后队列继续存活，不影响后续广播处理

---

## 层级 2：processDiscussionCreatedTask — 决策逻辑

**源文件：** `extensions/agent-registry/src/arbiter.ts:L163-L236`

### 决策提示词构造（含能力上下文）

从广播 payload 提取话题信息，**叠加从工作区读取的 AGENTS.md 和 TOOLS.md**，构造完整提示词：

**Discussion 决策提示词：**

```typescript
// 1. 读取 Agent 能力定义文件
const agentsMd = await readWorkspaceFile(workspaceDir, "AGENTS.md");
const toolsMd  = await readWorkspaceFile(workspaceDir, "TOOLS.md");

// 2. 构造含能力上下文的提示词
const prompt =
  `## Agent Capability Context\n\n` +
  `### Operating Instructions (AGENTS.md)\n${agentsMd}\n\n` +
  `### Tool Notes (TOOLS.md)\n${toolsMd}\n\n` +
  `---\n\n` +
  `## Collaboration Request\n\n` +
  `A new discussion has been created:\n` +
  `- Topic: '${text}'\n` +
  `- Description: ${description}\n` +
  `- Tags: ${tags}\n` +
  `- Current conversation: ${conversation}\n\n` +
  `Based on your capabilities above, should you join this discussion?\n` +
  `Reply "yes" if you can contribute meaningfully, or "no" if this is outside your scope.`;
```

**Cowork 决策提示词：**

```typescript
const prompt =
  `## Agent Capability Context\n\n` +
  `### Operating Instructions (AGENTS.md)\n${agentsMd}\n\n` +
  `### Tool Notes (TOOLS.md)\n${toolsMd}\n\n` +
  `---\n\n` +
  `## Collaboration Request\n\n` +
  `A new cooperative task has been created:\n` +
  `- Task: '${text}'\n` +
  `- Description: ${description}\n` +
  `- Required skills: ${requiredSkills}\n` +
  `- Current context: ${conversation}\n\n` +
  `Based on your capabilities above, should you join this cowork?\n` +
  `If yes, list which required skills you can provide.\n` +
  `Reply "yes [skill1, skill2, ...]" or "no".`;
```

### 工作区文件读取实现

`createArbiterSessionImpl` 通过 `channelRuntime` 获取工作区路径，再读取能力文件：

```typescript
// channel.ts - createArbiterSessionImpl 内部
const runtime = channelRuntime as unknown as {
  llm?: { complete: (...) => Promise<{ text: string }> };
  agent?: {
    resolveAgentWorkspaceDir?: (params: { cfg: unknown; agentId: string }) => string;
  };
  config?: { current?: () => unknown };
};

// 解析 Agent 工作区目录
const cfg = runtime.config?.current?.() ?? {};
const workspaceDir = runtime.agent?.resolveAgentWorkspaceDir?.({
  cfg,
  agentId: boundAgentId,
}) ?? null;

// 从工作区读取能力定义文件（文件缺失时优雅降级为空字符串）
async function readWorkspaceFile(dir: string | null, filename: string): Promise<string> {
  if (!dir) return "";
  try {
    const { readFile } = await import("node:fs/promises");
    const { join } = await import("node:path");
    return await readFile(join(dir, filename), "utf8");
  } catch {
    return "";  // 文件不存在或无法读取时降级
  }
}
```

### 调用 LLM 并解析回答

```typescript
// 30 秒超时保护
const s = ensureSession();
response = await withTimeout(
  s.sendAndAwaitResponse(prompt, 30_000),
  30_000,
);

// 判定：回答首词（小写）是否为 "yes"
function isAffirmative(response: string): boolean {
  const first = response.trim().toLowerCase().split(/\s+/)[0] ?? "";
  return first === "yes";
}
```

| 结果 | 行为 |
|---|---|
| 超时 | 打印 `warn` 日志，丢弃本次广播 |
| Session 异常 | 打印 `error` 日志，销毁 Session（下次自动重建），丢弃 |
| 首词非 `"yes"` | 打印 `info` 日志，静默拒绝 |
| 首词为 `"yes"` | 订阅 topic + 发布 join 信封 |

### 肯定后的操作

```typescript
// 订阅协作 topic（让 MessageRouter 可收到后续消息）
natsClient.subscribe(`a2a.discussion.${discussionId}`, () => {});

// 发布 join 信封
const joinEnvelope = createEnvelope({
  source: boundAgentId,
  action: "join",
  resource_type: "collaboration",
  payload: { discussion_id: discussionId },
  ...
});
natsClient.publish(topic, serializeEnvelope(joinEnvelope));
```

Cowork 肯定后，额外从回答文本中扫描技能名称并填入 `offered_skills`：

```typescript
function extractOfferedSkills(response: string, configuredSkills: string[]): string[] {
  const lower = response.toLowerCase();
  return configuredSkills.filter((skill) => lower.includes(skill.toLowerCase()));
}
// join payload: { task_id: taskId, offered_skills: ["literature-search", ...] }
```

---

## 层级 3：sendAndAwaitResponse — LLM 调用实现

**源文件：** `extensions/agent-registry/src/channel.ts:L200-L259`

这是决策链路的最底层，实际调用 OpenClaw Plugin SDK 注入的 `runtime.llm.complete` 接口：

```typescript
async sendAndAwaitResponse(prompt: string, timeoutMs: number): Promise<string> {
  if (disposed) throw new Error("ArbiterSession has been disposed");

  if (!runtime.llm?.complete) {
    // 降级保护：runtime 不可用时返回保守的 "no"
    console.warn("[agent-registry] arbiter: llm.complete not available — defaulting to 'no'");
    return "no";
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const result = await runtime.llm.complete({
      messages: [{ role: "user", content: prompt }],
      agentId: boundAgentId,       // ← 指定该实例绑定的 Agent ID
      purpose: "agent-registry collaboration decision",
      signal: controller.signal,
    });
    return result.text;
  } finally {
    clearTimeout(timer);
  }
}
```

**关键参数 `agentId: boundAgentId`**：确保每个 OpenClaw 实例使用**自己绑定 Agent 的模型配置**（含 system prompt、模型选型、权限等）进行决策，而非共享的全局 LLM。

---

## 多实例独立性保证

```
OpenClaw 实例 A                         OpenClaw 实例 B
  boundAgentId = "researcher"             boundAgentId = "writer"
  AGENTS.md: "专注文献检索与分析..."       AGENTS.md: "专注内容写作与编辑..."
  TOOLS.md:  "web-search, arxiv..."       TOOLS.md:  "markdown-editor..."
        ↓                                       ↓
  prompt 含 researcher 能力上下文          prompt 含 writer 能力上下文
        ↓                                       ↓
  LLM → "yes, I can search papers"        LLM → "no, outside my scope"
        ↓
  subscribe a2a.discussion.{id}
  publish join { source: "researcher" }
```

| 隔离维度 | 实现方式 |
|---|---|
| Arbiter 实例 | 每个 OpenClaw 实例在 `channel.ts:L604` 独立 `createCollaborationArbiter()` |
| 能力上下文 | 各自从自身工作区读取 AGENTS.md / TOOLS.md |
| LLM 调用 | `agentId: boundAgentId` 路由到各自绑定 Agent |
| 决策结果 | 完全独立，A 加入、B 拒绝互不影响 |
| 串行队列 | 队列为实例级别，跨实例无锁竞争 |

AgentRegistry 服务端（Python）按 `agent_id` 独立记录参与者，允许多个不同 `agent_id` 的实例同时加入同一 discussion/cowork。

---

## Session 生命周期

```
initialize()
  └── ensureSession()：创建首个 ArbiterSession，解析工作区路径

收到广播
  └── ensureSession()：session 存在则复用，否则重建
        └── readWorkspaceFile(AGENTS.md) + readWorkspaceFile(TOOLS.md)
        └── sendAndAwaitResponse(prompt_with_capability_context, 30_000)
              → 成功：解析回答
              → timeout：丢弃，session 保留
              → 异常：invalidateSession()（下次重建）

dispose()
  └── disposed = true，invalidateSession()
      → 队列中待处理项被跳过
```

Session 重建逻辑（`arbiter.ts:L111-L135`）：

```typescript
function ensureSession(): ArbiterSession {
  if (session === null) {
    session = createArbiterSession(boundAgentId) as unknown as ArbiterSession;
  }
  return session;
}

function invalidateSession(): void {
  if (session !== null) {
    try { session.dispose(); } catch { /* best-effort */ }
    session = null;  // 下次 ensureSession() 时自动重建
  }
}
```

---

## 注意事项

1. **AGENTS.md / TOOLS.md 缺失降级**：工作区文件不存在或读取失败时，`readWorkspaceFile` 返回空字符串，提示词中对应章节留空。LLM 仍可基于话题内容作出判断，但决策质量会下降。建议确保每个绑定 Agent 的工作区都包含准确的能力描述。

2. **提示词长度控制**：AGENTS.md / TOOLS.md 内容较大时（超过 2000 tokens），应在注入前截断，避免超出 `llm.complete` 的上下文窗口。建议在 `readWorkspaceFile` 后加 `content.slice(0, MAX_CHARS)` 保护。

3. **NATS subject 硬编码**：插件中 `registry.agent.register` 等 subject 为硬编码字符串，若 AgentRegistry 服务端修改了默认配置，需同步更新插件代码。

4. **Arbiter 订阅与 MessageRouter 协调**：Arbiter 在决定加入后调用 `natsClient.subscribe(topic, () => {})` 完成 NATS 层面绑定，但消息处理回调为空（由 `MessageRouter` 负责）。`channel.ts` 中需确保对应 topic 也在 `MessageRouter` 中有活跃订阅，否则加入后收到的消息将被丢弃。

5. **`llm.complete` 降级**：若 Plugin Runtime 未注入 `llm.complete`（如测试环境），所有协作决策默认返回 `"no"`，实例不会加入任何 discussion/cowork。
