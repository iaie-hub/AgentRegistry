"""Token blocklist repository abstract interface (Protocol class).

Defines the contract for token revocation list persistence operations.
All method signatures use only language-native types and domain objects,
ensuring no database-engine-specific types leak into the interface.
"""

from datetime import datetime
from typing import Protocol


class TokenBlocklistRepository(Protocol):
    """令牌撤销列表仓库接口。"""

    async def add(self, jti: str, expires_at: datetime) -> None: ...

    async def exists(self, jti: str) -> bool: ...

    async def cleanup_expired(self) -> int: ...
