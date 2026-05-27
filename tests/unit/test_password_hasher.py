"""Unit tests for the Password_Hasher module."""

import pytest

from agent_registry.auth.password import hash_password, validate_password, verify_password


class TestHashPassword:
    """Tests for hash_password function."""

    def test_returns_bcrypt_hash(self):
        hashed = hash_password("validpass123")
        # bcrypt hashes start with $2b$ (or $2a$/$2y$ depending on variant)
        assert hashed.startswith("$2b$") or hashed.startswith("$2a$")

    def test_cost_factor_at_least_12(self):
        hashed = hash_password("validpass123")
        # bcrypt format: $2b$<cost>$<salt+hash>
        parts = hashed.split("$")
        cost = int(parts[2])
        assert cost >= 12

    def test_different_passwords_produce_different_hashes(self):
        h1 = hash_password("password_one")
        h2 = hash_password("password_two")
        assert h1 != h2

    def test_same_password_produces_different_hashes(self):
        # bcrypt uses random salt, so same input -> different output
        h1 = hash_password("samepassword")
        h2 = hash_password("samepassword")
        assert h1 != h2


class TestVerifyPassword:
    """Tests for verify_password function."""

    def test_correct_password_verifies(self):
        plain = "my_secure_password"
        hashed = hash_password(plain)
        assert verify_password(plain, hashed) is True

    def test_wrong_password_fails(self):
        hashed = hash_password("correct_password")
        assert verify_password("wrong_password", hashed) is False

    def test_empty_password_against_hash_fails(self):
        hashed = hash_password("notempty")
        assert verify_password("", hashed) is False


class TestValidatePassword:
    """Tests for validate_password function."""

    def test_too_short(self):
        assert validate_password("1234567") is False  # 7 chars

    def test_minimum_length_accepted(self):
        assert validate_password("12345678") is True  # 8 chars

    def test_maximum_length_accepted(self):
        assert validate_password("a" * 32) is True  # 32 chars

    def test_too_long(self):
        assert validate_password("a" * 129) is False  # 129 chars

    def test_empty_string_rejected(self):
        assert validate_password("") is False

    def test_single_char_rejected(self):
        assert validate_password("x") is False

    def test_normal_password_accepted(self):
        assert validate_password("MyP@ssw0rd!") is True
