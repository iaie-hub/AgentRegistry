"""Authentication domain exceptions.

Each exception carries an error_code, http_status, and human-readable message
matching the design error code table.
"""


class AuthError(Exception):
    """Base class for authentication-related domain exceptions."""

    error_code: str = "AUTH_ERROR"
    http_status: int = 500
    message: str = "An authentication error occurred"

    def __init__(self, message: str | None = None):
        if message is not None:
            self.message = message
        super().__init__(self.message)


class InvalidCredentials(AuthError):
    """Username or password wrong (generic, does not reveal which)."""

    error_code = "INVALID_CREDENTIALS"
    http_status = 401
    message = "Invalid username or password"


class TokenExpired(AuthError):
    """JWT has expired."""

    error_code = "TOKEN_EXPIRED"
    http_status = 401
    message = "Token has expired"


class TokenRevoked(AuthError):
    """JWT has been revoked."""

    error_code = "TOKEN_REVOKED"
    http_status = 401
    message = "Token has been revoked"


class TokenInvalid(AuthError):
    """JWT signature invalid or malformed."""

    error_code = "TOKEN_INVALID"
    http_status = 401
    message = "Token is invalid or malformed"


class AccountPending(AuthError):
    """Account is pending admin approval."""

    error_code = "ACCOUNT_PENDING"
    http_status = 403
    message = "Your account is pending admin approval"


class AccountRejected(AuthError):
    """Account registration has been rejected."""

    error_code = "ACCOUNT_REJECTED"
    http_status = 403
    message = "Your registration has been rejected, please contact an administrator"


class AccountSuspended(AuthError):
    """Account has been suspended."""

    error_code = "ACCOUNT_SUSPENDED"
    http_status = 403
    message = "Your account has been suspended, please contact an administrator"


class AccountLocked(AuthError):
    """Account temporarily locked due to too many failed login attempts."""

    error_code = "ACCOUNT_LOCKED"
    http_status = 423
    message = "Account temporarily locked due to too many failed login attempts"


class InsecureConnection(AuthError):
    """Production environment requires HTTPS."""

    error_code = "INSECURE_CONNECTION"
    http_status = 400
    message = "Secure connection (HTTPS) is required in production"
