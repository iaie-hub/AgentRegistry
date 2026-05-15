"""Registry message envelope model.

Defines the standardized message wrapper (RegistryEnvelope) used for all
MQ messages in the Agent Registry system.
"""

import time
import uuid
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator


class RegistryEnvelope(BaseModel):
    """Registry 消息通用信封 — wraps all MQ messages with metadata."""

    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: int = Field(default_factory=lambda: int(time.time() * 1000))
    source: str
    seq: int = Field(default=0)
    action: str
    resource_type: str
    payload: dict[str, Any]
    reply_to: Optional[str] = None

    @model_validator(mode="after")
    def _validate_non_empty_fields(self) -> "RegistryEnvelope":
        """Validate that message_id, source, action, resource_type are non-empty."""
        non_empty_fields = {
            "message_id": self.message_id,
            "source": self.source,
            "action": self.action,
            "resource_type": self.resource_type,
        }
        for field_name, value in non_empty_fields.items():
            if not value or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        return self
