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
    cowork_create: registry.cowork.create             # Create collaborative task
    cowork_close: registry.cowork.close               # Close collaborative task
    cowork_list: registry.cowork.list                 # List active coworks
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
PYTHONPATH=src python -m agent_registry.main
```

You can specify the config file path and port using command-line arguments:
- `--config` / `-c`: Path to the YAML configuration file (default: `config/registry.yaml`)
- `--port` / `-p`: Override the API server port

For example, start the backend on port `8080`:
```bash
PYTHONPATH=src python -m agent_registry.main -p 8080
```

### Running the Frontend UI

#### 1. Development Mode (Separated Process)

The UI is built with Vue 3 + Vite. In development mode, Vite will automatically proxy API requests to the backend server.

```bash
cd ui
pnpm install
pnpm dev
```

#### 2. Single-process Deployment (Recommended - Hosted by Backend)

If you prefer a single-process deployment where the FastAPI backend hosts the frontend static files (no Nginx reverse proxy required):

1. **Build the frontend static assets**:
   ```bash
   cd ui
   pnpm install
   pnpm build
   ```
2. **Start the backend service**:
   ```bash
   PYTHONPATH=src python -m agent_registry.main -p 8000
   ```
   Now you can directly access the full Web Dashboard at `http://localhost:8000`.

### Integration Testing

You can use the integration test script to verify all NATS topics. The script connects to the NATS server using the same configuration as the Registry service and performs a full lifecycle test (register -> heartbeat -> discover -> collaboration -> deregister).

```bash
# Ensure Registry backend is running in another terminal
PYTHONPATH=src python tests/test_nats_topics.py
```

To test a specific topic only (uses a dynamic agent ID by default):
```bash
python tests/test_nats_topics.py register
```

To use a specific agent ID or specify custom content (for discussion/cowork creation):
```bash
# Use custom agent ID
python tests/test_nats_topics.py --id my-agent-001

# Create a custom discussion
PYTHONPATH=src python tests/test_nats_topics.py discussion_create --topic-name "AI Design" --description "Discuss agent protocols" --tags "design,agent"

# Create a custom cowork task
PYTHONPATH=src python tests/test_nats_topics.py cowork_create --task-name "VM Setup" --description "Provision resources" --skills "vm,network" --priority "high"
```

Available parameters for testing specific topics:
- `register`: Agent registration
- `heartbeat`: Heartbeat reporting
- `discover`: Agent discovery
- `deregister`: Agent de-registration
- `discussion_create`: Create discussion group
- `discussion_list`: List active discussions
- `discussion_close`: Close discussion group
- `cowork_create`: Create collaborative task
- `cowork_list`: List active tasks
- `cowork_close`: Close collaborative task

#### Broadcast Message Listening & Sending Test

The project provides dedicated scripts to listen to broadcast messages on NATS and simulate sending broadcast messages, facilitating development, debugging, and real-time observation of the message topology.

##### 1. Broadcast Message Listener (`tests/test_listen_broadcast.py`)

The listener reads NATS connection parameters and default broadcast topics from `config/registry.yaml`. It prints incoming messages in a beautifully styled, high-impact ANSI-colored terminal card.

* **Key Features**:
  * Customizable subscription topics with support for NATS wildcards (`*` for single level, `>` for multiple levels).
  * Automatically pretty-prints JSON payloads.
  * Dynamically parses and highlights message envelope fields like `Source`, `Action`, and `Msg ID`.

* **Usage Examples**:
  ```bash
  # Listen to default broadcast topics (a2a.agent.broadcast.all and online/offline event streams)
  PYTHONPATH=src python tests/test_listen_broadcast.py

  # Listen to custom subjects (e.g., all registry subtopics and the a2a broadcast topic)
  PYTHONPATH=src python tests/test_listen_broadcast.py --subjects "registry.>,a2a.agent.broadcast.all"

  # Explicitly specify NATS URL and token credential
  PYTHONPATH=src python tests/test_listen_broadcast.py --url nats://127.0.0.1:4222 --token "your-secret-token"
  ```

##### 2. Test Message Sender (`tests/send_test_msg.py`)

A lightweight publisher utility to publish a message on a given NATS subject. It works perfectly in tandem with the listener to simulate broadcasts from other agents or the system registry.

* **Usage Examples**:
  ```bash
  # Publish a default message "Hello from the outside!" to "a2a.agent.broadcast.all"
  python tests/send_test_msg.py

  # Custom subject and custom message content
  python tests/send_test_msg.py a2a.agent.broadcast.all "Hello, this is a custom broadcast message!"

  # Simulate sending a JSON-encoded agent online event
  python tests/send_test_msg.py registry.agent.event.online '{"source": "test-agent-001", "action": "online", "message_id": "msg_998877"}'
  ```

* **Co-debugging Example**:
  1. In **Terminal 1**, start the broadcast listener:
     ```bash
     PYTHONPATH=src python tests/test_listen_broadcast.py --subjects "a2a.agent.broadcast.all,registry.agent.event.online"
     ```
  2. In **Terminal 2**, publish a test message:
     ```bash
     python tests/send_test_msg.py a2a.agent.broadcast.all "Hello Agent Registry!"
     ```
  3. In **Terminal 1**, you will see the beautifully formatted output:
     ```text
     ╔══════════════════════════════════════════════════════════════════════════════╗
     ║  📢  BROADCAST MESSAGE RECEIVED
     ╚══════════════════════════════════════════════════════════════════════════════╝
     Subject:   a2a.agent.broadcast.all
     Time:      2026-05-18 15:35:10
     Source:    test-sender
     Action:    Unknown
     Msg ID:    N/A
     ────────────────────────────────────────────────────────────────────────────────
     {
       "source": "test-sender",
       "content": "Hello Agent Registry!"
     }
     ════════════════════════════════════════════════════════════════════════════════
     ```


## 📄 Documentation

For detailed design specifications, please refer to:
- [Architecture Design](doc/architecture.md) — System architecture overview
- [Document Index](doc/registry.md) — Full documentation navigation
- **Protocol**: [Subjects & Topics](doc/protocol/subjects.md)
- **Agent**: [Registration & Heartbeat](doc/agent/registration.md) · [Collaboration](doc/agent/collaboration.md)
- **Registry**: [REST API & Webhook](doc/registry/api_http.md) · [MQ API](doc/registry/api_mq.md) · [Internals](doc/registry/internal.md)
- **Guide**: [Examples](doc/guide/examples.md) · [Configuration](doc/guide/config.md)
- [Roadmap](doc/roadmap.md)

## 🤝 Contributing

Please read our contribution guidelines before submitting pull requests.

## 📜 License

This project is licensed under the MIT License.
