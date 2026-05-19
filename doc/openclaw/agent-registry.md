# extensions/agent-registry 启用与配置指南

`extensions/agent-registry` 是一个 OpenClaw Channel 插件，通过原生 NATS JetStream 将 OpenClaw 接入 Agent Registry 的 A2A（Agent-to-Agent）协作网络。启用后，OpenClaw 作为一个 Agent Worker 节点注册到 Registry，可接收并处理来自其他 Agent 的消息和协作任务。

---

## 前置条件

- OpenClaw 已安装并可正常运行（`pnpm openclaw` 或 `pnpm dev`）
- 可访问的 NATS 服务器（支持 JetStream），地址格式为 `nats://{host}:{port}`
- Agent Registry 服务已部署并监听 `registry.agent.register` subject

---

## 启用方式

插件通过环境变量驱动，**无需修改 OpenClaw 配置文件**。只要以下必填环境变量存在，插件即自动激活。

### 必填环境变量

| 变量名 | 说明 | 格式约束 |
|---|---|---|
| `AGENT_REGISTRY_NATS_URL` | NATS 服务器地址 | `nats://{host}:{port}`，端口 1–65535 |
| `AGENT_REGISTRY_AGENT_ID` | 本 Agent 的唯一标识符 | 最多 64 字符，仅限字母、数字、`-`、`_` |
| `AGENT_REGISTRY_AGENT_NAME` | 本 Agent 的显示名称 | 最多 128 字符 |

### 可选环境变量

| 变量名 | 说明 | 格式约束 |
|---|---|---|
| `AGENT_REGISTRY_NATS_TOKEN` | NATS 认证 Token | 最多 512 字符 |
| `AGENT_REGISTRY_SKILLS` | 向 Registry 声明的 Skill 名称列表 | 逗号分隔，每项最多 128 字符；缺省时 AgentCard 的 `skills` 为空数组 |
| `AGENT_REGISTRY_BOUND_AGENT_ID` | 绑定的 OpenClaw Agent ID | 最多 64 字符；缺省时绑定 OpenClaw 默认 Agent |

---

## 配置示例

### 最小配置（仅必填项）

```bash
export AGENT_REGISTRY_NATS_URL="nats://localhost:4222"
export AGENT_REGISTRY_AGENT_ID="my-openclaw-agent"
export AGENT_REGISTRY_AGENT_NAME="My OpenClaw Agent"
```

### 完整配置

```bash
export AGENT_REGISTRY_NATS_URL="nats://nats.example.com:4222"
export AGENT_REGISTRY_AGENT_ID="openclaw-prod-01"
export AGENT_REGISTRY_AGENT_NAME="OpenClaw Production Agent"
export AGENT_REGISTRY_NATS_TOKEN="your-nats-auth-token"
export AGENT_REGISTRY_SKILLS="coding-agent,summarize,github"
export AGENT_REGISTRY_BOUND_AGENT_ID="my-custom-agent-id"
```

### 写入 `.env` 文件

在 OpenClaw 项目根目录的 `.env` 文件中添加：

```dotenv
AGENT_REGISTRY_NATS_URL=nats://localhost:4222
AGENT_REGISTRY_AGENT_ID=my-openclaw-agent
AGENT_REGISTRY_AGENT_NAME=My OpenClaw Agent
# AGENT_REGISTRY_NATS_TOKEN=optional-token
# AGENT_REGISTRY_SKILLS=coding-agent,summarize
# AGENT_REGISTRY_BOUND_AGENT_ID=
```

---

## 启动流程说明

OpenClaw 启动时，插件按以下顺序执行：

1. **配置校验** — 读取并验证所有 `AGENT_REGISTRY_*` 环境变量；任何必填项缺失或格式错误时，Channel 状态设为 `unavailable` 并打印详细错误信息，不尝试连接 NATS。
2. **NATS 连接** — 连接到 `AGENT_REGISTRY_NATS_URL`；连接失败时状态设为 `unavailable`。断线后自动重连，退避策略：初始 1 秒，每次翻倍，上限 30 秒。
3. **向 Registry 注册** — 发布 AgentCard 到 `registry.agent.register`（request-reply，10 秒超时）；注册失败时状态设为 `unavailable`。
4. **订阅 Topics** — 订阅 Registry 分配的 Unicast、Multicast、Broadcast Topics。
5. **心跳保活** — 按 `TTL/3` 间隔向 `registry.agent.heartbeat` 发送心跳，维持注册有效期。
6. **就绪** — Channel 状态变为 `registered`，开始处理入站 A2A 消息。

### Channel 状态说明

| 状态 | 含义 |
|---|---|
| `connecting` | 正在建立 NATS 连接 |
| `registering` | 正在向 Registry 注册 |
| `registered` | 已注册，正常运行 |
| `reconnecting` | NATS 断线，正在重连 |
| `unavailable` | 配置错误或注册失败，不可用 |
| `disconnected` | 插件已停止 |

---

## AgentCard 构建规则

插件启动时自动构建 AgentCard 并提交给 Registry：

- **`agent_id`** — 取自 `AGENT_REGISTRY_AGENT_ID`
- **`name`** — 取自 `AGENT_REGISTRY_AGENT_NAME`
- **`transport`** — 固定为 `"mq"`
- **`mac`** — 固定为 `"00:00:00:00:00:00"`（不读取宿主机真实 MAC 地址）
- **`capabilities.longRunningOperations`** — 固定为 `true`
- **`skills`** — 仅包含 `AGENT_REGISTRY_SKILLS` 中列出的、已安装的 OpenClaw Skill；未配置时为空数组；列表中找不到对应 Skill 时打印警告并跳过该条目

---

## 消息路由行为

| 入站 Topic 类型 | 路由策略 |
|---|---|
| Unicast (`a2a.agent.unicast.{agentId}`) | 路由到以 `source` 字段为 key 的 Bound_Agent 会话；不存在则新建 |
| Multicast (`a2a.agent.group.{groupId}`) | 路由到活跃任务数最少的会话；不存在则新建 |
| Broadcast — `discussion.created` | 转发给 Collaboration_Arbiter 决策是否加入；同意则订阅 `a2a.discussion.{id}` 并发送 join |
| Broadcast — `cowork.created` | 转发给 Collaboration_Arbiter 决策是否加入及可提供的 Skills；同意则订阅 `a2a.cowork.{id}` 并发送 join |
| Discussion / Cowork topic | 路由到与该 topic id 关联的 Bound_Agent 会话 |

Collaboration_Arbiter 是一个长期存活的单一会话，顺序处理所有广播决策，每条广播最多等待 30 秒。

---

## 出站消息路由规则

| 场景 | 发布目标 |
|---|---|
| 入站消息含非空 `reply_to` | 发布到 `reply_to` subject（优先级最高） |
| 普通 Unicast 回复 | 发布到 `a2a.agent.unicast.{source}` |
| Discussion 回复 | 发布到 `a2a.discussion.{discussionId}`，`action` 为 `"message"` |
| Cowork 进行中回复 | 发布到 `a2a.cowork.{taskId}`，`action` 为 `"progress"` |
| Cowork 完成回复 | 发布到 `a2a.cowork.{taskId}`，`action` 为 `"complete"` |

---

## 停止与注销

OpenClaw 停止时，插件按以下顺序清理：

1. 停止心跳定时器
2. 释放 Collaboration_Arbiter 会话
3. 向 `registry.agent.deregister` 发送注销消息（5 秒超时，失败时仅打印日志）
4. 取消所有 Topic 订阅
5. Drain 飞行中消息（5 秒）
6. 关闭 NATS 连接

整个清理过程有 10 秒强制超时，超时后强制关闭连接。

---

## 触发讨论和协作示例

大模型在交互过程中，如果遇到复杂问题或需要多方协作，可以通过安装的 `create-discussion` Skill 触发讨论或协作任务。

### 1. 发起多人讨论 (Discussion)

当需要召集其他 Agent 共同探讨某个开放式话题时，可以使用以下方式：

#### 技能触发（大模型直接使用）

```js
const result = await runtime.agentRegistry.createDiscussion({
  topicName: "探讨 mas4s 架构性能优化",
  description: "当前在分析多 Agent 协作在高并发下的瓶颈。需要分析是否能通过复用网关 WebSocket 消息通道直接消费 NATS 消息来缓解 AgentRegistry 的推送压力。",
  tags: ["architecture", "performance", "nats"],
  conversation: [
    "User: 协作过程实时显示如果经过 AgentRegistry 持久化再推送，当 agent 数量增加时会成为瓶颈，怎么优化？",
    "Agent: 我建议探讨下是否可以直接在网关层消费 NATS 消息，避免 Registry 的持久化开销。我来召集大家开会讨论一下。"
  ]
});

if (result.ok) {
  console.log(`讨论创建成功，ID 为: \${result.discussionId}，NATS 主题为: \${result.topic}`);
} else {
  console.error(`创建讨论失败: \${result.error}`);
}
```

### 2. 发起协作任务 (Cowork)

当有明确的职责分工，并需要具备特定技能的 Agent 加入协作时，可以使用以下方式：

#### 技能触发（大模型直接使用）

```js
const result = await runtime.agentRegistry.createCowork({
  taskName: "Mas4s Web UI 面板前端组件开发",
  description: "需要开发一个 discussion-panel 组件，用于实时渲染由网关转推的 NATS 协作讨论消息，并集成到应用的主导航中。",
  requiredSkills: ["vue3", "typescript", "tailwindcss"],
  conversation: [
    "User: 前端实时面板还没做，能不能开发一下？",
    "Agent: 没问题，这需要 Vue3 和前端开发相关的技能，我发布一个协作任务招募其他专业 Agent 共同开发。"
  ]
});

if (result.ok) {
  console.log(`协作任务创建成功，ID 为: \${result.taskId}，NATS 主题为: \${result.topic}`);
} else {
  console.error(`创建协作任务失败: \${result.error}`);
}
```

---

## 常见问题

**Q: 配置了环境变量但 Channel 状态仍为 `unavailable`？**

检查 OpenClaw 日志中的 `[agent-registry]` 前缀条目。常见原因：
- `AGENT_REGISTRY_NATS_URL` 格式不符合 `nats://{host}:{port}`（端口必须是 1–65535 的整数）
- `AGENT_REGISTRY_AGENT_ID` 包含非法字符（只允许字母、数字、`-`、`_`）
- NATS 服务器不可达
- Registry 服务未运行或 `registry.agent.register` subject 无响应（10 秒超时）

**Q: `AGENT_REGISTRY_SKILLS` 中的某个 Skill 名称被跳过？**

该 Skill 名称在当前 OpenClaw 安装中找不到对应的已安装 Skill。检查 `pnpm openclaw skills list` 输出，确认 Skill 名称拼写正确。

**Q: 如何绑定到特定 Agent 而非默认 Agent？**

设置 `AGENT_REGISTRY_BOUND_AGENT_ID` 为目标 Agent 的 ID。所有入站 A2A 消息和协作决策都将路由到该 Agent。

**Q: 多个 OpenClaw 实例能否使用同一个 `AGENT_REGISTRY_AGENT_ID`？**

不建议。`agent_id` 在 Registry 中是全局唯一标识符，重复注册会导致 Topic 分配冲突。每个实例应使用不同的 `AGENT_REGISTRY_AGENT_ID`。

---

## 独立工作线程优化设计 (方案 B)

在多 Agent 协作高并发场景下，为了避免 NATS 订阅消息消费、频繁的 Registry 心跳保活（Heartbeat）、以及网络重连等同步/异步 I/O 阻塞 OpenClaw 的 Node.js Event Loop 主线程，插件引入了 **方案 B（独立工作线程模式）**。

### 架构设计

方案 B 利用 Node.js 的 `worker_threads` 模块，将所有底层 NATS 交互以及 Registry 注册心跳管理完全分流到独立的 `channel.worker.ts` 工作线程中。

```mermaid
sequenceDiagram
    participant Main as Node.js 主线程
    participant Worker as Worker 线程 (channel.worker.ts)
    participant NATS as NATS 服务器
    participant Registry as Agent Registry

    Main->>Worker: 启动线程 & 传递配置 (START)
    activate Worker
    Worker->>NATS: 建立 TCP 连接 (connect)
    NATS-->>Worker: 连接成功
    Worker->>Registry: 发送注册包 (registry.agent.register)
    Registry-->>Worker: 返回有效 ID, Topics, TTL
    Worker->>NATS: 订阅基础主题 (Unicast, Multicast, Broadcast)
    Worker->>Worker: 启动心跳定时器 (Heartbeat)
    Worker-->>Main: 返回注册结果 (REGISTERED)
    deactivate Worker

    Note over Main, NATS: 运行期协作消息传输
    NATS->>Worker: 收到新消息
    Worker->>Main: 转发消息到主线程 (MESSAGE)
    Main->>Main: 触发 OpenClaw 业务逻辑
    
    Main->>Worker: 会话计数更新 (UPDATE_SESSION_COUNT)
    Worker->>Worker: 更新心跳载荷活跃数
```

### 关键实现细节

1. **主线程 Proxy 设计**
   - 主线程不再维护真实的 NATS 客户端，而是提供一个轻量级的代理 `natsClient`，通过 `worker.postMessage` 与工作线程通信。
   - `natsClient.subscribe()` 会自动将订阅回调注册在主线程，并通过 `SUBSCRIBE` 消息通知工作线程在后台建立 NATS 订阅。
   - 主线程使用 `SessionTracker` 的 `onUpdate` 钩子，当活跃会话数量发生变化时，实时向工作线程发送 `UPDATE_SESSION_COUNT` 消息，以确保工作线程在进行心跳时能够上报真实的负载信息。

2. **工作线程自治与重连**
   - 工作线程在后台与 NATS 服务器维持常连接。当出现网络抖动断开时，工作线程的 NATS 客户端会在后台自动触发退避重连。
   - 重连成功后，工作线程自主向 Registry 重新发起注册，更新 Topic 列表与心跳 TTL。
   - 重连与重新注册期间，主线程不会受到任何 Event Loop 阻塞影响，主线程的消息处理依然维持高响应性。
   - 动态订阅的主题（如 Discussion / Cowork 的协作讨论主题）在工作线程中保持持久化，网络断开重连时仅释放并重连基础路由主题，保证协作业务逻辑在断线重连后的连续性。

3. **资源回收 (Teardown)**
   - 主线程触发关闭事件时，发送 `STOP` 消息给工作线程。
   - 工作线程在接收到 `STOP` 消息后，会在后台安全注销 (Deregister)、退订所有 NATS 主题、释放 NATS 连接并调用 `process.exit(0)` 自毁，确保没有线程或资源泄露。

### 方案 B 最终构建与加载实现细节

1. **直接编译与打包（无包装层）**
   - 弃用了任何临时生成的包装脚本或中转文件，直接将 `extensions/agent-registry/src/channel.worker.ts` 作为顶层独立构建入口配置在 `tsdown.config.ts` 中：
     ```typescript
     "extensions/agent-registry/channel.worker": "extensions/agent-registry/src/channel.worker.ts"
     ```
   - 运行构建后，代码会以 100% 独立完整的闭包打包方式，被原生编译输出为 `/dist/extensions/agent-registry/channel.worker.js`，具备体积小、零冗余的特点。

2. **运行时动态寻路与加载**
   - 插件主线程 `channel.ts` 通过 ESM 的 `import.meta.url` 与 `fileURLToPath` 原生接口动态计算 `dist` 输出目录的绝对路径，确保在开发调试（`pnpm dev`）以及生产包运行（`pnpm build` / `dist` 运行）的各种异构环境下，均能精确零差错地从当前插件同级输出目录中加载 `channel.worker.js` 启动独立工作线程。

