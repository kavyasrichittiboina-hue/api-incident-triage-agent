"""Offline tests for the OpenAPI inspection tool and contract comparison."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx

from app.security.method_policy import SafeHttpMethodPolicy
from app.security.url_validation import DestinationValidator
from app.tools.http_probe import HttpProbeTool
from app.tools.openapi_inspector import (
    OpenApiInspection,
    OpenApiInspectionTool,
    compare_response,
    inspect_spec,
)

SPEC_URL = "https://api.example.com/openapi.json"
HOSTS = {"api.example.com": "93.184.216.34", "private.example.com": "10.0.0.5"}


def _json_response(schema: Any) -> dict[str, Any]:
    return {"description": "ok", "content": {"application/json": {"schema": schema}}}


SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Demo API", "version": "1.0.0"},
    "paths": {
        "/api/healthy": {"get": {"responses": {"200": _json_response({"type": "object"})}}},
        "/api/users": {
            "post": {
                "summary": "Create User",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/UserCreate"}}
                    },
                },
                "responses": {
                    "201": _json_response({"$ref": "#/components/schemas/UserCreated"}),
                    "422": {"description": "Validation Error"},
                },
            }
        },
        "/api/orders/{id}": {
            "get": {
                "parameters": [
                    {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}
                ],
                "responses": {"200": _json_response({"$ref": "#/components/schemas/Order"})},
            }
        },
        "/api/orders/special": {"get": {"responses": {"200": {"description": "special"}}}},
        "/api/teapot": {"get": {"responses": {"200": _json_response({"type": "object"})}}},
    },
    "components": {
        "schemas": {
            "UserCreate": {
                "type": "object",
                "required": ["name", "email"],
                "properties": {
                    "name": {"type": "string"},
                    "email": {"type": "string"},
                    "nickname": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                },
            },
            "UserCreated": {
                "type": "object",
                "required": ["id", "name", "email"],
                "properties": {
                    "id": {"type": "integer"},
                    "name": {"type": "string"},
                    "email": {"type": "string"},
                },
            },
            "Order": {
                "type": "object",
                "required": ["id", "status", "total", "currency"],
                "properties": {
                    "id": {"type": "integer"},
                    "status": {"type": "string"},
                    "total": {"type": "number"},
                    "currency": {"type": "string"},
                },
            },
        }
    },
}


def _contract(method: str, path: str) -> dict[str, Any]:
    result = inspect_spec(SPEC, spec_url=SPEC_URL, method=method, request_path=path)
    assert result.outcome == "ok", result.error
    assert result.contract is not None
    return result.contract


# ---------- contract extraction ----------


def test_contract_resolves_refs_and_path_templates() -> None:
    contract = _contract("GET", "/api/orders/7")
    assert contract["path_template"] == "/api/orders/{id}"
    schema = contract["responses"]["200"]["schema"]
    assert "$ref" not in json.dumps(schema)
    assert schema["required"] == ["id", "status", "total", "currency"]
    assert contract["parameters"][0]["name"] == "id"


def test_post_contract_has_request_body_and_documented_statuses() -> None:
    contract = _contract("POST", "/api/users")
    assert contract["request_body_schema"]["required"] == ["name", "email"]
    assert sorted(contract["responses"]) == ["201", "422"]


def test_literal_path_wins_over_template() -> None:
    contract = _contract("GET", "/api/orders/special")
    assert contract["path_template"] == "/api/orders/special"


def test_unknown_path_lists_available_paths() -> None:
    result = inspect_spec(SPEC, spec_url=SPEC_URL, method="GET", request_path="/nope")
    assert result.outcome == "endpoint_not_found"
    assert "/api/healthy" in result.available_paths


def test_undocumented_method_is_reported() -> None:
    result = inspect_spec(SPEC, spec_url=SPEC_URL, method="DELETE", request_path="/api/healthy")
    assert result.outcome == "endpoint_not_found"
    assert "GET" in (result.error or "")


def test_spec_without_paths_is_invalid() -> None:
    result = inspect_spec({"openapi": "3.0.0"}, spec_url=SPEC_URL, method="GET", request_path="/")
    assert result.outcome == "spec_invalid"


def test_circular_refs_terminate() -> None:
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "T", "version": "1"},
        "paths": {
            "/n": {
                "get": {"responses": {"200": _json_response({"$ref": "#/components/schemas/Node"})}}
            }
        },
        "components": {
            "schemas": {
                "Node": {
                    "type": "object",
                    "properties": {"child": {"$ref": "#/components/schemas/Node"}},
                }
            }
        },
    }
    result = inspect_spec(spec, spec_url=SPEC_URL, method="GET", request_path="/n")
    assert result.outcome == "ok"
    assert "_circular_ref" in json.dumps(result.contract)


def test_external_refs_are_not_followed() -> None:
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "T", "version": "1"},
        "paths": {
            "/x": {
                "get": {
                    "responses": {
                        "200": _json_response({"$ref": "https://evil.example.com/s.json"})
                    }
                }
            }
        },
    }
    result = inspect_spec(spec, spec_url=SPEC_URL, method="GET", request_path="/x")
    assert result.outcome == "ok"
    assert "_unresolved_ref" in json.dumps(result.contract)


# ---------- response comparison ----------


def test_missing_required_field_is_detected() -> None:
    result = compare_response(
        _contract("GET", "/api/orders/7"), 200, '{"id": 7, "status": "shipped", "total": 42.5}'
    )
    assert result["conforms"] is False
    assert [f["kind"] for f in result["findings"]] == ["missing_required_field"]
    assert result["findings"][0]["path"] == "$.currency"


def test_conforming_response_has_no_findings() -> None:
    body = '{"id": 7, "status": "shipped", "total": 42.5, "currency": "USD"}'
    result = compare_response(_contract("GET", "/api/orders/7"), 200, body)
    assert result["conforms"] is True
    assert result["schema_checked"] is True


def test_type_mismatch_is_detected() -> None:
    body = '{"id": "7", "status": "shipped", "total": 42.5, "currency": "USD"}'
    result = compare_response(_contract("GET", "/api/orders/7"), 200, body)
    assert [f["kind"] for f in result["findings"]] == ["type_mismatch"]
    assert result["findings"][0]["path"] == "$.id"


def test_undocumented_status_teapot() -> None:
    result = compare_response(_contract("GET", "/api/teapot"), 418, '{"error": "teapot"}')
    assert [f["kind"] for f in result["findings"]] == ["undocumented_status"]


def test_undocumented_500_for_post_users() -> None:
    result = compare_response(_contract("POST", "/api/users"), 500, '{"error": "internal_error"}')
    assert result["findings"][0]["kind"] == "undocumented_status"
    assert "201" in result["findings"][0]["detail"]


def test_status_range_and_default_are_honored() -> None:
    contract = {"responses": {"4XX": {"schema": None}}}
    assert compare_response(contract, 404, None)["conforms"] is True
    contract = {"responses": {"default": {"schema": None}}}
    assert compare_response(contract, 500, None)["conforms"] is True


def test_non_json_body_is_reported_when_schema_expected() -> None:
    result = compare_response(_contract("GET", "/api/orders/7"), 200, "<html>oops</html>")
    assert [f["kind"] for f in result["findings"]] == ["body_not_json"]


def test_truncated_body_skips_schema_check() -> None:
    result = compare_response(
        _contract("GET", "/api/orders/7"), 200, '{"id": 7, "sta', body_truncated=True
    )
    assert result["schema_checked"] is False
    assert result["findings"] == []


def test_nullable_any_of_accepts_null() -> None:
    contract = {
        "responses": {
            "200": {
                "schema": {
                    "type": "object",
                    "properties": {"nick": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
                }
            }
        }
    }
    assert compare_response(contract, 200, '{"nick": null}')["conforms"] is True
    assert compare_response(contract, 200, '{"nick": 5}')["conforms"] is False


# ---------- fetching through the safe probe ----------


def _tool(handler: Callable[[httpx.Request], httpx.Response]) -> OpenApiInspectionTool:
    validator = DestinationValidator(resolver=lambda host, port: [HOSTS[host]])
    probe = HttpProbeTool(
        validator=validator,
        method_policy=SafeHttpMethodPolicy(),
        transport=httpx.MockTransport(handler),
        retry_backoff_seconds=0.0,
    )
    return OpenApiInspectionTool(probe=probe)


def _inspect(
    tool: OpenApiInspectionTool,
    spec_url: str = SPEC_URL,
    endpoint: str = "https://api.example.com/api/orders/7",
) -> OpenApiInspection:
    return asyncio.run(tool.inspect(spec_url=spec_url, method="GET", endpoint_url=endpoint))


def test_fetch_and_inspect_success() -> None:
    result = _inspect(_tool(lambda request: httpx.Response(200, json=SPEC)))
    assert result.outcome == "ok"
    assert result.spec_title == "Demo API"
    assert result.contract is not None
    assert result.contract["path_template"] == "/api/orders/{id}"


def test_spec_404_is_spec_unavailable() -> None:
    result = _inspect(_tool(lambda request: httpx.Response(404, json={"detail": "nope"})))
    assert result.outcome == "spec_unavailable"
    assert "404" in (result.error or "")


def test_spec_not_json_is_invalid() -> None:
    result = _inspect(_tool(lambda request: httpx.Response(200, content=b"openapi: 3.0.0")))
    assert result.outcome == "spec_invalid"


def test_spec_that_is_a_json_list_is_invalid() -> None:
    result = _inspect(_tool(lambda request: httpx.Response(200, json=[1, 2, 3])))
    assert result.outcome == "spec_invalid"


def test_schema_property_named_token_survives_fetch() -> None:
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "T", "version": "1"},
        "paths": {
            "/login": {
                "get": {
                    "responses": {
                        "200": _json_response(
                            {
                                "type": "object",
                                "required": ["token"],
                                "properties": {"token": {"type": "string"}},
                            }
                        )
                    }
                }
            }
        },
    }
    tool = _tool(lambda request: httpx.Response(200, json=spec))
    result = _inspect(tool, endpoint="https://api.example.com/login")
    assert result.contract is not None
    properties = result.contract["responses"]["200"]["schema"]["properties"]
    assert properties["token"] == {"type": "string"}


def test_private_spec_host_is_blocked_without_network() -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("The network must not be touched.")

    result = _inspect(_tool(never), spec_url="https://private.example.com/openapi.json")
    assert result.outcome == "spec_unavailable"
    assert "blocked" in (result.error or "")


def test_openapi_timeout_retries_once_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("cold start")
        return httpx.Response(200, json=SPEC)

    validator = DestinationValidator(resolver=lambda host, port: [HOSTS[host]])
    probe = HttpProbeTool(
        validator=validator,
        method_policy=SafeHttpMethodPolicy(),
        transport=httpx.MockTransport(handler),
        retry_backoff_seconds=0.0,
    )
    tool = OpenApiInspectionTool(probe=probe, timeout_retries=1, retry_backoff_seconds=0.0)
    result = _inspect(tool)
    assert calls["n"] == 2
    assert result.outcome == "ok"


def test_openapi_repeated_timeout_returns_spec_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("still down")

    validator = DestinationValidator(resolver=lambda host, port: [HOSTS[host]])
    probe = HttpProbeTool(
        validator=validator,
        method_policy=SafeHttpMethodPolicy(),
        transport=httpx.MockTransport(handler),
        retry_backoff_seconds=0.0,
    )
    tool = OpenApiInspectionTool(probe=probe, timeout_retries=1, retry_backoff_seconds=0.0)
    result = _inspect(tool)
    assert result.outcome == "spec_unavailable"
    assert "timeout" in (result.error or "")


def test_prefixed_server_and_target_base_url_matches_documented_path() -> None:
    pet_spec: dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {"title": "Petstore", "version": "1.0.0"},
        "servers": [{"url": "/api/v3"}],
        "paths": {
            "/pet/findByStatus": {
                "get": {"responses": {"200": _json_response({"type": "array"})}}
            }
        },
    }
    res = inspect_spec(
        pet_spec,
        spec_url="https://petstore3.swagger.io/api/v3/openapi.json",
        method="GET",
        request_path="/api/v3/pet/findByStatus",
        target_base_url="https://petstore3.swagger.io/api/v3",
    )
    assert res.outcome == "ok"
    assert res.contract is not None
    assert res.contract["path_template"] == "/pet/findByStatus"

    # Also matches when servers is omitted and only target_base_url / spec_url carry /api/v3.
    no_servers = {k: v for k, v in pet_spec.items() if k != "servers"}
    res2 = inspect_spec(
        no_servers,
        spec_url="https://petstore3.swagger.io/openapi.json",
        method="GET",
        request_path="/api/v3/pet/findByStatus",
        target_base_url="https://petstore3.swagger.io/api/v3",
    )
    assert res2.outcome == "ok"
    assert res2.contract is not None
    assert res2.contract["path_template"] == "/pet/findByStatus"

    # Unknown path under the prefix still reports endpoint_not_found.
    missing = inspect_spec(
        pet_spec,
        spec_url="https://petstore3.swagger.io/api/v3/openapi.json",
        method="GET",
        request_path="/api/v3/pet/nonexistent",
        target_base_url="https://petstore3.swagger.io/api/v3",
    )
    assert missing.outcome == "endpoint_not_found"
