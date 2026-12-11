"""Per-investigation capability-token access control utilities."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Header, HTTPException, status


def generate_capability_token(num_bytes: int = 32) -> str:
    """Generate a cryptographically secure random capability token.

    Returns the raw URL-safe token once; callers must store only `hash_capability_token(token)`
    and never persist or log the raw token.
    """
    if num_bytes < 16:
        raise ValueError("num_bytes must be at least 16 (128 bits of entropy).")
    return secrets.token_urlsafe(num_bytes)


def hash_capability_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a non-empty capability token."""
    cleaned = raw_token.strip()
    if not cleaned:
        raise ValueError("Capability token cannot be empty.")
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def verify_capability_token(raw_token: str, expected_hash: str) -> bool:
    """Verify a raw capability token against a stored SHA-256 hex digest in constant time."""
    if not raw_token or not expected_hash:
        return False
    try:
        candidate_hash = hash_capability_token(raw_token)
    except ValueError:
        return False
    return hmac.compare_digest(candidate_hash, expected_hash.strip().lower())


def extract_investigation_token(
    x_investigation_token: str | None = Header(default=None, alias="X-Investigation-Token"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    """Reusable FastAPI dependency extracting a capability token from request headers.

    Accepts `X-Investigation-Token: <token>` or `Authorization: Bearer <token>`.
    Raises HTTP 401 without echoing token values if missing or malformed.
    """
    if x_investigation_token and x_investigation_token.strip():
        return x_investigation_token.strip()

    if authorization:
        scheme, _, credentials = authorization.strip().partition(" ")
        if scheme.lower() == "bearer" and credentials.strip():
            return credentials.strip()

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid investigation access token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
