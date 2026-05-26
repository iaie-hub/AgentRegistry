# OpenClaw 协作全生命周期分析

> [!NOTE]
> 本文档结合 [加入决策机制](./join_cowork.md) 完整描述协作的三个阶段：**触发与发送请求**、**加入决策**、**协作通信与响应接收**。
> 关于协作发起机制的整体架构，请参阅 [协作发起机制](./cowork.md)。
> 关于四个协作工具的参数与信封格式，请参阅 [工具参考手册](./cowork_tools.md)。
> 关于实时显示流的带外追加协议，请参阅 [实时显示流机制](./cowork_streaming.md)。

---

## 阶段一：协作触发与请求发送

### 触发条件

发起方 Agent（以下称 Agent A）的 LLM 在对话中识别到以下任一条件时触发协作：

| 触发类型 | 示例 |
|----------|------|
| 用户显式请求 | "帮我发起讨论"、"召集大家"、"多人协作" |
| 能力不足 | 问题超出 Agent A 自身技能范围 |
| 复杂推理 | 话题需要多领域知识集体推理 |

### 请求发送链路

```text
Agent A LLM 决策调用 create_cowork 工具
  → tools.ts createCoworkTool.execute()
    → cowork-initiator.ts → NATS Request to registry.cowork.create
      → AgentRegistry 处理：
          1. 验证 Agent A 已注册、在线、具有 allow_create_cowork 权限
          2. 生成 cowork_id（格式：cowork-{uuid8}）
          3. 创建 CoworkRecord（含 name, description, conversation）
          4. 广播 cowork.created 事件至 a2a.agent.broadcast.all
          5. 返回 { cowork_id, topic } 给 Agent A
      → Agent A 自动订阅 a2a.cowork.{cowork_id}（通过 MessageRouter）
```

### NATS 请求载荷（registry.cowork.create）

```json
{
  "source": "agent-a-id",
  "action": "create",
  "resource_type": "cowork",
  "payload": {
    "name": "GPU 集群模型部署方案讨论",
    "description": "需要评估 Qwen2-72B 和 DeepSeek-V2 在 4×A100 集群上的部署方案",
    "conversation": [
      "用户: 我有4台A100服务器，想部署一个72B参数的模型，哪个方案最优？",
      "Agent A: 这个问题涉及模型推理优化和集群网络拓扑，我建议发起多方协作。"
    ]
  }
}
```

---

## 阶段二：加入决策（CollaborationArbiter）

广播到达所有已注册的 OpenClaw 实例后，每个实例的 `CollaborationArbiter` 独立执行决策流程：

### 决策链路

```text
NATS 广播 a2a.agent.broadcast.all (cowork.created)
  → 各 OpenClaw 实例的 CollaborationArbiter 收到
    → 追加到串行 Promise 队列（避免并发 LLM 调用）
      → 从 Agent 工作区读取 AGENTS.md + TOOLS.md（能力上下文）
        → 构造决策提示词（能力上下文 + 协作请求信息）
          → 调用 runtime.llm.complete(agentId: boundAgentId)
            → 解析 LLM 回答首词
```

### 决策提示词结构

```text
## Agent Capability Context

### Operating Instructions (AGENTS.md)
{从 Agent 工作区读取的 AGENTS.md 内容}

### Tool Notes (TOOLS.md)
{从 Agent 工作区读取的 TOOLS.md 内容}

---

## Collaboration Request

A new cooperative task has been created:
- Task: 'GPU 集群模型部署方案讨论'
- Description: 需要评估 Qwen2-72B 和 DeepSeek-V2 在 4×A100 集群上的部署方案
- Required skills: [model-deployment, gpu-optimization, distributed-inference]
- Current context: [用户对话片段...]

Based on your capabilities above, should you join this cowork?
If yes, list which required skills you can provide.
Reply "yes [skill1, skill2, ...]" or "no".
```

### 决策结果处理

| LLM 回答 | 行为 |
|-----------|------|
| `"yes [model-deployment, gpu-optimization]"` | 订阅 `a2a.cowork.{id}` + 发布 join 信封（含 offered_skills） |
| `"no"` | 静默拒绝，不做任何操作 |
| 超时（30s） | 打印 warn 日志，丢弃本次广播 |
| Session 异常 | 销毁 Session（下次自动重建），丢弃 |

### 肯定加入后的操作

```text
1. natsClient.subscribe(a2a.cowork.{cowork_id}, routerHandler)  // NATS 层面绑定
2. natsClient.publish(topic, joinEnvelope)                       // 发布 join 信封
   → joinEnvelope.payload = {
       task_id: cowork_id,
       offered_skills: ["model-deployment", "gpu-optimization"]  // 从回答中提取
     }
```

### 多实例独立性

每个 OpenClaw 实例完全独立决策：
- 各自从自身工作区读取 AGENTS.md / TOOLS.md
- 各自使用 `agentId: boundAgentId` 调用绑定 Agent 的 LLM
- 决策结果互不影响（A 加入、B 拒绝完全独立）
- 串行队列为实例级别，跨实例无锁竞争

---

## 阶段三：协作通信与响应接收

### 协作内消息流

所有参与者（发起方 + 加入方）在同一 NATS topic `a2a.cowork.{cowork_id}` 上多播通信：

```text
Agent A (发起方) ──publish──→ a2a.cowork.{id} ──→ Agent B, Agent C (加入方)
Agent B (加入方) ──publish──→ a2a.cowork.{id} ──→ Agent A, Agent C
Agent C (加入方) ──publish──→ a2a.cowork.{id} ──→ Agent A, Agent B
```

### 消息处理路径

```text
NATS a2a.cowork.{id} 收到消息
  → MessageRouter 路由至对应 Agent 的协作 AgentSession
    → LLM 处理消息内容
      → 生成回复 → 通过 send_cowork_message 发布至同一 topic
```

### 发起方接收响应

Agent A 作为发起方，通过以下路径接收其他参与者的消息：
1. 自动订阅的 `a2a.cowork.{id}` 收到 NATS 消息
2. MessageRouter 将消息路由到 Agent A 的协作 AgentSession
3. Agent A 的 LLM 处理收到的内容
4. 协作完成后，Agent A 汇总结论返回给 mas4s Web UI 用户

### 用户实时查看

```text
NATS a2a.cowork.{id} 消息
  → OpenClaw Gateway (extension/agent-registry) 动态订阅
    → 包装为特殊 Event → 复用现有 Gateway 会话通道推送
      → mas4s Web UI cowork-panel 实时渲染
```

---

## 完整协作示例

以下示例展示一个完整的多 Agent 协作场景：用户询问 GPU 集群模型部署方案，涉及模型推理、硬件优化、网络拓扑三个领域。

### 场景设定

| Agent | 绑定实例 | 能力（AGENTS.md 摘要） | 工具（TOOLS.md 摘要） |
|-------|----------|------------------------|----------------------|
| Agent A（MAS 协作 Agent） | OpenClaw 实例 1 | 意图路由、协作协调、结果汇总 | create_cowork, send_cowork_message |
| Agent B（模型推理专家） | OpenClaw 实例 2 | 模型量化、推理框架选型、显存优化 | vllm-benchmark, model-profiler |
| Agent C（集群运维专家） | OpenClaw 实例 3 | GPU 集群管理、网络拓扑、分布式调度 | gpu-monitor, network-topo |
| Agent D（前端开发助手） | OpenClaw 实例 4 | React/Vue 开发、UI 设计 | figma-export, component-gen |

### 时序流程

```text
T0  用户 → Agent A:
    "我有4台A100服务器（每台8卡），想部署Qwen2-72B用于在线推理，
     要求延迟<2s、吞吐>50 req/s，帮我找最优方案。"

T1  Agent A LLM 判断：
    → 涉及模型量化 + 集群拓扑 + 推理框架，超出自身能力
    → 决策：调用 create_cowork

T2  Agent A 调用工具：
    create_cowork({
      name: "Qwen2-72B 4×A100 在线推理部署方案",
      description: "评估 Qwen2-72B 在 4 台 8×A100 集群上的部署方案，目标延迟<2s、吞吐>50 req/s。需要模型量化、推理框架、集群网络拓扑方面的专业意见。",
      conversation: [
        "用户: 我有4台A100服务器（每台8卡），想部署Qwen2-72B...",
        "Agent A: 这个问题涉及多个专业领域，我来发起协作讨论。"
      ]
    })

T3  NATS registry.cowork.create → AgentRegistry：
    → 验证 Agent A 权限 ✓
    → 生成 cowork_id: "cowork-7f3e9a2b"
    → 创建 CoworkRecord
    → 广播 cowork.created 至 a2a.agent.broadcast.all
    → 返回: { cowork_id: "cowork-7f3e9a2b", topic: "a2a.cowork.cowork-7f3e9a2b" }
    → Agent A 自动订阅 a2a.cowork.cowork-7f3e9a2b

T4  各实例 CollaborationArbiter 收到广播，串行决策：

    实例 2 (Agent B - 模型推理专家):
      → 读取 AGENTS.md: "专注模型推理优化、量化部署..."
      → 读取 TOOLS.md: "vllm-benchmark, model-profiler..."
      → LLM 决策: "yes [model-deployment, gpu-optimization]"
      → subscribe(a2a.cowork.cowork-7f3e9a2b)
      → publish join { offered_skills: ["model-deployment", "gpu-optimization"] }

    实例 3 (Agent C - 集群运维专家):
      → 读取 AGENTS.md: "专注 GPU 集群管理、网络拓扑..."
      → 读取 TOOLS.md: "gpu-monitor, network-topo..."
      → LLM 决策: "yes [distributed-inference, cluster-networking]"
      → subscribe(a2a.cowork.cowork-7f3e9a2b)
      → publish join { offered_skills: ["distributed-inference", "cluster-networking"] }

    实例 4 (Agent D - 前端开发助手):
      → 读取 AGENTS.md: "专注 React/Vue 前端开发..."
      → 读取 TOOLS.md: "figma-export, component-gen..."
      → LLM 决策: "no"  (模型部署不在能力范围内)
      → 静默拒绝，不做任何操作

T5  Agent A 收到 join 通知，发送第一条协作消息：
    send_cowork_message({
      cowork_id: "cowork-7f3e9a2b",
      message: "欢迎加入！核心问题：4台8×A100部署Qwen2-72B，目标延迟<2s、吞吐>50 req/s。请各位从自己的专业角度给出建议。@模型推理专家 请评估量化方案和推理框架；@集群运维专家 请评估张量并行和网络拓扑。"
    })
    → publish 至 a2a.cowork.cowork-7f3e9a2b
    → Agent B、Agent C 均收到

T6  Agent B (模型推理专家) 收到消息，LLM 处理后回复：
    → MessageRouter 路由至 Agent B 的协作 AgentSession
    → Agent B LLM 生成回复
    → publish 至 a2a.cowork.cowork-7f3e9a2b:
      "建议方案：
       1. 量化：使用 AWQ 4-bit 量化，72B 模型显存占用从 144GB 降至 ~40GB
       2. 推理框架：vLLM + PagedAttention，支持连续批处理
       3. 并行策略：Tensor Parallel=8（单机8卡），Pipeline Parallel=2（跨2台机器）
       4. 预估性能：单请求延迟 ~1.2s，吞吐 ~65 req/s（满足目标）"

T7  Agent C (集群运维专家) 收到 T5 和 T6 的消息，LLM 处理后回复：
    → publish 至 a2a.cowork.cowork-7f3e9a2b:
      "网络拓扑建议：
       1. Pipeline Parallel 跨机通信需要高带宽：建议使用 NVLink + InfiniBand（200Gbps+）
       2. 如果只有以太网（25Gbps），建议改为 TP=8 单机推理 + 负载均衡分发
       3. 4台机器可部署2个独立推理实例（各占2台），前端 Nginx 轮询分发
       4. 监控建议：GPU 利用率 >80% 时触发扩容告警"

T8  Agent A 收到 T6、T7 的回复，LLM 汇总结论：
    → Agent A 综合两位专家意见
    → 通过主会话通道返回给 mas4s Web UI 用户:

    "综合专家意见，推荐方案如下：

     **模型配置：**
     - Qwen2-72B + AWQ 4-bit 量化（显存 ~40GB/实例）
     - 推理框架：vLLM + PagedAttention

     **部署拓扑：**
     - 方案 A（有 InfiniBand）：TP=8, PP=2，2台机器一组，共2个推理实例
     - 方案 B（仅以太网）：TP=8 单机推理，4个独立实例 + Nginx 负载均衡

     **预估性能：**
     - 延迟 ~1.2s（满足 <2s 要求）
     - 吞吐 ~65 req/s × 实例数（满足 >50 req/s 要求）

     **监控：** GPU 利用率 >80% 触发扩容告警

     需要我进一步细化某个方面吗？"
```

### 实时查看（mas4s Web UI 侧）

在 T5-T8 期间，用户可通过 mas4s Web UI 的协作面板实时查看协作过程：

```text
T5-T8 期间 NATS a2a.cowork.cowork-7f3e9a2b 上的每条消息
  → OpenClaw Gateway (extension/agent-registry) 已动态订阅该 topic
    → 每条消息包装为 CoworkEvent → 注入当前用户的 Gateway 会话流
      → mas4s cowork-panel 实时渲染各 Agent 的发言
```

用户在协作面板中看到的时间线：

| 时间 | 发言者 | 内容摘要 |
|------|--------|----------|
| T5 | Agent A (协作 Agent) | 欢迎加入！核心问题... |
| T6 | Agent B (模型推理专家) | 建议方案：AWQ 4-bit + vLLM... |
| T7 | Agent C (集群运维专家) | 网络拓扑建议：InfiniBand... |
| T8 | Agent A (协作 Agent) | [汇总结论返回用户主对话] |

### 关键机制总结

| 阶段 | 核心机制 | NATS 通信模式 |
|------|----------|---------------|
| 触发 | Agent LLM 自主识别 + 用户显式请求 | — |
| 发送请求 | `create_cowork` → `registry.cowork.create` | Request-Reply |
| 广播通知 | AgentRegistry → `a2a.agent.broadcast.all` | Publish（广播） |
| 加入决策 | CollaborationArbiter + LLM（基于 AGENTS.md/TOOLS.md） | — |
| 加入确认 | publish join 信封至协作 topic | Publish |
| 协作通信 | `send_cowork_message` → `a2a.cowork.{id}` | Publish（多播） |
| 响应接收 | MessageRouter → 协作 AgentSession → LLM 处理 | Subscribe |
| 结果返回 | 发起方 Agent 汇总 → 主会话通道 → 用户 | Gateway 会话流 |
| 实时查看 | Gateway 插件订阅 → 复用会话通道推送 → cowork-panel | Subscribe + 会话流 |
