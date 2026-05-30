"""Unified in-memory cache for Active JWT Tokens and API Keys.

Provides thread-safe, high-performance in-memory cache structures with async locking
to avoid database lookups during critical request authentication workflows.
"""

import asyncio
from datetime import datetime, timezone, timedelta
from typing import Optional

import structlog

logger = structlog.get_logger("registry.auth.cache")


class AuthCache:
    """Unified in-memory cache class for system credentials.

    Maintains maps of active JTIs (JWT IDs) and active plaintext API Keys to their
    associated users for immediate lookup during HTTP requests.
    """

    def __init__(self) -> None:
        # Dictionary mapping: jti -> last_active_at (ISO string)
        self._memory_tokens: dict[str, str] = {}
        # Dictionary mapping: api_key -> user_id (string)
        self._memory_api_keys: dict[str, str] = {}
        self._lock = asyncio.Lock()

    # ─── Active Token (JWT) Management ───

    async def add_token(self, jti: str, last_active_at: str) -> None:
        """Cache a JWT token identification as active."""
        async with self._lock:
            self._memory_tokens[jti] = last_active_at
        logger.debug("token_added_to_cache", jti=jti)

    async def remove_token(self, jti: str) -> None:
        """Remove a JTI from the token cache."""
        async with self._lock:
            self._memory_tokens.pop(jti, None)
        logger.debug("token_removed_from_cache", jti=jti)

    async def validate_and_touch_token(self, jti: str, window_minutes: int = 30) -> bool:
        """Verify JTI is active and fresh under sliding window, refreshing its timestamp if valid."""
        now_dt = datetime.now(timezone.utc)
        cutoff_dt = now_dt - timedelta(minutes=window_minutes)
        cutoff = cutoff_dt.isoformat()
        now = now_dt.isoformat()

        async with self._lock:
            last_active = self._memory_tokens.get(jti)
            
            if last_active is None or last_active < cutoff:
                return False
                
            # Token is fresh, touch / update sliding window timestamp
            self._memory_tokens[jti] = now
            return True

    async def get_all_active_tokens(self) -> dict[str, str]:
        """Return a copy of the active token dictionary."""
        async with self._lock:
            return dict(self._memory_tokens)

    async def cleanup_expired_tokens(self, window_minutes: int = 30) -> list[str]:
        """Purge and return JTIs older than the sliding window."""
        cutoff_dt = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        cutoff = cutoff_dt.isoformat()
        
        expired_jtis = []
        async with self._lock:
            for jti, last_active in list(self._memory_tokens.items()):
                if last_active < cutoff:
                    expired_jtis.append(jti)
                    del self._memory_tokens[jti]
        return expired_jtis

    # ─── API Key Management ───

    async def add_api_key(self, api_key: str, user_id: str) -> None:
        """Cache an active API key mapping to user ID."""
        async with self._lock:
            self._memory_api_keys[api_key] = user_id
        logger.debug("api_key_added_to_cache", key_prefix=api_key[:12], user_id=user_id)

    async def remove_api_key(self, api_key: str) -> None:
        """Remove an API key from the cache."""
        async with self._lock:
            self._memory_api_keys.pop(api_key, None)
        logger.debug("api_key_removed_from_cache", key_prefix=api_key[:12])

    async def validate_api_key(self, api_key: str) -> Optional[str]:
        """Validate if the API Key is active in memory and return its user_id."""
        async with self._lock:
            return self._memory_api_keys.get(api_key)

    async def clear_api_keys(self) -> None:
        """Clear all keys in memory (e.g. during sync operations)."""
        async with self._lock:
            self._memory_api_keys.clear()
        logger.info("api_key_cache_cleared")
