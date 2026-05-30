"""Audit log repository abstract interface (Protocol class).

Defines the contract for audit log persistence operations.
All method signatures use only language-native types and domain objects,
ensuring no database-engine-specific types leak into the interface.
"""

from typing import Protocol

from agent_registry.audit.models import AuditEntry


class AuditLogRepository(Protocol):
    """审计日志仓库接口。"""

    async def append(self, entry: AuditEntry) -> None: ...

    async def list_by_user(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[AuditEntry], int]: ...
