"""Configuration Pydantic models for Agent Registry."""

from typing import Literal, Optional

from pydantic import BaseModel


class HeartbeatConfig(BaseModel):
    """Heartbeat and health check configuration."""

    ttl: int = 150000  # Agent heartbeat TTL (ms) — must be > agent send interval with margin
    check_interval: int = 10000  # Health check interval (ms)
    cleanup_delay: int = 1800000  # Offline agent cleanup delay (ms)


class StreamConfig(BaseModel):
    """NATS JetStream stream configuration."""

    name: str = "AGENT_REGISTRY"
    subjects: list[str] = ["registry.>", "a2a.>"]
    retention: Literal["limits", "interest", "workqueue"] = "limits"
    max_age: int = 86400  # 24h in seconds
    durable_name: Optional[str] = None  # Durable consumer name for incremental consumption


class MQCredentials(BaseModel):
    """Message queue authentication credentials."""

    user: Optional[str] = None
    password: Optional[str] = None
    token: Optional[str] = None


class MQConfig(BaseModel):
    """Message queue connection configuration."""

    type: Literal["nats", "rabbitmq", "kafka"] = "nats"
    url: str = "nats://localhost:4222"
    credentials: Optional[MQCredentials] = None
    stream: StreamConfig = StreamConfig()


class ApiConfig(BaseModel):
    """REST API gateway configuration."""

    enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    prefix: str = "/api/v1"
    cors_origins: list[str] = ["*"]


class EgressConfig(BaseModel):
    """Webhook egress configuration."""

    enabled: bool = True
    max_retries: int = 3
    retry_backoff: list[int] = [1, 2, 4]  # Retry intervals in seconds
    request_timeout: int = 10  # HTTP request timeout in seconds


class TopicsConfig(BaseModel):
    """Configurable MQ subject names for all Registry operations."""

    agent_register: str = "registry.agent.register"
    agent_heartbeat: str = "registry.agent.heartbeat"
    agent_deregister: str = "registry.agent.deregister"
    agent_discover: str = "registry.agent.discover"
    agent_event_online: str = "registry.agent.event.online"
    agent_event_offline: str = "registry.agent.event.offline"
    discussion_create: str = "registry.discussion.create"
    discussion_close: str = "registry.discussion.close"
    discussion_list: str = "registry.discussion.list"
    discussion_get: str = "registry.discussion.get"
    cotask_create: str = "registry.cotask.create"
    cotask_close: str = "registry.cotask.close"
    cotask_list: str = "registry.cotask.list"
    cotask_get: str = "registry.cotask.get"


class RegistryConfig(BaseModel):
    """Registry service configuration."""

    id: str = "registry-01"
    heartbeat: HeartbeatConfig = HeartbeatConfig()
    topics: TopicsConfig = TopicsConfig()
    api: ApiConfig = ApiConfig()
    egress: EgressConfig = EgressConfig()


class AppConfig(BaseModel):
    """Top-level application configuration combining registry and MQ settings."""

    registry: RegistryConfig = RegistryConfig()
    mq: MQConfig = MQConfig()
