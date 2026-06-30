"""Password_Hasher module.

Provides bcrypt-based password hashing and verification, plus password
validation logic enforcing length constraints (8–128 characters).
"""

import bcrypt


def hash_password(plain: str) -> str:
    """Hash a plaintext password using bcrypt with cost factor >= 12.

    Args:
        plain: The plaintext password to hash.

    Returns:
        The bcrypt hash string.
    """
    # bcrypt expects bytes for both password and salt.
    # Manual truncation to 72 bytes is performed for safety and backward
    # compatibility with modern bcrypt library limits.
    plain_bytes = plain.encode("utf-8")[:72]
    salt = bcrypt.gensalt(rounds=12)
    hashed_bytes = bcrypt.hashpw(plain_bytes, salt)
    return hashed_bytes.decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash.

    Args:
        plain: The plaintext password to check.
        hashed: The stored bcrypt hash to verify against.

    Returns:
        True if the password matches the hash, False otherwise.
    """
    if not plain or not hashed:
        return False
    try:
        plain_bytes = plain.encode("utf-8")[:72]
        hashed_bytes = hashed.encode("utf-8")
        return bcrypt.checkpw(plain_bytes, hashed_bytes)
    except Exception:
        return False


def validate_password(password: str) -> bool:
    """Validate password length constraints.

    A password is valid if its length is between 8 and 128 characters inclusive.

    Args:
        password: The password string to validate.

    Returns:
        True if 8 <= len(password) <= 128, False otherwise.
    """
    return 8 <= len(password) <= 128

