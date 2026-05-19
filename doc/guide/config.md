# 配置参考

## 1. Registry 配置

```yaml
# config/registry.yaml
registry:
  id: registry-01
  heartbeat:
    ttl: 30000          # Agent心跳TTL (ms)
    check_interval: 10000 # 健康检查间隔 (ms)
    cleanup_delay: 1800000 # 离线Agent清理延迟 (ms)

  topics:
    agent_register: registry.agent.register
    agent_heartbeat: registry.agent.heartbeat
    agent_deregister: registry.agent.deregister
    agent_discover: registry.agent.discover
    mcp_register: registry.mcp.register
    mcp_discover: registry.mcp.discover
    mcp_invoke: registry.mcp.invoke
    skill_register: registry.skill.register
    skill_discover: registry.skill.discover
    skill_invoke: registry.skill.invoke
    broadcast: a2a.agent.broadcast.all

  # REST API Gateway Bridge 配置
  api:
    enabled: true
    host: 0.0.0.0
    port: 8000
    prefix: /api/v1
    cors_origins: ["*"]

  # Webhook Egress 配置
  egress:
    enabled: true
    max_retries: 3
    retry_backoff: [1, 2, 4]    # 重试间隔(s)
    request_timeout: 10          # HTTP 请求超时(s)

mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: ${NATS_TOKEN}
  stream:
    name: AGENT_REGISTRY
    subjects:
      - "registry.>"
      - "a2a.>"
    retention: limits
    max_age: 86400
```

## 2. Agent 配置

**MQ-Native Agent (原生接入):**

```yaml
# Agent侧配置 - MQ 原生接入
agent:
  id: aieiaas-resource
  name: "IaaS Resource Agent"
  version: "1.0.0"
  skills:
    - vm
    - network
    - storage
  transport: mq
  registry:
    url: nats://localhost:4222
    register_topic: registry.agent.register
    heartbeat_interval: 10000  # TTL/3
```

**HTTP Agent (桥接接入):**

```yaml
# Agent侧配置 - HTTP 接入
agent:
  id: legacy-monitor-agent
  name: "Legacy Monitor Agent"
  version: "2.1.0"
  skills:
    - monitoring
    - alerting
  transport: http
  endpoint: http://192.168.1.200:9090/task
  registry:
    url: http://registry-host:8000   # REST API 地址
    heartbeat_interval: 10000
```
