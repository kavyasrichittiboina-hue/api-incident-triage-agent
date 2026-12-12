"""Shared builder for the demo target API. Bugs here are deliberate and deterministic."""

import asyncio
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class UserIn(BaseModel):
    name: str
    email: str
    nickname: str | None = None


def _resp(description: str, schema: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"description": description}
    if schema:
        out["content"] = {"application/json": {"schema": schema}}
    return out


SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {"title": "Demo Orders and Users API", "version": "1.0.0"},
    "paths": {
        "/api/healthy": {
            "get": {
                "summary": "Health check",
                "responses": {
                    "200": _resp(
                        "OK",
                        {"type": "object", "required": ["status"],
                         "properties": {"status": {"type": "string"}}},
                    )
                },
            }
        },
        "/api/users": {
            "post": {
                "summary": "Create a user",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {
                        "type": "object",
                        "required": ["name", "email"],
                        "properties": {
                            "name": {"type": "string"},
                            "email": {"type": "string"},
                            "nickname": {"type": "string", "nullable": True},
                        },
                    }}},
                },
                "responses": {
                    "201": _resp(
                        "User created",
                        {"type": "object", "required": ["id", "name", "email"],
                         "properties": {"id": {"type": "integer"},
                                        "name": {"type": "string"},
                                        "email": {"type": "string"}}},
                    ),
                    "422": _resp("Validation error"),
                },
            }
        },
        "/api/orders/{id}": {
            "get": {
                "summary": "Get an order",
                "parameters": [{"name": "id", "in": "path", "required": True,
                                "schema": {"type": "integer"}}],
                "responses": {
                    "200": _resp(
                        "The order",
                        {"type": "object",
                         "required": ["id", "status", "total", "currency"],
                         "properties": {"id": {"type": "integer"},
                                        "status": {"type": "string"},
                                        "total": {"type": "number"},
                                        "currency": {"type": "string"}}},
                    )
                },
            }
        },
        "/api/slow": {
            "get": {
                "summary": "Slow endpoint",
                "responses": {"200": _resp("Done")},
            }
        },
        "/api/teapot": {
            "get": {
                "summary": "Teapot endpoint",
                "responses": {"200": _resp("OK")},
            }
        },
    },
}


def build_app(with_spec: bool) -> FastAPI:
    extra: dict[str, Any] = (
        {} if with_spec else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    )
    app = FastAPI(title="Demo Orders and Users API", version="1.0.0", **extra)
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )
    if with_spec:
        app.openapi = lambda: SPEC  # type: ignore[method-assign]

    @app.get("/api/healthy")
    async def healthy() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/users", status_code=201)
    async def create_user(user: UserIn) -> Any:
        if user.nickname is not None:
            # DELIBERATE BUG: valid input with a nickname crashes.
            return JSONResponse(
                status_code=500,
                content={"error": "internal_error",
                         "detail": "NoneType has no attribute 'strip'"},
            )
        return {"id": 1, "name": user.name, "email": user.email}

    @app.get("/api/orders/{order_id}")
    async def get_order(order_id: int) -> dict[str, Any]:
        # DELIBERATE BUG: spec requires "currency", response omits it.
        return {"id": order_id, "status": "shipped", "total": 42.5}

    @app.get("/api/slow")
    async def slow() -> dict[str, str]:
        await asyncio.sleep(15)
        return {"status": "done"}

    @app.get("/api/teapot")
    async def teapot() -> JSONResponse:
        # DELIBERATE BUG: 418 is not documented in the spec.
        return JSONResponse(status_code=418, content={"error": "teapot"})

    return app
