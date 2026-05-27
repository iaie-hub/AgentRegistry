"""Auth_Service module.

Provides authentication business logic including login, registration,
system initialization, and logout. Uses dependency injection for
repositories and follows the design's security requirements:
- Generic error messages to prevent user enumeration
- Account lockout after 5 failed attempts in 15 minutes
- Approval and account status checks before issuing tokens
- Audit logging for all security-relevant events
"""

from datetime import UTC, datetime, timedelta

from agent_registry.audit.models import AuditEntry
from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
from agent_registry.auth.exceptions import (
    AccountLocked,
    AccountPending,
    AccountRejected,
    AccountSuspended,
    InvalidCredentials,
)
from agent_registry.auth.models import TokenClaims
from agent_registry.auth.password import hash_password, validate_password, verify_password
from agent_registry.auth.sqlite_active_token import SqliteActiveTokenRepository
from agent_registry.auth.token import create_token, decode_token
from agent_registry.user.exceptions import (
    InitAlreadyDone,
    PasswordMismatch,
    PasswordPolicyViolation,
    UsernameTaken,
)
from agent_registry.user.models import UserCreate
from agent_registry.user.sqlite_repository import SqliteUserRepository

# Lockout configuration
_MAX_FAILED_ATTEMPTS = 5
_LOCKOUT_WINDOW_MINUTES = 15


class AuthService:
    """Authentication service handling login, registration, init, and logout.

    Accepts repositories via constructor injection for testability and
    separation of concerns.
    """

    def __init__(
        self,
        user_repository: SqliteUserRepository,
        active_token_repository: SqliteActiveTokenRepository,
        audit_repository: SqliteAuditLogRepository,
    ) -> None:
        self._user_repo = user_repository
        self._active_token_repo = active_token_repository
        self._audit_repo = audit_repository

    async def check_init_status(self) -> bool:
        """Check whether the system has been initialized (at least one user exists).

        Returns:
            True if the system is initialized (users exist), False otherwise.
        """
        count = await self._user_repo.count()
        return count > 0

    async def initialize_admin(
        self,
        password: str,
        confirm_password: str,
        source_ip: str | None = None,
    ) -> None:
        """Initialize the system by creating the first admin account.

        Args:
            password: The admin password (8-32 characters).
            confirm_password: Must match password.
            source_ip: Optional source IP for audit logging.

        Raises:
            InitAlreadyDone: If users already exist in the system.
            PasswordPolicyViolation: If password doesn't meet length requirements.
            PasswordMismatch: If password and confirm_password don't match.
        """
        # Check if system is already initialized
        if await self.check_init_status():
            raise InitAlreadyDone()

        # Validate password
        if not validate_password(password):
            raise PasswordPolicyViolation()

        if password != confirm_password:
            raise PasswordMismatch()

        # Create admin user with approval_status=approved
        hashed = hash_password(password)
        user_create = UserCreate(
            username="admin",
            password_hash=hashed,
            role="admin",
            approval_status="approved",
            account_status="active",
        )
        user = await self._user_repo.create(user_create)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=user.id,
                target_user_id=user.id,
                action_type="user_created",
                action_detail="System initialization: admin account created",
                source_ip=source_ip,
            )
        )

    async def login(
        self,
        username: str,
        password: str,
        source_ip: str | None = None,
    ) -> str:
        """Authenticate a user and issue a JWT token.

        Flow:
        1. Validate inputs are non-empty
        2. Check account lockout (5 failures in 15 min)
        3. Get user by username
        4. Verify password
        5. Check approval_status
        6. Check account_status
        7. Issue JWT
        8. Record audit log

        Args:
            username: The username to authenticate.
            password: The plaintext password.
            source_ip: Optional source IP for audit logging.

        Returns:
            A signed JWT token string.

        Raises:
            InvalidCredentials: If username or password is empty, user not found,
                or password doesn't match (same error for all to prevent enumeration).
            AccountLocked: If too many failed attempts in the lockout window.
            AccountPending: If user's approval_status is 'pending'.
            AccountRejected: If user's approval_status is 'rejected'.
            AccountSuspended: If user's account_status is 'suspended'.
        """
        # Validate inputs non-empty
        if not username or not password:
            raise InvalidCredentials()

        # Check account lockout
        failed_count = await self._user_repo.get_failed_attempts_count(
            username, _LOCKOUT_WINDOW_MINUTES
        )
        if failed_count >= _MAX_FAILED_ATTEMPTS:
            # Record audit log for locked attempt
            await self._audit_repo.append(
                AuditEntry(
                    actor_user_id="unknown",
                    target_user_id=None,
                    action_type="account_locked",
                    action_detail=f"Login attempt on locked account: {username}",
                    source_ip=source_ip,
                )
            )
            raise AccountLocked()

        # Get user by username
        user = await self._user_repo.get_by_username(username)

        if user is None:
            # User not found — record failed attempt and raise generic error
            await self._user_repo.record_login_attempt(username, success=False)
            await self._audit_repo.append(
                AuditEntry(
                    actor_user_id="unknown",
                    target_user_id=None,
                    action_type="login_failed",
                    action_detail=f"User not found: {username}",
                    source_ip=source_ip,
                )
            )
            raise InvalidCredentials()

        # Verify password
        if not verify_password(password, user.password_hash):
            # Password mismatch — record failed attempt and raise same generic error
            await self._user_repo.record_login_attempt(username, success=False)
            await self._audit_repo.append(
                AuditEntry(
                    actor_user_id=user.id,
                    target_user_id=user.id,
                    action_type="login_failed",
                    action_detail="Invalid password",
                    source_ip=source_ip,
                )
            )
            raise InvalidCredentials()

        # Check approval_status
        if user.approval_status == "pending":
            # Record the attempt as failed (credentials were correct but access denied)
            await self._user_repo.record_login_attempt(username, success=False)
            raise AccountPending()

        if user.approval_status == "rejected":
            await self._user_repo.record_login_attempt(username, success=False)
            raise AccountRejected()

        # Check account_status
        if user.account_status == "suspended":
            await self._user_repo.record_login_attempt(username, success=False)
            raise AccountSuspended()

        # All checks passed — record successful attempt
        await self._user_repo.record_login_attempt(username, success=True)

        # Issue JWT and register active token
        token = create_token(user)
        claims = decode_token(token)
        await self._active_token_repo.add_token(claims.jti, user.id, source_ip)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=user.id,
                target_user_id=user.id,
                action_type="login_success",
                action_detail=None,
                source_ip=source_ip,
            )
        )

        return token

    async def register(
        self,
        username: str,
        password: str,
        confirm_password: str,
        source_ip: str | None = None,
    ) -> None:
        """Register a new user account (self-service).

        Creates a user with role=viewer, approval_status=pending,
        account_status=active. The user cannot login until an admin
        approves their account.

        Args:
            username: Desired username (1-64 characters).
            password: Password (8-32 characters).
            confirm_password: Must match password.
            source_ip: Optional source IP for audit logging.

        Raises:
            PasswordPolicyViolation: If password doesn't meet length requirements.
            PasswordMismatch: If password and confirm_password don't match.
            UsernameTaken: If the username already exists.
        """
        # Validate username length
        if not username or len(username) > 64:
            raise PasswordPolicyViolation(
                "Username must be between 1 and 64 characters"
            )

        # Validate password
        if not validate_password(password):
            raise PasswordPolicyViolation()

        # Validate confirm match
        if password != confirm_password:
            raise PasswordMismatch()

        # Create user with pending approval
        hashed = hash_password(password)
        user_create = UserCreate(
            username=username,
            password_hash=hashed,
            role="viewer",
            approval_status="pending",
            account_status="active",
        )

        # This may raise UsernameTaken from the repository
        user = await self._user_repo.create(user_create)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=user.id,
                target_user_id=user.id,
                action_type="user_created",
                action_detail="Self-registration (pending approval)",
                source_ip=source_ip,
            )
        )

    async def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
        confirm_new_password: str,
        source_ip: str | None = None,
    ) -> None:
        """Change the current user's password.

        Verifies the current password, validates the new password,
        hashes it, updates the user record, and increments token_version
        to invalidate all existing tokens.

        Args:
            user_id: The ID of the user changing their password.
            current_password: The user's current password for verification.
            new_password: The new password (8-32 characters).
            confirm_new_password: Must match new_password.
            source_ip: Optional source IP for audit logging.

        Raises:
            CurrentPasswordWrong: If current_password doesn't match stored hash.
            PasswordPolicyViolation: If new_password doesn't meet length requirements.
            PasswordMismatch: If new_password and confirm_new_password don't match.
        """
        from agent_registry.user.exceptions import CurrentPasswordWrong

        # Get user by ID
        user = await self._user_repo.get_by_id(user_id)
        if user is None:
            raise CurrentPasswordWrong()

        # Verify current password
        if not verify_password(current_password, user.password_hash):
            raise CurrentPasswordWrong()

        # Validate new password length (8-32)
        if not validate_password(new_password):
            raise PasswordPolicyViolation()

        # Check new_password == confirm_new_password
        if new_password != confirm_new_password:
            raise PasswordMismatch()

        # Hash new password and update user record
        new_hash = hash_password(new_password)
        from agent_registry.user.models import UserUpdate

        update_data = UserUpdate(password_hash=new_hash)
        await self._user_repo.update(user_id, update_data)

        # Increment token_version to invalidate all existing tokens
        await self._user_repo.increment_token_version(user_id)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=user_id,
                target_user_id=user_id,
                action_type="password_changed",
                action_detail="User changed their own password",
                source_ip=source_ip,
            )
        )

    async def logout(
        self,
        token_claims: TokenClaims,
        source_ip: str | None = None,
    ) -> None:
        """Logout by adding the current token's jti to the blocklist.

        Args:
            token_claims: The decoded claims from the current JWT.
            source_ip: Optional source IP for audit logging.
        """
        # Remove token from active tokens
        await self._active_token_repo.remove_token(token_claims.jti)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=token_claims.sub,
                target_user_id=token_claims.sub,
                action_type="logout",
                action_detail=None,
                source_ip=source_ip,
            )
        )
