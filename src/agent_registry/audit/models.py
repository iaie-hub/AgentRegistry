"""Audit log domain models.

Defines the AuditEntry model for recording security-relevant events
such as login attempts, user management actions, and account status changes.
"""

from datetime import UTC, datetime
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class AuditEntry(BaseModel):
    """A single audit log record for a security-relevant event."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    actor_user_id: str
    target_user_id: Optional[str] = None
    action_type: str
    action_detail: Optional[str] = None
    source_ip: Optional[str] = None
