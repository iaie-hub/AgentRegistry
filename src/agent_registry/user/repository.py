"""User repository abstract interface (Protocol class).

Defines the contract for user data persistence operations.
All method signatures use only language-native types and domain objects,
ensuring no database-engine-specific types leak into the interface.
"""

from typing import Optional, Protocol

from agent_registry.user.models import User, UserCreate, UserFilter, UserUpdate


class UserRepository(Protocol):
    """用户数据仓库抽象接口。"""

    async def create(self, user: UserCreate) -> User: ...

    async def get_by_id(self, user_id: str) -> Optional[User]: ...

    async def get_by_username(self, username: str) -> Optional[User]: ...

    async def update(self, user_id: str, data: UserUpdate) -> User: ...

    async def delete(self, user_id: str) -> None: ...

    async def list(
        self,
        offset: int = 0,
        limit: int = 20,
        filter: Optional[UserFilter] = None,
    ) -> tuple[list[User], int]: ...

    async def count_by_role(self, role: str, account_status: str = "active") -> int: ...

    async def increment_token_version(self, user_id: str) -> int: ...
