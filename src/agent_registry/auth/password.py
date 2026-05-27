"""Password_Hasher module.

Provides bcrypt-based password hashing and verification, plus password
validation logic enforcing length constraints (8–128 characters).
"""

from passlib.context import CryptContext

# bcrypt with minimum cost factor of 12
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)


def hash_password(plain: str) -> str:
    """Hash a plaintext password using bcrypt with cost factor >= 12.

    Args:
        plain: The plaintext password to hash.

    Returns:
        The bcrypt hash string.
    """
    return _pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash.

    Args:
        plain: The plaintext password to check.
        hashed: The stored bcrypt hash to verify against.

    Returns:
        True if the password matches the hash, False otherwise.
    """
    return _pwd_context.verify(plain, hashed)


def validate_password(password: str) -> bool:
    """Validate password length constraints.

    A password is valid if its length is between 8 and 128 characters inclusive.

    Args:
        password: The password string to validate.

    Returns:
        True if 8 <= len(password) <= 128, False otherwise.
    """
    return 8 <= len(password) <= 128
