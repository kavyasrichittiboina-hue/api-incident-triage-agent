"""Tests for per-investigation capability-token generation, hashing, and verification."""

from __future__ import annotations

import uuid

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.security.access_control import (
    extract_investigation_token,
    generate_capability_token,
    hash_capability_token,
    verify_capability_token,
)


def test_capability_token_generation_and_hash_verification() -> None:
    token_a = generate_capability_token()
    token_b = generate_capability_token()

    assert token_a != token_b
    assert len(token_a) >= 32

    token_hash = hash_capability_token(token_a)
    assert len(token_hash) == 64
    assert token_hash != token_a

    assert verify_capability_token(token_a, token_hash) is True
    assert verify_capability_token(token_b, token_hash) is False
    assert verify_capability_token("", token_hash) is False


def test_extract_investigation_token_dependency_enforces_token() -> None:
    demo_app = FastAPI()
    stored_token = generate_capability_token()
    stored_hash = hash_capability_token(stored_token)
    investigation_id = uuid.uuid4()

    @demo_app.get("/demo/{item_id}")
    def read_demo(
        item_id: uuid.UUID,
        token: str = Depends(extract_investigation_token),
    ) -> dict[str, bool]:
        authorized = item_id == investigation_id and verify_capability_token(token, stored_hash)
        return {"authorized": authorized}

    client = TestClient(demo_app)

    # Accessing by UUID alone without capability token fails with 401.
    missing = client.get(f"/demo/{investigation_id}")
    assert missing.status_code == 401

    # Valid X-Investigation-Token succeeds.
    ok_header = client.get(
        f"/demo/{investigation_id}",
        headers={"X-Investigation-Token": stored_token},
    )
    assert ok_header.status_code == 200
    assert ok_header.json() == {"authorized": True}

    # Valid Bearer token succeeds.
    ok_bearer = client.get(
        f"/demo/{investigation_id}",
        headers={"Authorization": f"Bearer {stored_token}"},
    )
    assert ok_bearer.status_code == 200
    assert ok_bearer.json() == {"authorized": True}

    # Wrong token does not authorize.
    wrong = client.get(
        f"/demo/{investigation_id}",
        headers={"X-Investigation-Token": "wrong-token"},
    )
    assert wrong.status_code == 200
    assert wrong.json() == {"authorized": False}
