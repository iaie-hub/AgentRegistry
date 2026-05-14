# 完整交互流程示例

以下展示一个完整的 Agent 注册到任务执行的端到端流程：

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ 阶段一：注册                                                                 │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Agent-A (aieiaas-resource)                                                 │
│    │                                                                        │
│    ├─ 1. 构建 AgentCard { agent_id: "aieiaas-resource",                    │
│    │                       skills: ["vm", "network"],                        │
│    │                       mac: "AA:BB:CC:01" }                             │
│    │                                                                        │
│    ├─ 2. Publish → registry.agent.register                                  │
│    │                                                                        │
│    │         Registry 处理:                                                  │
│    │           - 新Agent → 创建记录                                          │
│    │           - 计算分组 → grp-a1b2c3d4e5f6                                │
│    │           - 分配Topic:                                                  │
│    │               unicast:   a2a.agent.unicast.aieiaas-resource                │
│    │               multicast: [a2a.agent.group.grp-a1b2c3d4e5f6]               │
│    │               broadcast: a2a.agent.broadcast.all                           │
│    │                                                                        │
│    ├─ 3. 收到响应 → 订阅所有分配的Topic                                      │
│    │                                                                        │
│    └─ 4. 启动心跳 → 定期发送到 registry.agent.heartbeat                      │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│ 阶段二：任务通信                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Agent-B (aieiaas 编排Agent)                                                │
│    │                                                                        │
│    ├─ 需要查询虚拟机列表                                                     │
│    │                                                                        │
│    ├─ 通过单播Topic发送任务:                                                  │
│    │   Publish → a2a.agent.unicast.aieiaas-resource                             │
│    │   Payload: { task: "list_vms", params: { status: "running" } }         │
│    │                                                                        │
│    │         Agent-A 收到任务:                                               │
│    │           - 从 a2a.agent.unicast.aieiaas-resource 接收                      │
│    │           - 执行 list_vms                                               │
│    │           - 返回结果到 Agent-B 的单播Topic                               │
│    │                                                                        │
│    └─ 收到结果 ← a2a.agent.unicast.aieiaas                                      │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```
