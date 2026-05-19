# Design Document: Agent Registry

## Overview

Agent Registry is the core registration and discovery component in a Multi-Agent collaboration system. It manages Agent lifecycle (registration, heartbeat, deregistration), capability-based grouping, dynamic topic allocation (unicast/multicast/broadcast), and communication topology establishment between agents.

The system follows a hybrid architecture: **MQ Core (NATS JetStream) + REST Bridge (FastAPI)**. The MQ layer is the first-class citizen for high-performance agent communication, while the REST API gateway supports heterogeneous access for HTTP-based agents. A Webhook Egress component bridges MQ messages to HTTP agents that cannot subscribe to topics directly.

Phase 1 scope covers: Pydantic data models, MQ adapter abstraction with NATS implementation, registry core service (registration, heartbeat, discovery, collaboration), FastAPI REST gateway, Webhook egress, YAML configuration, and in-memory storage.

Reference design documents: #[[file:doc/architecture.md]], #[[file:doc/protocol/messages.md]], #[[file:doc/protocol/subjects.md]], #[[file:doc/agent/registration.md]], #[[file:doc/agent/collaboration.md]], #[[file:doc/registry/api.md]], #[[file:doc/registry/internal.md]], #[[file:doc/guide/config.md]]

## Architecture

```mermaid
graph TD
    subgraph "Agent Registry System"
        Config[config/registry.yaml]
        Main[main.py - Entry Point]
        
        subgraph "Core Layer"
            RS[RegistryService]
            HB[HeartbeatManager]
            TA[TopicAllocator]
            ST[InMemoryStorage]
            CM[CollaborationManager]
        end
        
        subgraph "MQ Layer"
            ABC[MQAdapter ABC]
            NATS[NatsJetStreamAdapter]
        end
        
        subgraph "API Layer"
            FA[FastAPI App]
            Routes[Agent Routes]
        end
        
        subgraph "Egress Layer"
            WH[WebhookEgress]
        end
    end

    Main --> Config
    Main --> RS
    Main --> FA
    Main --> WH
    
    RS --> ABC
    RS --> ST
    RS --> HB
    RS --> TA
    RS --> CM
    
    ABC --> NATS
    FA --> ABC
    Routes --> FA
    WH --> ABC
    WH --> ST
    
    MQAgent[MQ-Native Agent] <--> NATS
    HTTPAgent[HTTP Agent] <--> FA
    WH --> HTTPAgent
```

## Project Structure

```
src/
├── agent_registry/
│   ├── __init__.py
│   ├── main.py                    # Application entry point (asyncio)
│   ├── models/
│   │   ├── __init__.py
│   │   ├── agent.py               # AgentCard, AgentSkill, AgentCapabilities, AgentStatus, TransportType
│   │   ├── envelope.py            # RegistryEnvelope
│   │   ├── messages.py            # All request/response payloads
│   │   ├── records.py             # AgentRecord, GroupRecord, DiscussionRecord, CoworkRecord
│   │   └── config.py              # Configuration Pydantic models
│   ├── mq/
│   │   ├── __init__.py
│   │   ├── adapter.py             # MQAdapter ABC + Subscription ABC
│   │   └── nats_adapter.py        # NatsJetStreamAdapter implementation
│   ├── core/
│   │   ├── __init__.py
│   │   ├── registry_service.py    # RegistryService (main orchestrator)
│   │   ├── heartbeat_manager.py   # HeartbeatManager (TTL checks, cleanup)
│   │   ├── topic_allocator.py     # TopicAllocator (group computation, topic assignment)
│   │   ├── collaboration.py       # CollaborationManager (Discussion + Cowork)
│   │   └── storage.py             # InMemoryStorage
│   ├── api/
│   │   ├── __init__.py
│   │   ├── app.py                 # FastAPI app factory
│   │   └── routes.py              # Agent REST routes (including permissions endpoint)
│   ├── egress/
│   │   ├── __init__.py
│   │   └── webhook.py             # WebhookEgress
│   └── config/
│       ├── __init__.py
│       └── loader.py              # YAML config loading with env var substitution
├── ui/                             # Dashboard SPA (Vue 3 + TypeScript)
│   ├── src/
│   │   ├── App.vue
│   │   ├── main.ts
│   │   ├── router/index.ts
│   │   ├── views/
│   │   │   ├── AgentListView.vue
│   │   │   ├── AgentDetailView.vue
│   │   │   ├── McpPlaceholder.vue
│   │   │   ├── SkillPlaceholder.vue
│   │   │   └── StatsPlaceholder.vue
│   │   ├── components/
│   │   │   ├── NavSidebar.vue
│   │   │   ├── TopHeader.vue
│   │   │   ├── AgentCard.vue
│   │   │   ├── StatusBadge.vue
│   │   │   ├── SkillTag.vue
│   │   │   └── PermissionToggle.vue
│   │   ├── composables/useAgents.ts
│   │   ├── types/agent.ts
│   │   └── api/registry.ts
│   ├── index.html
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── package.json
├── config/
│   └── registry.yaml              # Default configuration file
├── tests/
│   ├── __init__.py
│   ├── test_models.py
│   ├── test_topic_allocator.py
│   ├── test_registry_service.py
│   ├── test_heartbeat_manager.py
│   ├── test_collaboration.py
│   ├── test_storage.py
│   ├── test_api_routes.py
│   ├── test_webhook_egress.py
│   └── test_config_loader.py
├── pyproject.toml
└── README.md
```

## Sequence Diagrams

### Agent Registration Flow

```mermaid
sequenceDiagram
    participant Agent as Agent
    participant MQ as NATS JetStream
    participant RS as RegistryService
    participant ST as InMemoryStorage
    participant TA as TopicAllocator

    Agent->>MQ: publish registry.agent.register (RegistryEnvelope)
    MQ->>RS: deliver message
    RS->>RS: validate AgentCard via Pydantic
    RS->>ST: check if agent_id exists
    
    alt New Agent
        RS->>TA: compute_group_id(skills, mac)
        TA-->>RS: group_id
        RS->>TA: allocate_topics(agent_id, group_id)
        TA-->>RS: TopicAssignment
        RS->>ST: store AgentRecord
        RS->>MQ: broadcast online event to registry.agent.event.online
    else Existing Agent
        RS->>TA: recompute groups if skills changed
        RS->>ST: update AgentRecord
    end
    
    RS->>MQ: reply with AgentRegisterResponse
    MQ->>Agent: receive topic assignment
```

### Heartbeat and Health Check Flow

```mermaid
sequenceDiagram
    participant Agent as Agent
    participant MQ as NATS
    participant HB as HeartbeatManager
    participant ST as InMemoryStorage

    loop Every TTL/3
        Agent->>MQ: publish registry.agent.heartbeat
        MQ->>HB: deliver heartbeat
        HB->>ST: update last_seen + status
    end

    loop Every check_interval
        HB->>ST: scan all agents
        HB->>HB: check last_seen vs TTL
        alt Agent exceeded TTL
            HB->>ST: mark agent offline
            HB->>MQ: broadcast offline event
        end
        alt Agent exceeded cleanup_delay
            HB->>ST: remove agent record
        end
    end
```

### REST API Gateway Flow

```mermaid
sequenceDiagram
    participant Client as HTTP Agent
    participant API as FastAPI Gateway
    participant MQ as NATS
    participant RS as RegistryService

    Client->>API: POST /api/v1/agents/register
    API->>API: Pydantic validation
    API->>MQ: NATS request → registry.agent.register
    MQ->>RS: deliver message
    RS->>MQ: reply with response
    MQ->>API: receive response
    API->>Client: HTTP 200 JSON
```

### Webhook Egress Flow

```mermaid
sequenceDiagram
    participant Sender as MQ Agent
    participant MQ as NATS
    participant WH as WebhookEgress
    participant HTTP as HTTP Agent

    Note over HTTP: Registered with transport=http, endpoint=http://x.x.x.x/task
    
    Sender->>MQ: publish to a2a.agent.unicast.{http-agent-id}
    MQ->>WH: deliver message (subscribed on behalf of HTTP agent)
    WH->>HTTP: POST endpoint with headers (X-Registry-*)
    
    alt HTTP 2xx
        HTTP-->>WH: response body
        WH->>MQ: publish response to reply subject
    else HTTP 5xx
        WH->>WH: retry with exponential backoff
    else HTTP 4xx
        WH->>MQ: publish error to reply subject
    else Unreachable after retries
        WH->>WH: mark agent offline
        WH->>MQ: broadcast offline event
    end
```

## Data Models

### Core Types

```python
AgentStatus = Literal["online", "idle", "busy", "offline"]
TransportType = Literal["mq", "http"]
```

### AgentCard (Registration Payload)

Fields: name, description, version, url, capabilities (AgentCapabilities), skills (list[AgentSkill]), defaultInputModes, defaultOutputModes, securitySchemes, authentication, icon, agent_id, mac, transport, endpoint, status, timestamp.

### RegistryEnvelope (Message Wrapper)

Fields: message_id (UUID), timestamp, source, action, resource_type, payload (dict), reply_to (optional).

### TopicAssignment

Fields: unicast (str), multicast (list[str]), broadcast (str).

### AgentRecord (Storage)

Fields: registration_id, card (AgentCard), topics (TopicAssignment), group_ids (list[str]), last_seen (datetime), registered_at (datetime), ttl (int ms).

### GroupRecord (Storage)

Fields: group_id, topic, criteria (GroupingCriteria), members (list[str]).

### Configuration Models

- RegistryConfig: id, heartbeat (HeartbeatConfig), topics (TopicsConfig), api (ApiConfig), egress (EgressConfig)
- MQConfig: type, url, credentials (MQCredentials), stream (StreamConfig)
- HeartbeatConfig: ttl, check_interval, cleanup_delay
- ApiConfig: enabled, host, port, prefix, cors_origins
- EgressConfig: enabled, max_retries, retry_backoff (list[int]), request_timeout

## Key Algorithms

### Topic Allocation - Group ID Computation

```python
import hashlib

def compute_group_id(skill_tags: list[str], mac: str) -> str:
    tag_key = ":".join(sorted(set(skill_tags)))
    group_seed = f"{tag_key}@{mac}"
    hash_hex = hashlib.sha256(group_seed.encode()).hexdigest()[:12]
    return f"grp-{hash_hex}"
```

### Environment Variable Substitution

Config loader replaces `${VAR_NAME}` patterns in YAML string values with corresponding environment variable values.

## Subject/Topic Naming

| Subject | Purpose | Pattern |
|---------|---------|---------|
| registry.agent.register | Agent registration | Request-Reply |
| registry.agent.heartbeat | Agent heartbeat | Fire-and-Forget |
| registry.agent.deregister | Agent deregistration | Request-Reply |
| registry.agent.discover | Agent discovery | Request-Reply |
| registry.agent.event.online | Online broadcast | Publish |
| registry.agent.event.offline | Offline broadcast | Publish |
| registry.discussion.create | Create discussion | Request-Reply |
| registry.discussion.close | Close discussion | Request-Reply |
| registry.discussion.list | List discussions | Request-Reply |
| registry.cowork.create | Create cowork | Request-Reply |
| registry.cowork.close | Close cowork | Request-Reply |
| registry.cowork.list | List coworks | Request-Reply |

## REST API Endpoints

| Method | Path | MQ Subject |
|--------|------|------------|
| POST | /api/v1/agents/register | registry.agent.register |
| POST | /api/v1/agents/heartbeat | registry.agent.heartbeat |
| POST | /api/v1/agents/deregister | registry.agent.deregister |
| GET | /api/v1/agents | registry.agent.discover |
| GET | /api/v1/agents/{agent_id} | Direct storage lookup |
| PATCH | /api/v1/agents/{agent_id}/permissions | Direct storage update |

## Error Handling

| Scenario | Strategy |
|----------|----------|
| MQ connection failure | Log error, exit with non-zero code on startup |
| Invalid message format | Return error response, log warning, continue |
| Heartbeat timeout | Mark offline, broadcast event, retain record |
| Cleanup delay exceeded | Remove agent record from storage |
| Webhook delivery failure (5xx) | Retry with exponential backoff |
| Webhook delivery failure (4xx) | No retry, return error |
| Webhook unreachable | Mark agent offline, broadcast event |
| REST MQ unavailable | HTTP 503 MQ_UNAVAILABLE |
| REST validation error | HTTP 400 INVALID_PAYLOAD |
| REST MQ timeout | HTTP 408 TIMEOUT |

## Dashboard UI

### UI Architecture

The Dashboard is a single-page application (SPA) served by the same FastAPI backend. It uses Vue 3 + TypeScript with Vite as the build tool, and communicates with the backend via the existing REST API.

```
ui/
├── src/
│   ├── App.vue                    # Root component with navigation layout
│   ├── main.ts                    # Vue app entry point
│   ├── router/
│   │   └── index.ts              # Vue Router configuration
│   ├── views/
│   │   ├── AgentListView.vue     # Agent card grid with filters
│   │   ├── AgentDetailView.vue   # Agent detail + stats + permissions
│   │   ├── McpPlaceholder.vue    # Coming Soon placeholder
│   │   ├── SkillPlaceholder.vue  # Coming Soon placeholder
│   │   └── StatsPlaceholder.vue  # Coming Soon placeholder
│   ├── components/
│   │   ├── NavSidebar.vue        # Left navigation menu
│   │   ├── TopHeader.vue         # Header with service name + status
│   │   ├── AgentCard.vue         # Individual agent card component
│   │   ├── StatusBadge.vue       # Color-coded status indicator
│   │   ├── SkillTag.vue          # Skill tag badge component
│   │   └── PermissionToggle.vue  # Permission switch component
│   ├── composables/
│   │   └── useAgents.ts          # Agent data fetching + polling
│   ├── types/
│   │   └── agent.ts              # TypeScript interfaces
│   └── api/
│       └── registry.ts           # REST API client
├── index.html
├── vite.config.ts
├── tsconfig.json
└── package.json
```

### Navigation Structure

| Menu Item | Route | Status |
|-----------|-------|--------|
| Agents | /agents | Active (Phase 1) |
| MCP | /mcp | Placeholder |
| Skills | /skills | Placeholder |
| Statistics | /stats | Placeholder |

### New REST API Endpoint (Permissions)

| Method | Path | Description |
|--------|------|-------------|
| PATCH | /api/v1/agents/{agent_id}/permissions | Update agent permissions |

Request body:
```json
{
  "allow_create_discussion": true,
  "allow_create_cowork": false
}
```

### AgentPermissions Data Model

```python
class AgentPermissions(BaseModel):
    allow_create_discussion: bool = True
    allow_create_cowork: bool = True
```

Added to AgentRecord:
```python
class AgentRecord(BaseModel):
    # ... existing fields ...
    permissions: AgentPermissions = AgentPermissions()
```

### UI Polling Strategy

The Agent List view polls GET /api/v1/agents every 10 seconds (configurable) to refresh agent status. The polling interval is paused when the browser tab is not visible.

## Technology Stack

- Python 3.11+
- Pydantic v2 (data validation)
- nats-py (NATS JetStream client)
- FastAPI + Uvicorn (REST gateway)
- httpx (async HTTP client for webhook egress)
- PyYAML (configuration loading)
- pytest + pytest-asyncio (testing)
- Vue 3 + TypeScript (dashboard UI)
- Vite (frontend build tool)
- Tailwind CSS (UI styling)
