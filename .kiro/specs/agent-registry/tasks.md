# Implementation Plan: Agent Registry

## Overview

Implement the Agent Registry system with a hybrid MQ Core (NATS JetStream) + REST Bridge (FastAPI) architecture, plus a Vue 3 Dashboard UI. Tasks are ordered by dependency: foundational layers first (models, config, storage), then core services, then API/egress, then UI.

## Tasks

- [x] 1. Set up project structure and foundational data models
  - [x] 1.1 Create project skeleton and dependencies
    - Create `pyproject.toml` with dependencies: pydantic, nats-py, fastapi, uvicorn, httpx, pyyaml, pytest, pytest-asyncio
    - Create directory structure: `src/agent_registry/{models,mq,core,api,egress,config}/`
    - Create `__init__.py` files for all packages
    - _Requirements: 1.1, 1.4, 1.5_

  - [x] 1.2 Implement core data models (agent.py)
    - Define `AgentStatus` literal type ("online", "idle", "busy", "offline")
    - Define `TransportType` literal type ("mq", "http")
    - Implement `AgentSkill` model with fields: id, name, description, tags, examples, inputModes, outputModes
    - Implement `AgentCapabilities` model with fields: streaming, pushNotifications, longRunningOperations, stateTransitionHistory
    - Implement `AgentCard` model with A2A standard fields + Registry extension fields (agent_id, mac, transport, endpoint, status)
    - Add validator: when transport="http", endpoint must be a valid URL; when transport="mq", endpoint can be null
    - Validate name, description, version, url, agent_id, mac, transport as non-empty strings
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

  - [x] 1.3 Implement envelope and message models (envelope.py, messages.py)
    - Implement `RegistryEnvelope` model with fields: message_id (UUID), timestamp, source, action, resource_type, payload, reply_to
    - Validate message_id, source, action, resource_type as non-empty strings
    - Implement `AgentRegisterPayload` (alias for AgentCard fields)
    - Implement `AgentRegisterResponse` with fields: success, registration_id, topics, ttl, error
    - Implement `TopicAssignment` with fields: unicast (str), multicast (list[str]), broadcast (str)
    - Implement `AgentHeartbeatPayload` with fields: agent_id, status, load (optional AgentLoad)
    - Implement `AgentLoad` with fields: cpu, memory, active_task_count
    - Implement `AgentDeregisterPayload` with fields: agent_id, reason
    - Implement `AgentDeregisterResponse` with fields: success, error
    - Implement `AgentDiscoverPayload` with fields: filter_skills, filter_status, filter_mac
    - Implement `AgentDiscoverResponse` with fields: agents, total
    - Implement `AgentEventPayload` with fields: agent_id, event, topics, reason
    - Implement `DiscussionCreatePayload`, `DiscussionCreateResponse`
    - Implement `CoworkCreatePayload`, `CoworkCreateResponse`
    - Implement `HeartbeatMessage` with validator for agent_id non-empty and status valid
    - _Requirements: 1.6, 1.7, 1.8_

  - [x] 1.4 Implement record models and permissions (records.py)
    - Implement `AgentPermissions` with fields: allow_create_discussion (default True), allow_create_cowork (default True)
    - Implement `AgentRecord` with fields: registration_id, card, topics, group_ids, last_seen, registered_at, ttl, permissions
    - Implement `GroupRecord` with fields: group_id, topic, criteria (GroupingCriteria), members
    - Implement `GroupingCriteria` with fields: skill_tags, mac
    - Implement `DiscussionRecord` with fields: discussion_id, topic, creator_id, topic_name, description, tags, created_at
    - Implement `CoworkRecord` with fields: task_id, topic, creator_id, task_name, description, required_skills, created_at
    - _Requirements: 13.5, 18.4, 18.7_

  - [x] 1.5 Implement configuration models (config.py)
    - Implement `HeartbeatConfig` with fields: ttl (default 30000), check_interval (default 10000), cleanup_delay (default 1800000)
    - Implement `StreamConfig` with fields: name, subjects, retention, max_age
    - Implement `MQCredentials` with fields: user, password, token
    - Implement `MQConfig` with fields: type, url, credentials, stream
    - Implement `ApiConfig` with fields: enabled, host, port, prefix, cors_origins
    - Implement `EgressConfig` with fields: enabled, max_retries, retry_backoff, request_timeout
    - Implement `RegistryConfig` with fields: id, heartbeat, api, egress
    - Implement `AppConfig` as top-level combining registry + mq sections
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5_

  - [ ] 1.6 Write unit tests for data models
    - Test AgentCard validation (non-empty strings, transport/endpoint rules)
    - Test RegistryEnvelope validation (non-empty required fields)
    - Test HeartbeatMessage validation (agent_id non-empty, valid status)
    - Test TopicAssignment validation (non-empty unicast, non-empty broadcast)
    - Test AgentStatus and TransportType literal constraints
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8_

- [x] 2. Implement configuration loading and in-memory storage
  - [x] 2.1 Implement YAML configuration loader (config/loader.py)
    - Implement `load_config(path: str) -> AppConfig` function
    - Implement environment variable substitution for `${VAR_NAME}` patterns in string values
    - Raise clear error with file path and validation details when file is missing or malformed
    - Create default `config/registry.yaml` with all configuration sections
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7_

  - [ ] 2.2 Write unit tests for configuration loader
    - Test successful YAML loading and parsing
    - Test environment variable substitution
    - Test error handling for missing file
    - Test error handling for malformed YAML
    - _Requirements: 12.1, 12.6, 12.7_

  - [x] 2.3 Implement in-memory storage (core/storage.py)
    - Implement `InMemoryStorage` class with asyncio Lock for thread safety
    - Implement agent CRUD: `put_agent`, `get_agent`, `remove_agent`, `list_agents`
    - Implement agent filtering: `filter_agents(skills, status, mac)` supporting AND logic on skill tags
    - Implement group CRUD: `put_group`, `get_group`, `remove_group`
    - Implement group membership: `add_member_to_group`, `remove_member_from_group`
    - Implement discussion CRUD: `put_discussion`, `get_discussion`, `remove_discussion`, `list_discussions`
    - Implement cowork CRUD: `put_cowork`, `get_cowork`, `remove_cowork`, `list_coworks`
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6_

  - [ ] 2.4 Write unit tests for in-memory storage
    - Test agent store/retrieve/remove by agent_id
    - Test group store/retrieve/remove and membership operations
    - Test agent filtering by skills, status, mac
    - Test discussion and cowork store/retrieve/remove/list
    - Test concurrent async access safety
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6_

- [x] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement MQ adapter layer
  - [x] 4.1 Implement MQ adapter abstract base class (mq/adapter.py)
    - Define `MQAdapter` ABC with abstract methods: connect, disconnect, publish, subscribe, request
    - Define `Subscription` ABC with abstract methods: unsubscribe, drain
    - _Requirements: 9.1_

  - [x] 4.2 Implement NATS JetStream adapter (mq/nats_adapter.py)
    - Implement `NatsJetStreamAdapter` extending `MQAdapter`
    - Implement `connect`: establish NATS connection, create JetStream context, add/update stream with configured subjects
    - Implement `publish`: publish data bytes to subject via JetStream
    - Implement `subscribe`: create subscription on subject with callback handler, return `NatsSubscription`
    - Implement `request`: perform request-reply with configurable timeout
    - Implement `disconnect`: drain connection and close cleanly
    - Implement `NatsSubscription` extending `Subscription`
    - _Requirements: 9.2, 9.3, 9.4, 9.5, 9.6, 9.7_

- [x] 5. Implement core registry services
  - [x] 5.1 Implement TopicAllocator (core/topic_allocator.py)
    - Implement `compute_group_id(skill_tags, mac) -> str` using SHA-256 hash of sorted unique tags + mac
    - Implement `allocate_topics(agent_id, group_id) -> TopicAssignment` returning unicast, multicast, broadcast topics
    - Unicast pattern: `a2a.agent.unicast.{agent_id}`
    - Multicast pattern: `a2a.agent.group.{group_id}`
    - Broadcast: fixed `a2a.agent.broadcast.all`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [ ] 5.2 Write unit tests for TopicAllocator
    - Test unicast topic pattern generation
    - Test group_id computation determinism (same inputs → same output)
    - Test that agents with same sorted skills + mac get same group_id
    - Test that different skills or mac produce different group_ids
    - Test broadcast topic is always `a2a.agent.broadcast.all`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [x] 5.3 Implement RegistryService (core/registry_service.py)
    - Implement `handle_register(envelope)`: validate AgentCard, check existing agent, compute topics, store record, broadcast online event, return response
    - Implement idempotent re-registration: update existing record, recompute group if skills changed
    - Implement `handle_deregister(envelope)`: remove agent record, remove from group, broadcast offline event
    - Implement `handle_discover(envelope)`: filter agents by skills/status/mac, return matching records with total count
    - Subscribe to `registry.agent.register`, `registry.agent.deregister`, `registry.agent.discover` on startup
    - Generate `registration_id` for new agents
    - Include `ttl` (default 30000ms) in registration response
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.6, 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6_

  - [ ] 5.4 Write unit tests for RegistryService
    - Test successful new agent registration with topic assignment
    - Test idempotent re-registration
    - Test registration with invalid AgentCard returns error
    - Test online event broadcast on registration
    - Test deregistration removes agent and broadcasts offline event
    - Test deregistration of non-existent agent returns error
    - Test discovery with skill filter
    - Test discovery with status filter
    - Test discovery with no filters returns all agents
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 5.1, 5.2, 5.3, 6.1, 6.2, 6.3, 6.5, 6.6_

  - [x] 5.5 Implement HeartbeatManager (core/heartbeat_manager.py)
    - Implement `handle_heartbeat(envelope)`: update agent last_seen, status, and load info
    - Implement periodic health check loop running at `check_interval`
    - Mark agents as "offline" when last_seen exceeds TTL, broadcast offline event
    - Remove agent records when offline duration exceeds `cleanup_delay`
    - Subscribe to `registry.agent.heartbeat` on startup
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_

  - [ ] 5.6 Write unit tests for HeartbeatManager
    - Test heartbeat updates last_seen and status
    - Test heartbeat stores load information
    - Test agent marked offline when TTL exceeded
    - Test offline event broadcast when agent goes offline
    - Test agent record removed after cleanup_delay
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_

  - [x] 5.7 Implement CollaborationManager (core/collaboration.py)
    - Implement `handle_discussion_create(envelope)`: check agent permissions, generate discussion_id, allocate topic `a2a.discussion.{discussion_id}`, store record, return response
    - Implement `handle_discussion_close(envelope)`: remove discussion record
    - Implement `handle_discussion_list(envelope)`: return all active discussions
    - Implement `handle_cowork_create(envelope)`: check agent permissions, generate task_id, allocate topic `a2a.cowork.{task_id}`, store record, return response
    - Implement `handle_cowork_close(envelope)`: remove cowork record
    - Implement `handle_cowork_list(envelope)`: return all active coworks
    - Return PERMISSION_DENIED error when agent lacks permission
    - Subscribe to `registry.discussion.*` and `registry.cowork.*` subjects on startup
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 8.1, 8.2, 8.3, 8.4, 8.5, 18.5, 18.6_

  - [ ] 5.8 Write unit tests for CollaborationManager
    - Test discussion creation returns discussion_id and topic
    - Test discussion close removes record
    - Test discussion list returns active discussions
    - Test cowork creation returns task_id and topic
    - Test cowork close removes record
    - Test cowork list returns active coworks
    - Test permission denied when allow_create_discussion=false
    - Test permission denied when allow_create_cowork=false
    - Test invalid payload returns error
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 8.1, 8.2, 8.3, 8.4, 8.5, 18.5, 18.6_

- [x] 6. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Implement REST API gateway and webhook egress
  - [x] 7.1 Implement FastAPI application factory (api/app.py)
    - Create FastAPI app with configurable prefix, CORS middleware with configured origins
    - Include agent routes router
    - Add exception handlers for validation errors (400) and generic errors (500)
    - _Requirements: 10.1, 10.7_

  - [x] 7.2 Implement REST API routes (api/routes.py)
    - Implement `POST /api/v1/agents/register`: validate body, wrap in RegistryEnvelope, send MQ request, return response
    - Implement `POST /api/v1/agents/heartbeat`: validate body, publish to MQ heartbeat subject
    - Implement `POST /api/v1/agents/deregister`: validate body, send MQ request, return response
    - Implement `GET /api/v1/agents`: translate query params to discover payload, send MQ request, return agents list
    - Implement `GET /api/v1/agents/{agent_id}`: lookup agent directly from storage, return full AgentRecord
    - Implement `PATCH /api/v1/agents/{agent_id}/permissions`: update agent permissions in storage
    - Handle MQ unavailable → HTTP 503 MQ_UNAVAILABLE
    - Handle validation errors → HTTP 400 INVALID_PAYLOAD
    - Handle MQ timeout → HTTP 408 TIMEOUT
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 18.2, 18.3_

  - [ ] 7.3 Write unit tests for REST API routes
    - Test register endpoint success path
    - Test heartbeat endpoint
    - Test deregister endpoint
    - Test discover endpoint with query params
    - Test get single agent endpoint
    - Test permissions PATCH endpoint
    - Test 503 when MQ unavailable
    - Test 400 on invalid payload
    - Test 408 on MQ timeout
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 18.3_

  - [x] 7.4 Implement WebhookEgress (egress/webhook.py)
    - On agent registration with transport="http", subscribe to agent's unicast topic
    - Forward MQ messages as HTTP POST to agent's endpoint with headers: X-Registry-Message-Id, X-Registry-Source, X-Registry-Topic, X-Registry-Reply-To
    - On HTTP 2xx response, forward response body back to reply subject
    - On HTTP 5xx, retry up to max_retries with exponential backoff from retry_backoff config
    - On HTTP 4xx, do not retry, return error to sender
    - On unreachable after all retries, mark agent offline and broadcast offline event
    - Respect configured request_timeout for each HTTP request
    - Use httpx.AsyncClient for async HTTP requests
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7_

  - [ ] 7.5 Write unit tests for WebhookEgress
    - Test subscription created for HTTP transport agents
    - Test message forwarding with correct headers
    - Test 2xx response forwarded to reply subject
    - Test 5xx triggers retry with backoff
    - Test 4xx does not retry
    - Test unreachable marks agent offline
    - Test request_timeout is respected
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7_

- [x] 8. Implement application entry point
  - [x] 8.1 Implement main.py entry point
    - Load configuration from YAML file path (CLI argument or default)
    - Initialize MQ adapter (NatsJetStreamAdapter) and connect to NATS
    - Initialize InMemoryStorage, TopicAllocator, HeartbeatManager, CollaborationManager, RegistryService
    - Start RegistryService (subscribe to all registry subjects)
    - If API enabled in config, start FastAPI server with uvicorn on configured host/port
    - If egress enabled in config, initialize WebhookEgress
    - Handle shutdown signal (SIGINT/SIGTERM): gracefully disconnect MQ, stop services
    - If MQ connection fails on startup, log error and exit with non-zero status
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5_

- [x] 9. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Implement Dashboard UI - Project setup and layout
  - [x] 10.1 Initialize Vue 3 + TypeScript project
    - Create `ui/` directory with Vite + Vue 3 + TypeScript scaffold
    - Configure `vite.config.ts` with API proxy to backend
    - Add Tailwind CSS configuration
    - Create `package.json` with dependencies: vue, vue-router, tailwindcss, axios
    - Create TypeScript interfaces in `types/agent.ts` matching backend models
    - _Requirements: 15.1, 15.4_

  - [x] 10.2 Implement navigation and layout components
    - Implement `NavSidebar.vue` with menu items: Agents, MCP (placeholder), Skills (placeholder), Statistics (placeholder)
    - Highlight currently active navigation item
    - Implement `TopHeader.vue` with Registry service name and connection status indicator
    - Implement `App.vue` with sidebar + header + router-view layout
    - Configure Vue Router with routes: /agents (default), /mcp, /skills, /stats
    - Implement responsive layout (minimum 768px)
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.6_

  - [x] 10.3 Implement placeholder pages
    - Create `McpPlaceholder.vue` with "Coming Soon" message
    - Create `SkillPlaceholder.vue` with "Coming Soon" message
    - Create `StatsPlaceholder.vue` with "Coming Soon" message
    - _Requirements: 15.5_

- [x] 11. Implement Dashboard UI - Agent list and detail views
  - [x] 11.1 Implement API client and composables
    - Create `api/registry.ts` with functions: fetchAgents, fetchAgent, updatePermissions
    - Create `composables/useAgents.ts` with polling logic (default 10s interval), pause on tab hidden
    - _Requirements: 16.7, 17.1_

  - [x] 11.2 Implement Agent List view
    - Create `AgentCard.vue` component displaying: name, agent_id, status indicator, transport type, skill tag badges
    - Implement color-coded status: green=online, blue=idle, orange=busy, gray=offline
    - Create `StatusBadge.vue` for reusable status indicator
    - Create `SkillTag.vue` for skill tag badges
    - Implement `AgentListView.vue` with responsive card grid layout
    - Add status filter toggle buttons (All, Online, Idle, Busy, Offline)
    - Add search input for filtering by name or agent_id
    - Add summary bar showing total count and count per status
    - Display empty state message when no agents registered
    - Display lock icon overlay on cards when any permission is restricted
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 18.8_

  - [x] 11.3 Implement Agent Detail view
    - Create `AgentDetailView.vue` displaying full AgentCard info: name, description, version, url, capabilities, skills, transport, endpoint, mac
    - Display Registry metadata: registration_id, registered_at, last_seen, TTL, assigned topics
    - Display statistics section: uptime, heartbeat count (placeholder), active discussions, active coworks
    - Display load information (cpu, memory, active_task_count) with visual progress bars when available
    - Add "Back to List" navigation link
    - Display skill tags as clickable badges that filter agent list by that skill
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7_

  - [x] 11.4 Implement Permission configuration UI
    - Create `PermissionToggle.vue` component with toggle switch
    - Add Permissions section in Agent Detail view with toggles: "Allow Create Discussion", "Allow Create Cowork"
    - On toggle change, send PATCH request to `/api/v1/agents/{agent_id}/permissions`
    - _Requirements: 18.1, 18.2_

- [x] 12. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Backend uses Python 3.11+ with Pydantic v2, FastAPI, nats-py, httpx, PyYAML
- Frontend uses Vue 3 + TypeScript with Vite, Tailwind CSS, and Vue Router
- Phase 1 only: MCP Server, Skill registration, and other 演进规划 items are NOT implemented
- The MCP/Skills/Statistics navigation items are placeholder pages only

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.5"] },
    { "id": 2, "tasks": ["1.3", "1.4"] },
    { "id": 3, "tasks": ["1.6", "2.1", "2.3"] },
    { "id": 4, "tasks": ["2.2", "2.4", "4.1"] },
    { "id": 5, "tasks": ["4.2", "5.1"] },
    { "id": 6, "tasks": ["5.2", "5.3", "5.5", "5.7"] },
    { "id": 7, "tasks": ["5.4", "5.6", "5.8"] },
    { "id": 8, "tasks": ["7.1"] },
    { "id": 9, "tasks": ["7.2", "7.4"] },
    { "id": 10, "tasks": ["7.3", "7.5", "8.1"] },
    { "id": 11, "tasks": ["10.1"] },
    { "id": 12, "tasks": ["10.2", "10.3"] },
    { "id": 13, "tasks": ["11.1"] },
    { "id": 14, "tasks": ["11.2", "11.3"] },
    { "id": 15, "tasks": ["11.4"] }
  ]
}
```
