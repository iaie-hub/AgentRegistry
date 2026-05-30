"""User domain exceptions.

Each exception carries an error_code, http_status, and human-readable message
matching the design error code table.
"""


class UserError(Exception):
    """Base class for user-related domain exceptions."""

    error_code: str = "USER_ERROR"
    http_status: int = 500
    message: str = "A user error occurred"

    def __init__(self, message: str | None = None):
        if message is not None:
            self.message = message
        super().__init__(self.message)


class UsernameTaken(UserError):
    """Username already exists in the system."""

    error_code = "USERNAME_TAKEN"
    http_status = 409
    message = "Username is already taken"


class UserNotFound(UserError):
    """User does not exist."""

    error_code = "USER_NOT_FOUND"
    http_status = 404
    message = "User not found"


class PasswordPolicyViolation(UserError):
    """Password does not meet policy requirements."""

    error_code = "PASSWORD_POLICY_VIOLATION"
    http_status = 422
    message = "Password does not meet policy requirements"


class PasswordMismatch(UserError):
    """Confirm password does not match."""

    error_code = "PASSWORD_MISMATCH"
    http_status = 422
    message = "Password confirmation does not match"


class CurrentPasswordWrong(UserError):
    """Current password is incorrect."""

    error_code = "CURRENT_PASSWORD_WRONG"
    http_status = 422
    message = "Current password is incorrect"


class AdminDeleteDenied(UserError):
    """Admin accounts cannot be deleted."""

    error_code = "ADMIN_DELETE_DENIED"
    http_status = 409
    message = "Admin accounts cannot be deleted"


class LastAdminProtection(UserError):
    """Cannot delete or suspend the last active admin account."""

    error_code = "LAST_ADMIN_PROTECTION"
    http_status = 409
    message = "Cannot delete or suspend the last active admin account"


class SelfSuspendDenied(UserError):
    """Admin cannot suspend their own account."""

    error_code = "SELF_SUSPEND_DENIED"
    http_status = 409
    message = "Admin cannot suspend their own account"


class InitAlreadyDone(UserError):
    """System has already been initialized."""

    error_code = "INIT_ALREADY_DONE"
    http_status = 409
    message = "System has already been initialized"
