# Agent Registry

Agent Registry is the core registration and discovery component in a Multi-Agent collaboration system. It manages the lifecycle of agents, capability registration, topic allocation, and the establishment of communication topologies between agents.

## 🚀 Overview

The system follows a hybrid architecture: **MQ Core + REST Bridge**. While Message Queues (MQ) are treated as first-class citizens for high-performance agent communication, a RESTful API gateway is provided to support heterogeneous access (e.g., MCP servers, legacy HTTP-based agents).

### Key Features

- **Agent Lifecycle Management**: Handles registration, heartbeats, and de-registration.
- **Dynamic Topic Allocation**:
  - **Unicast**: Unique topic for point-to-point private communication.
  - **Multicast**: Group-based topics for load balancing and task distribution among agents with similar capabilities.
  - **Broadcast**: Global topics for system notifications and events.
- **Capability-Based Grouping**: Automatically groups agents based on their skills and machine identity (MAC address).
- **Hybrid Architecture**: Native support for NATS JetStream with a FastAPI bridge for RESTful access.
- **Future Ready**: Designed to extend support for MCP Servers and individual Skill registration.

## 🏗 Architecture

```mermaid
graph TD
    subgraph "Agent Registry"
        Bridge[REST API Gateway / FastAPI]
        Core[MQ Core Engine / NATS]
        Storage[(Registry Store)]
    end

    AgentMQ[MQ-Native Agent] <--> Core
    AgentHTTP[HTTP Agent / MCP] <--> Bridge
    Bridge -- Translation --> Core
    Core <--> Storage
```

### Tech Stack

| Component | Technology | Rationale |
|-----------|------------|-----------|
| **Language** | Python 3.11+ | AI ecosystem alignment, high development efficiency. |
| **Framework** | asyncio | High concurrency for thousands of connected agents. |
| **Validation** | Pydantic v2 | Robust metadata validation for Agent Cards. |
| **Primary MQ** | NATS JetStream | Native asyncio support, built-in KV store and persistence. |
| **HTTP Bridge**| FastAPI | Modern, fast, and easy to use for RESTful translation. |

## 📡 Message Protocol

All registry-related messages use the `registry.` prefix:

- `registry.agent.register`: Agent registration and updates.
- `registry.agent.heartbeat`: Lifecycle heartbeats.
- `registry.agent.discover`: Query for available agents/capabilities.
- `registry.agent.event.*`: Broadcast events for online/offline status.

## 🛠 Getting Started

### Prerequisites

- Python 3.11 or higher
- Node.js 18 or higher (pnpm recommended)
- NATS Server (with JetStream enabled)

### Installation

```bash
# Install backend dependencies
pip install -e .
```

### Configuration

Create a `config/registry.yaml` based on the provided schema:

```yaml
mq:
  type: nats
  url: nats://localhost:4222
  credentials:
    token: ${NATS_TOKEN}          # NATS token auth (injected via env var)
  stream:
    name: AGENT_REGISTRY
    subjects:
      - "registry.>"
      - "a2a.>"
    retention: limits
    max_age: 86400                 # 24h (seconds)
    durable_name: registry-consumer  # Durable consumer name for incremental consumption
```

#### NATS Token Authentication

Configure token-based authentication via `mq.credentials.token`. The `${VAR_NAME}` syntax is supported for environment variable substitution — recommended for injecting secrets:

```bash
export NATS_TOKEN=your-secret-token
```

User/password authentication is also supported:

```yaml
mq:
  credentials:
    user: admin
    password: ${NATS_PASSWORD}
```

#### Durable Name (Incremental Consumption)

The `durable_name` field configures a NATS JetStream Durable Consumer. When set, all Registry subscriptions use a persistent consumer that tracks the last acknowledged message:

- **Configured**: After a restart, consumption resumes from the last ack'd position — no messages are lost or reprocessed.
- **Not configured (null)**: Uses lightweight Core NATS subscriptions that only receive messages published after the subscription is established (no persistence).

```yaml
# Enable incremental consumption
mq:
  stream:
    durable_name: registry-consumer

# Disable incremental consumption (default)
mq:
  stream:
    durable_name: null
```

#### Topics (MQ Subject Configuration)

All MQ subject names are configurable via `registry.topics`. This is useful for multi-environment deployments or when sharing a NATS cluster with other services to avoid naming conflicts:

```yaml
registry:
  topics:
    agent_register: registry.agent.register       # Agent registration requests
    agent_heartbeat: registry.agent.heartbeat     # Agent heartbeat messages
    agent_deregister: registry.agent.deregister   # Agent deregistration requests
    agent_discover: registry.agent.discover       # Agent discovery queries
    agent_event_online: registry.agent.event.online   # Agent online event broadcast
    agent_event_offline: registry.agent.event.offline # Agent offline event broadcast
    discussion_create: registry.discussion.create     # Create discussion group
    discussion_close: registry.discussion.close       # Close discussion group
    discussion_list: registry.discussion.list         # List active discussions
    cotask_create: registry.cotask.create             # Create collaborative task
    cotask_close: registry.cotask.close               # Close collaborative task
    cotask_list: registry.cotask.list                 # List active cotasks
```

If the `topics` section is omitted, all subjects use the defaults shown above. You can override individual fields as needed, for example to add an environment prefix:

```yaml
registry:
  topics:
    agent_register: prod.registry.agent.register
    agent_heartbeat: prod.registry.agent.heartbeat
```

### Running the Backend Service

Ensure NATS server is running, then start the registry service:

```bash
export PYTHONPATH=src
python -m agent_registry.main
```

### Running the Frontend UI

The UI provides a dashboard for monitoring registered agents and capabilities.

```bash
cd ui
pnpm install
pnpm dev
```

### Integration Testing

You can use the integration test script to verify all NATS topics. The script connects to the NATS server using the same configuration as the Registry service and performs a full lifecycle test (register -> heartbeat -> discover -> collaboration -> deregister).

```bash
# Ensure Registry backend is running in another terminal
export PYTHONPATH=src
python tests/test_nats_topics.py
```

To test a specific topic only:
```bash
python tests/test_nats_topics.py register
```

Available parameters for testing specific topics:
- `register`: Agent registration
- `heartbeat`: Heartbeat reporting
- `discover`: Agent discovery
- `deregister`: Agent de-registration
- `discussion_create`: Create discussion group
- `discussion_list`: List active discussions
- `discussion_close`: Close discussion group
- `cotask_create`: Create collaborative task
- `cotask_list`: List active tasks
- `cotask_close`: Close collaborative task


### Mock Agent Simulation

A mock agent script is provided to simulate the full lifecycle and A2A (Agent-to-Agent) communication. It registers with the registry, retrieves assigned topics, listens for messages, and reports heartbeats.

1. **Start the Mock Agent**:
   ```bash
   export PYTHONPATH=src
   python tests/mock_agent.py
   ```
   *The agent will print its assigned Unicast, Multicast, and Broadcast topics and start listening.*

2. **Send Test Messages**:
   Use the helper script to send messages to the topics the agent is listening on:
   ```bash
   # Send a message to the global broadcast topic
   python tests/send_test_msg.py a2a.agent.broadcast.all "Hello All Agents"

   # Send a private message to the unicast topic (replace xxxxx with the ID printed by mock_agent.py)
   python tests/send_test_msg.py a2a.agent.unicast.mock-agent-xxxxx "Private message for you"
   ```


## 📄 Documentation

For detailed design specifications, please refer to:
- [Architecture Design](doc/architecture.md) — System architecture overview
- [Document Index](doc/registry.md) — Full documentation navigation
- **Protocol**: [Subjects & Topics](doc/protocol/subjects.md) · [MQ Messages](doc/protocol/messages.md)
- **Agent**: [Registration & Heartbeat](doc/agent/registration.md) · [Collaboration](doc/agent/collaboration.md)
- **Registry**: [REST API & Webhook](doc/registry/api.md) · [Internals](doc/registry/internal.md)
- **Guide**: [Examples](doc/guide/examples.md) · [Configuration](doc/guide/config.md)
- [Roadmap](doc/roadmap.md)

## 🤝 Contributing

Please read our contribution guidelines before submitting pull requests.

## 📜 License

This project is licensed under the MIT License.
