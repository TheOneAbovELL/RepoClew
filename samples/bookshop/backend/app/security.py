"""Passwords and sign-in tokens."""

import hashlib
import hmac
import secrets

ITERATIONS = 200_000
_tokens = {}


def hash_password(password: str) -> str:
    """Turn a password into a salted hash that is safe to store."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS)
    return f"{salt}:{digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Check a password against a stored hash."""
    salt, expected = stored.split(":")
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS)
    return hmac.compare_digest(digest.hex(), expected)


def issue_token(customer_id: int) -> str:
    """Create a random token that identifies a signed-in customer."""
    token = secrets.token_urlsafe(32)
    _tokens[token] = customer_id
    return token


def customer_for_token(token: str) -> int | None:
    """Find which customer a token belongs to, if any."""
    return _tokens.get(token)
