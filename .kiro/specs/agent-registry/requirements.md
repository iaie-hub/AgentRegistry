# Requirements Document

## Introduction

Agent Registry is the core registration and discovery component for a Multi-Agent collaboration system. It provides Agent lifecycle management (registration, heartbeat, deregistration), capability-based grouping, dynamic topic allocation (unicast/multicast/broadcast), collaboration session management (Discussion and Cotask), a REST API gateway bridging HTTP agents to the MQ-native communication layer, and a web-based management dashboard for monitoring and configuring agents. Phase 1 implements in-memory storage with NATS JetStream as the MQ backend.

## Glossary

- **Registry**: The Agent Registry service that manages agent lifecycle and topic allocation
- **Agent**: An autonomous software entity that registers with the Registry and communicates via MQ or HTTP
- **AgentCard**: A standardized self-description manifest containing agent identity, capabilities, skills, and transport information
- **TopicAllocator**: The component responsible for computing group IDs and allocating unicast/multicast/broadcast topics
- **HeartbeatManager**: The component that monitors agent liveness via periodic heartbeat messages
- **CollaborationManager**: The component that manages Discussion and Cotask collaboration sessions
- **MQAdapter**: The abstract interface for message queue operations (publish, subscribe, request-reply)
- **NatsJetStreamAdapter**: The concrete MQ adapter implementation using NATS JetStream
- **WebhookEgress**: The component that bridges MQ messages to HTTP-only agents via webhook POST requests
- **RESTGateway**: The FastAPI application that translates HTTP requests into MQ messages
- **RegistryEnvelope**: The standardized message wrapper containing message_id, timestamp, source, action, resource_type, and payload
- **InMemoryStorage**: The in-memory data store for agent records and group records
- **TopicAssignment**: The set of topics (unicast, multicast, broadcast) assigned to an agent upon registration
- **GroupingCriteria**: The combination of skill tags and MAC address used to compute group membership
- **Dashboard**: The web-based management UI for viewing and managing registered agents
- **AgentPermissions**: The permission settings controlling whether an agent is allowed to initiate discussions and collaborative tasks

## Requirements

### Requirement 1: Data Model Validation

**User Story:** As a developer, I want all data structures validated via Pydantic models, so that invalid data is rejected at system boundaries.

#### Acceptance Criteria

1. THE Registry SHALL validate AgentCard fields (name, description, version, url, agent_id, mac, transport) as non-empty strings upon deserialization
2. WHEN an AgentCard has transport="http", THE Registry SHALL require the endpoint field to be a valid URL
3. WHEN an AgentCard has transport="mq", THE Registry SHALL accept a missing or null endpoint field
4. THE Registry SHALL validate AgentStatus values as one of: "online", "idle", "busy", "offline"
5. THE Registry SHALL validate TransportType values as one of: "mq", "http"
6. THE Registry SHALL validate RegistryEnvelope fields (message_id, source, action, resource_type) as non-empty strings
7. WHEN a HeartbeatMessage is received, THE Registry SHALL validate that agent_id is a non-empty string and status is a valid AgentStatus
8. THE Registry SHALL validate TopicAssignment contains a non-empty unicast string, a list of multicast strings, and a non-empty broadcast string

### Requirement 2: Agent Registration

**User Story:** As an agent, I want to register with the Registry, so that I receive topic assignments and join the communication network.

#### Acceptance Criteria

1. WHEN a valid registration message is received on registry.agent.register, THE RegistryService SHALL create a new AgentRecord and return a successful AgentRegisterResponse with topic assignments
2. WHEN a registration message is received for an already-registered agent_id, THE RegistryService SHALL perform an idempotent update of the existing record and return the current topic assignments
3. WHEN a registration message contains an invalid AgentCard, THE RegistryService SHALL return an error response with success=false and a descriptive error message
4. WHEN a new agent registers successfully, THE RegistryService SHALL broadcast an online event to registry.agent.event.online
5. THE RegistryService SHALL assign a registration_id to each newly registered agent
6. THE RegistryService SHALL include a ttl value (default 30000ms) in the registration response indicating the heartbeat deadline

### Requirement 3: Topic Allocation

**User Story:** As an agent, I want to receive unicast, multicast, and broadcast topic assignments, so that I can participate in point-to-point, group, and system-wide communication.

#### Acceptance Criteria

1. WHEN an agent registers, THE TopicAllocator SHALL assign a unicast topic following the pattern a2a.agent.unicast.{agent_id}
2. WHEN an agent registers, THE TopicAllocator SHALL compute a group_id from the sorted unique skill tags and MAC address using SHA-256 hashing
3. WHEN an agent registers, THE TopicAllocator SHALL assign a multicast topic following the pattern a2a.agent.group.{group_id}
4. THE TopicAllocator SHALL assign the fixed broadcast topic a2a.agent.broadcast.all to every registered agent
5. WHEN two agents share the same sorted skill tags and MAC address, THE TopicAllocator SHALL assign them to the same multicast group
6. WHEN an existing agent re-registers with changed skills, THE TopicAllocator SHALL recompute the group assignment

### Requirement 4: Heartbeat and Health Monitoring

**User Story:** As a system operator, I want agents to send periodic heartbeats, so that the Registry can detect offline agents and maintain accurate status.

#### Acceptance Criteria

1. WHEN a valid heartbeat message is received on registry.agent.heartbeat, THE HeartbeatManager SHALL update the agent's last_seen timestamp and status
2. WHEN a heartbeat message includes load information, THE HeartbeatManager SHALL store the cpu, memory, and active_task_count values
3. WHEN an agent's last_seen timestamp exceeds the configured TTL, THE HeartbeatManager SHALL mark the agent status as "offline"
4. WHEN an agent is marked offline, THE HeartbeatManager SHALL broadcast an offline event to registry.agent.event.offline
5. WHEN an offline agent has exceeded the configured cleanup_delay, THE HeartbeatManager SHALL remove the agent record from storage
6. THE HeartbeatManager SHALL run periodic health checks at the configured check_interval

### Requirement 5: Agent Deregistration

**User Story:** As an agent, I want to deregister from the Registry, so that my resources are released and other agents are notified of my departure.

#### Acceptance Criteria

1. WHEN a valid deregister message is received on registry.agent.deregister, THE RegistryService SHALL remove the agent record from storage and return success=true
2. WHEN an agent is deregistered, THE RegistryService SHALL broadcast an offline event with the deregistration reason
3. WHEN a deregister message references a non-existent agent_id, THE RegistryService SHALL return success=false with a descriptive error
4. WHEN an agent is deregistered, THE RegistryService SHALL remove the agent from its multicast group membership

### Requirement 6: Agent Discovery

**User Story:** As an agent or orchestrator, I want to discover registered agents by skill, status, or other criteria, so that I can find suitable collaborators.

#### Acceptance Criteria

1. WHEN a discover message is received on registry.agent.discover, THE RegistryService SHALL return a list of matching AgentRecords
2. WHEN filter_skills is specified, THE RegistryService SHALL return only agents whose skill tags include all specified filter values
3. WHEN filter_status is specified, THE RegistryService SHALL return only agents matching the specified status
4. WHEN filter_mac is specified, THE RegistryService SHALL return only agents on the specified machine
5. WHEN no filters are specified, THE RegistryService SHALL return all registered agents
6. THE RegistryService SHALL include the total count of matching agents in the discovery response

### Requirement 7: Collaboration - Discussion

**User Story:** As an agent, I want to create and manage discussion groups, so that multiple agents can participate in open-ended conversations.

#### Acceptance Criteria

1. WHEN a valid discussion create message is received on registry.discussion.create, THE CollaborationManager SHALL generate a unique discussion_id and allocate a topic following the pattern a2a.discussion.{discussion_id}
2. WHEN a discussion is created successfully, THE CollaborationManager SHALL return the discussion_id and allocated topic
3. WHEN a discussion close message is received, THE CollaborationManager SHALL remove the discussion record from storage
4. WHEN a discussion list message is received, THE CollaborationManager SHALL return all active discussion records
5. IF a discussion create message contains invalid payload, THEN THE CollaborationManager SHALL return success=false with a descriptive error

### Requirement 8: Collaboration - Cotask

**User Story:** As an agent, I want to create and manage collaborative tasks, so that multiple agents with required skills can work together on structured tasks.

#### Acceptance Criteria

1. WHEN a valid cotask create message is received on registry.cotask.create, THE CollaborationManager SHALL generate a unique task_id and allocate a topic following the pattern a2a.cotask.{task_id}
2. WHEN a cotask is created successfully, THE CollaborationManager SHALL return the task_id and allocated topic
3. WHEN a cotask close message is received, THE CollaborationManager SHALL remove the cotask record from storage
4. WHEN a cotask list message is received, THE CollaborationManager SHALL return all active cotask records
5. IF a cotask create message contains invalid payload, THEN THE CollaborationManager SHALL return success=false with a descriptive error

### Requirement 9: MQ Adapter Abstraction

**User Story:** As a developer, I want an abstract MQ adapter interface, so that the system can support multiple MQ backends without changing core logic.

#### Acceptance Criteria

1. THE MQAdapter SHALL define abstract methods: connect, disconnect, publish, subscribe, and request
2. THE NatsJetStreamAdapter SHALL implement all MQAdapter abstract methods using the nats-py library
3. WHEN connect is called, THE NatsJetStreamAdapter SHALL establish a connection to NATS and create the configured JetStream stream
4. WHEN publish is called, THE NatsJetStreamAdapter SHALL publish the data bytes to the specified subject via JetStream
5. WHEN subscribe is called, THE NatsJetStreamAdapter SHALL create a subscription on the specified subject with the provided callback handler
6. WHEN request is called, THE NatsJetStreamAdapter SHALL perform a request-reply operation with the specified timeout
7. WHEN disconnect is called, THE NatsJetStreamAdapter SHALL drain the connection and close it cleanly

### Requirement 10: REST API Gateway

**User Story:** As an HTTP-based agent, I want to interact with the Registry via REST API, so that I can register, send heartbeats, and discover agents without direct MQ access.

#### Acceptance Criteria

1. THE RESTGateway SHALL expose POST /api/v1/agents/register that translates the HTTP request into a MQ message on registry.agent.register and returns the response
2. THE RESTGateway SHALL expose POST /api/v1/agents/heartbeat that translates the HTTP request into a MQ message on registry.agent.heartbeat
3. THE RESTGateway SHALL expose POST /api/v1/agents/deregister that translates the HTTP request into a MQ message on registry.agent.deregister and returns the response
4. THE RESTGateway SHALL expose GET /api/v1/agents that translates query parameters into a discover message on registry.agent.discover and returns matching agents
5. THE RESTGateway SHALL expose GET /api/v1/agents/{agent_id} that returns the full AgentRecord for the specified agent
6. WHEN the MQ backend is unavailable, THE RESTGateway SHALL return HTTP 503 with error code MQ_UNAVAILABLE
7. WHEN a request body fails Pydantic validation, THE RESTGateway SHALL return HTTP 400 with error code INVALID_PAYLOAD
8. WHEN a MQ request times out, THE RESTGateway SHALL return HTTP 408 with error code TIMEOUT

### Requirement 11: Webhook Egress

**User Story:** As an HTTP-only agent, I want to receive MQ messages via webhook push, so that I can participate in the communication network without subscribing to MQ topics directly.

#### Acceptance Criteria

1. WHEN an agent registers with transport="http", THE WebhookEgress SHALL subscribe to that agent's unicast topic and forward messages as HTTP POST to the agent's endpoint
2. THE WebhookEgress SHALL include headers X-Registry-Message-Id, X-Registry-Source, X-Registry-Topic, and X-Registry-Reply-To in webhook requests
3. WHEN a webhook delivery receives an HTTP 2xx response, THE WebhookEgress SHALL forward the response body back to the original sender's reply subject
4. WHEN a webhook delivery fails with a 5xx response, THE WebhookEgress SHALL retry up to max_retries times with exponential backoff as configured
5. WHEN a webhook delivery fails with a 4xx response, THE WebhookEgress SHALL not retry and return an error to the sender
6. WHEN a webhook endpoint is unreachable after all retries, THE WebhookEgress SHALL mark the agent as offline and broadcast an offline event
7. THE WebhookEgress SHALL respect the configured request_timeout for each HTTP request

### Requirement 12: Configuration Loading

**User Story:** As a system operator, I want to configure the Registry via a YAML file, so that I can customize behavior without code changes.

#### Acceptance Criteria

1. WHEN the Registry starts, THE system SHALL load configuration from the specified YAML file path
2. THE configuration SHALL support registry settings including heartbeat TTL, check_interval, and cleanup_delay
3. THE configuration SHALL support MQ connection settings including type, url, credentials, and stream configuration
4. THE configuration SHALL support API gateway settings including host, port, prefix, and CORS origins
5. THE configuration SHALL support Webhook egress settings including max_retries, retry_backoff, and request_timeout
6. WHEN the configuration file is missing or malformed, THE system SHALL raise a clear error with the file path and validation details
7. THE configuration SHALL support environment variable substitution in string values using ${VAR_NAME} syntax

### Requirement 13: In-Memory Storage

**User Story:** As a developer, I want an in-memory storage layer, so that agent records and group records are efficiently stored and retrieved during Phase 1.

#### Acceptance Criteria

1. THE InMemoryStorage SHALL store and retrieve AgentRecords indexed by agent_id
2. THE InMemoryStorage SHALL store and retrieve GroupRecords indexed by group_id
3. THE InMemoryStorage SHALL support adding and removing agents from group membership lists
4. THE InMemoryStorage SHALL support filtering agents by skill tags, status, and MAC address
5. THE InMemoryStorage SHALL support storing and retrieving Discussion and Cotask records
6. THE InMemoryStorage SHALL be thread-safe for concurrent async access

### Requirement 14: Application Entry Point

**User Story:** As a system operator, I want a single entry point to start the Registry, so that all components are initialized and connected in the correct order.

#### Acceptance Criteria

1. WHEN the application starts, THE main entry point SHALL load configuration, initialize the MQ adapter, connect to NATS, and start the RegistryService
2. WHEN the application starts with API enabled, THE main entry point SHALL start the FastAPI server on the configured host and port
3. WHEN the application starts with egress enabled, THE main entry point SHALL initialize the WebhookEgress component
4. WHEN the application receives a shutdown signal, THE main entry point SHALL gracefully disconnect from MQ and stop all services
5. IF MQ connection fails on startup, THEN THE main entry point SHALL log the error and exit with a non-zero status code


### Requirement 15: Dashboard Navigation and Layout

**User Story:** As a system operator, I want a web dashboard with a navigation menu, so that I can access different management sections (Agents, MCP, Skills, Statistics) as the system evolves.

#### Acceptance Criteria

1. THE Dashboard SHALL provide a persistent left-side navigation menu with menu items for: Agents, MCP (placeholder), Skills (placeholder), and Statistics (placeholder)
2. THE Dashboard SHALL highlight the currently active navigation item
3. THE Dashboard SHALL render the Agents page as the default landing view
4. THE Dashboard SHALL use a responsive layout that adapts to desktop and tablet screen widths (minimum 768px)
5. THE MCP, Skills, and Statistics navigation items SHALL display a "Coming Soon" placeholder page when clicked
6. THE Dashboard SHALL display a top header bar showing the Registry service name and connection status indicator

### Requirement 16: Agent List View

**User Story:** As a system operator, I want to see all registered agents displayed as cards, so that I can quickly assess the fleet status at a glance.

#### Acceptance Criteria

1. THE Agent List page SHALL display each registered agent as a card in a responsive grid layout
2. EACH agent card SHALL display: agent name, agent_id, current status (with color-coded indicator), transport type (MQ/HTTP), and skill tag badges
3. THE agent card status indicator SHALL use green for "online", blue for "idle", orange for "busy", and gray for "offline"
4. THE Agent List page SHALL support filtering agents by status using toggle buttons (All, Online, Idle, Busy, Offline)
5. THE Agent List page SHALL support searching agents by name or agent_id via a search input field
6. THE Agent List page SHALL display a summary bar showing total agent count and count per status
7. THE Agent List page SHALL auto-refresh agent data at a configurable polling interval (default 10 seconds)
8. WHEN no agents are registered, THE Agent List page SHALL display an empty state message with guidance

### Requirement 17: Agent Detail View

**User Story:** As a system operator, I want to click an agent card to view its full details and statistics, so that I can inspect its configuration, health, and activity.

#### Acceptance Criteria

1. WHEN a user clicks an agent card, THE Dashboard SHALL navigate to the Agent Detail view for that agent
2. THE Agent Detail view SHALL display the full AgentCard information: name, description, version, url, capabilities, skills list, transport, endpoint, and MAC address
3. THE Agent Detail view SHALL display Registry metadata: registration_id, registered_at timestamp, last_seen timestamp, TTL, and assigned topics (unicast, multicast, broadcast)
4. THE Agent Detail view SHALL display a statistics section showing: uptime since registration, heartbeat count (placeholder for future enrichment), active discussions participated, and active cotasks participated
5. THE Agent Detail view SHALL display the agent's current load information (cpu, memory, active_task_count) when available, with visual progress bars
6. THE Agent Detail view SHALL provide a "Back to List" navigation link
7. THE Agent Detail view SHALL display the agent's skill tags as clickable badges that filter the agent list by that skill

### Requirement 18: Agent Permission Configuration

**User Story:** As a system operator, I want to configure per-agent permissions for initiating discussions and collaborative tasks, so that I can control which agents are allowed to create collaboration sessions.

#### Acceptance Criteria

1. THE Agent Detail view SHALL include a Permissions section with toggle switches for: "Allow Create Discussion" and "Allow Create Cotask"
2. WHEN a permission toggle is changed, THE Dashboard SHALL send a PATCH request to the REST API to persist the permission change
3. THE REST API SHALL expose PATCH /api/v1/agents/{agent_id}/permissions accepting a JSON body with allow_create_discussion (boolean) and allow_create_cotask (boolean) fields
4. THE default permissions for a newly registered agent SHALL be allow_create_discussion=true and allow_create_cotask=true
5. WHEN an agent with allow_create_discussion=false sends a registry.discussion.create message, THE CollaborationManager SHALL return success=false with error "PERMISSION_DENIED: agent not allowed to create discussions"
6. WHEN an agent with allow_create_cotask=false sends a registry.cotask.create message, THE CollaborationManager SHALL return success=false with error "PERMISSION_DENIED: agent not allowed to create cotasks"
7. THE InMemoryStorage SHALL store AgentPermissions as part of the AgentRecord
8. THE Agent List card SHALL display a small lock icon overlay when any permission is restricted for that agent
