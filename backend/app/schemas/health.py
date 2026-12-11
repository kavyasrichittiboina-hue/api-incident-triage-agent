"""Pydantic schemas for application health checks."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health check response schema.

    Database status is explicitly reported as 'not_checked' unless a live check
    was actually executed, preventing false claims about PostgreSQL availability.
    """

    status: Literal["ok"]
    service: str
    environment: str
    database: Literal["not_checked", "ok", "unavailable"]
