"""OpenAPI inspection tool: fetch a spec safely and extract the contract for one endpoint.

The spec is fetched through HttpProbeTool, so it gets the same SSRF, size and timeout
protection as any probe. Only local '#/...' references are followed; external $refs never
trigger network requests. JSON specs only (no YAML parser, to avoid a new dependency).
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlsplit

from app.security.redaction import redact_text, redact_url
from app.tools.http_probe import OUTCOME_RESPONSE, OUTCOME_TIMEOUT, HttpProbeTool, ProbeRequest

OUTCOME_OK = "ok"
OUTCOME_SPEC_UNAVAILABLE = "spec_unavailable"
OUTCOME_SPEC_INVALID = "spec_invalid"
OUTCOME_ENDPOINT_NOT_FOUND = "endpoint_not_found"

_HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})
_MAX_REF_DEPTH = 12
_RESOLVE_NODE_BUDGET = 20000
_MAX_LISTED_PATHS = 50
_MAX_PARAMETERS = 30
_MAX_VALIDATION_DEPTH = 10
_MAX_ARRAY_ITEMS = 20
_MAX_FINDINGS = 25
_MISSING = object()


@dataclass(slots=True)
class EndpointContract:
    """What the spec says one operation should accept and return."""

    method: str
    path_template: str
    summary: str | None
    parameters: list[dict[str, Any]]
    request_body_schema: Any
    responses: dict[str, dict[str, Any]]


@dataclass(slots=True)
class OpenApiInspection:
    """Outcome of an inspection. Always JSON-serializable and safe to persist."""

    outcome: str
    spec_url: str
    spec_title: str | None = None
    spec_version: str | None = None
    contract: dict[str, Any] | None = None
    available_paths: list[str] = field(default_factory=list)
    error: str | None = None

    def to_evidence(self) -> dict[str, Any]:
        return asdict(self)


def _short(value: Any, limit: int = 200) -> str | None:
    return redact_text(value)[:limit] if isinstance(value, str) else None


class _Resolver:
    """Resolves local $refs with depth, cycle and node-count limits."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self._spec = spec
        self._budget = _RESOLVE_NODE_BUDGET

    def resolve(self, node: Any, depth: int = 0, seen: frozenset[str] = frozenset()) -> Any:
        self._budget -= 1
        if self._budget < 0 or depth > _MAX_REF_DEPTH:
            return {"_truncated": True}
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                if not ref.startswith("#/"):
                    return {"_unresolved_ref": redact_text(ref)[:200]}
                if ref in seen:
                    return {"_circular_ref": ref}
                target = self._lookup(ref)
                if target is None:
                    return {"_unresolved_ref": ref}
                return self.resolve(target, depth + 1, seen | {ref})
            return {key: self.resolve(val, depth + 1, seen) for key, val in node.items()}
        if isinstance(node, list):
            return [self.resolve(item, depth + 1, seen) for item in node]
        return node

    def _lookup(self, ref: str) -> Any:
        current: Any = self._spec
        for raw_part in ref[2:].split("/"):
            part = raw_part.replace("~1", "/").replace("~0", "~")
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current


def _normalize_path(path: str) -> str:
    clean = "/" + path.strip().lstrip("/")
    if len(clean) > 1:
        clean = clean.rstrip("/")
    return clean or "/"


def _spec_prefixes(
    spec: dict[str, Any], *, spec_url: str, target_base_url: str | None = None
) -> list[str]:
    """Collect normalized base path prefixes from target URL, OpenAPI servers, and spec URL."""
    prefixes: list[str] = []

    def add_prefix(raw_url: Any) -> None:
        if not isinstance(raw_url, str) or not raw_url.strip():
            return
        raw = raw_url.strip()
        if "{" in raw or "}" in raw:
            return
        parsed_path = urlsplit(raw).path.strip()
        if not parsed_path or parsed_path == "/":
            return
        norm = _normalize_path(parsed_path)
        if norm != "/" and norm not in prefixes:
            prefixes.append(norm)

    if target_base_url:
        add_prefix(target_base_url)

    servers = spec.get("servers")
    if isinstance(servers, list):
        for server in servers:
            if isinstance(server, dict):
                add_prefix(server.get("url"))

    add_prefix(spec.get("basePath"))  # Swagger 2.0

    spec_path = _normalize_path(urlsplit(spec_url).path or "/")
    if "/" in spec_path[1:]:
        parent = spec_path.rsplit("/", 1)[0]
        if parent and parent != "/":
            add_prefix(parent)

    return sorted(prefixes, key=len, reverse=True)


def _candidate_paths(
    request_path: str,
    *,
    prefixes: list[str],
) -> list[str]:
    norm = _normalize_path(request_path)
    candidates: list[str] = [norm]
    for prefix in prefixes:
        if norm == prefix:
            stripped = "/"
        elif norm.startswith(prefix + "/"):
            stripped = norm[len(prefix) :] or "/"
        else:
            continue
        if stripped not in candidates:
            candidates.append(stripped)
    for prefix in prefixes:
        prefixed = f"{prefix}{'' if norm == '/' else norm}"
        if prefixed not in candidates:
            candidates.append(prefixed)
    return candidates


def _match_path(paths: dict[str, Any], request_path: str) -> str | None:
    """Prefer an exact path; otherwise the template with the fewest parameters."""
    norm_request = _normalize_path(request_path)
    if request_path in paths:
        return request_path
    normalized_keys: dict[str, str] = {}
    for raw_key in paths:
        norm_key = _normalize_path(str(raw_key))
        normalized_keys.setdefault(norm_key, str(raw_key))
    if norm_request in normalized_keys:
        return normalized_keys[norm_request]
    if norm_request == "/":
        return None
    request_parts = norm_request.strip("/").split("/")
    best: str | None = None
    best_params = 0
    for template in paths:
        norm_template = _normalize_path(str(template))
        if norm_template == "/":
            continue
        parts = norm_template.strip("/").split("/")
        if len(parts) != len(request_parts):
            continue
        params = 0
        matched = True
        for template_part, request_part in zip(parts, request_parts, strict=True):
            if template_part.startswith("{") and template_part.endswith("}"):
                params += 1
            elif template_part != request_part:
                matched = False
                break
        if matched and (best is None or params < best_params):
            best, best_params = str(template), params
    return best


def _json_schema(content: Any) -> Any:
    """Pick the JSON media type's schema (or the first media type's) from a content map."""
    if not isinstance(content, dict) or not content:
        return None
    chosen = next((media for name, media in content.items() if "json" in str(name).lower()), None)
    if chosen is None:
        chosen = next(iter(content.values()))
    return chosen.get("schema") if isinstance(chosen, dict) else None


def _collect_parameters(
    resolver: _Resolver, path_item: dict[str, Any], operation: dict[str, Any]
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    for source in (path_item.get("parameters"), operation.get("parameters")):
        if not isinstance(source, list):
            continue
        for raw in source[:_MAX_PARAMETERS]:
            param = resolver.resolve(raw)
            if isinstance(param, dict) and isinstance(param.get("name"), str):
                collected.append(
                    {
                        "name": redact_text(param["name"])[:100],
                        "in": param.get("in"),
                        "required": bool(param.get("required", False)),
                        "schema": param.get("schema"),
                    }
                )
    return collected[:_MAX_PARAMETERS]


def inspect_spec(
    spec: dict[str, Any],
    *,
    spec_url: str,
    method: str,
    request_path: str,
    target_base_url: str | None = None,
) -> OpenApiInspection:
    """Extract the contract for `method request_path` from an already-parsed spec."""
    raw_info = spec.get("info")
    info: dict[str, Any] = raw_info if isinstance(raw_info, dict) else {}
    inspection = OpenApiInspection(
        outcome=OUTCOME_ENDPOINT_NOT_FOUND,
        spec_url=redact_url(spec_url),
        spec_title=_short(info.get("title")),
        spec_version=_short(spec.get("openapi") or spec.get("swagger"), 40),
    )
    paths = spec.get("paths")
    if not isinstance(paths, dict) or not paths:
        inspection.outcome = OUTCOME_SPEC_INVALID
        inspection.error = "Spec has no 'paths' object."
        return inspection

    inspection.available_paths = sorted(str(p) for p in paths)[:_MAX_LISTED_PATHS]
    prefixes = _spec_prefixes(spec, spec_url=spec_url, target_base_url=target_base_url)
    template: str | None = None
    for candidate in _candidate_paths(request_path, prefixes=prefixes):
        template = _match_path(paths, candidate)
        if template is not None:
            break
    if template is None:
        inspection.error = redact_text(f"No documented path matches {request_path!r}.")
        return inspection

    path_item = paths[template]
    if not isinstance(path_item, dict):
        inspection.outcome = OUTCOME_SPEC_INVALID
        inspection.error = f"Path item for {template!r} is not an object."
        return inspection

    operation = path_item.get(method.lower())
    if not isinstance(operation, dict):
        documented = sorted(m.upper() for m in path_item if str(m).lower() in _HTTP_METHODS)
        inspection.error = (
            f"Path {template!r} documents no {method.upper()} operation "
            f"(documented: {', '.join(documented) or 'none'})."
        )
        return inspection

    resolver = _Resolver(spec)
    responses: dict[str, dict[str, Any]] = {}
    raw_responses = operation.get("responses")
    if isinstance(raw_responses, dict):
        for status, raw_response in raw_responses.items():
            response = resolver.resolve(raw_response)
            if not isinstance(response, dict):
                continue
            schema = _json_schema(response.get("content"))
            if schema is None and "schema" in response:  # Swagger 2.0 style
                schema = response["schema"]
            responses[str(status)] = {
                "description": _short(response.get("description")),
                "schema": schema,
            }

    request_body = resolver.resolve(operation.get("requestBody"))
    body_schema = (
        _json_schema(request_body.get("content")) if isinstance(request_body, dict) else None
    )

    contract = EndpointContract(
        method=method.upper(),
        path_template=template,
        summary=_short(operation.get("summary")),
        parameters=_collect_parameters(resolver, path_item, operation),
        request_body_schema=body_schema,
        responses=responses,
    )
    inspection.contract = asdict(contract)
    inspection.outcome = OUTCOME_OK
    return inspection


class OpenApiInspectionTool:
    """Fetches an OpenAPI spec through the safe probe tool and extracts an endpoint contract."""

    def __init__(
        self,
        *,
        probe: HttpProbeTool,
        max_spec_bytes: int = 2097152,
        timeout_retries: int = 1,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self._probe = probe
        self._max_spec_bytes = max_spec_bytes
        self._timeout_retries = max(0, timeout_retries)
        self._retry_backoff_seconds = max(0.0, retry_backoff_seconds)

    async def inspect(
        self,
        *,
        spec_url: str,
        method: str,
        endpoint_url: str,
        target_base_url: str | None = None,
    ) -> OpenApiInspection:
        safe_url = redact_url(spec_url)
        # redact_body=False keeps schema property names such as "token" intact. The raw spec
        # is never persisted; only the extracted, redacted contract is returned.
        request = ProbeRequest(
            method="GET",
            url=spec_url,
            headers={"Accept": "application/json"},
            requested_by_llm=False,
            redact_body=False,
        )
        probe = await self._probe.run(request)
        for attempt in range(self._timeout_retries):
            if probe.outcome != OUTCOME_TIMEOUT:
                break
            if self._retry_backoff_seconds > 0:
                await asyncio.sleep(self._retry_backoff_seconds * (attempt + 1))
            probe = await self._probe.run(request)
        if probe.outcome != OUTCOME_RESPONSE:
            return OpenApiInspection(
                outcome=OUTCOME_SPEC_UNAVAILABLE,
                spec_url=safe_url,
                error=f"Spec fetch failed ({probe.outcome}): {probe.error}",
            )
        if probe.status_code != 200:
            return OpenApiInspection(
                outcome=OUTCOME_SPEC_UNAVAILABLE,
                spec_url=safe_url,
                error=f"Spec URL returned HTTP {probe.status_code}.",
            )
        text = probe.body_text or ""
        if probe.body_truncated or len(text.encode("utf-8")) > self._max_spec_bytes:
            return OpenApiInspection(
                outcome=OUTCOME_SPEC_INVALID,
                spec_url=safe_url,
                error="Spec exceeds the size limit.",
            )
        try:
            spec = json.loads(text)
        except (ValueError, RecursionError):
            spec = None
        if not isinstance(spec, dict):
            return OpenApiInspection(
                outcome=OUTCOME_SPEC_INVALID,
                spec_url=safe_url,
                error="Spec is not a valid JSON object (YAML specs are not supported).",
            )
        try:
            request_path = urlsplit(endpoint_url).path or "/"
        except ValueError:
            return OpenApiInspection(
                outcome=OUTCOME_ENDPOINT_NOT_FOUND,
                spec_url=safe_url,
                error="Endpoint URL is malformed.",
            )
        return inspect_spec(
            spec,
            spec_url=spec_url,
            method=method,
            request_path=request_path,
            target_base_url=target_base_url,
        )


def _finding(kind: str, detail: str, path: str) -> dict[str, str]:
    return {"kind": kind, "detail": redact_text(detail)[:300], "path": path}


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _type_ok(value: Any, expected: Any) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "null":
        return value is None
    return True  # unknown type keyword: do not guess


def _validate(
    value: Any, schema: Any, path: str, findings: list[dict[str, str]], depth: int
) -> None:
    if depth > _MAX_VALIDATION_DEPTH or len(findings) >= _MAX_FINDINGS:
        return
    if not isinstance(schema, dict):
        return
    options = schema.get("anyOf") or schema.get("oneOf")
    if isinstance(options, list) and options:
        for option in options:
            trial: list[dict[str, str]] = []
            _validate(value, option, path, trial, depth + 1)
            if not trial:
                return
        findings.append(
            _finding(
                "schema_mismatch", f"Value at {path} matches none of the allowed schemas.", path
            )
        )
        return
    if value is None and schema.get("nullable") is True:
        return
    declared = schema.get("type")
    types = declared if isinstance(declared, list) else ([declared] if declared else [])
    if types and not any(_type_ok(value, t) for t in types):
        expected = "/".join(str(t) for t in types)
        findings.append(
            _finding(
                "type_mismatch",
                f"Expected {expected} at {path}, got {_type_name(value)}.",
                path,
            )
        )
        return
    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for name in required:
                if isinstance(name, str) and name not in value:
                    findings.append(
                        _finding(
                            "missing_required_field",
                            f"Required field '{name}' is missing at {path}.",
                            f"{path}.{name}",
                        )
                    )
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for name, sub_schema in properties.items():
                if name in value:
                    _validate(value[name], sub_schema, f"{path}.{name}", findings, depth + 1)
    elif isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, element in enumerate(value[:_MAX_ARRAY_ITEMS]):
                _validate(element, items, f"{path}[{index}]", findings, depth + 1)


def compare_response(
    contract: dict[str, Any],
    status_code: int,
    body_text: str | None,
    *,
    body_truncated: bool = False,
) -> dict[str, Any]:
    """Deterministically compare an actual response with the documented contract."""
    responses: dict[str, Any] = contract.get("responses") or {}
    documented = sorted(responses)
    key = str(status_code)
    matched: str | None = key if key in responses else None
    if matched is None:
        range_key = f"{status_code // 100}XX"
        for candidate in (range_key, range_key.lower(), "default"):
            if candidate in responses:
                matched = candidate
                break

    findings: list[dict[str, str]] = []
    schema_checked = False
    if matched is None:
        findings.append(
            _finding(
                "undocumented_status",
                f"Status {status_code} is not documented "
                f"(documented: {', '.join(documented) or 'none'}).",
                "$",
            )
        )
    else:
        schema = responses[matched].get("schema")
        if schema is not None and not body_truncated:
            schema_checked = True
            body: Any = _MISSING
            if body_text:
                try:
                    body = json.loads(body_text)
                except (ValueError, RecursionError):
                    body = _MISSING
            if body is _MISSING:
                findings.append(
                    _finding(
                        "body_not_json",
                        "Response body is empty or not valid JSON, but the contract "
                        "defines a schema.",
                        "$",
                    )
                )
            else:
                _validate(body, schema, "$", findings, 0)

    return {
        "status_code": status_code,
        "matched_response": matched,
        "documented_statuses": documented,
        "schema_checked": schema_checked,
        "conforms": not findings,
        "findings": findings,
    }
