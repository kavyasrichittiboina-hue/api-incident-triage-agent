"""Builds the real tools from settings."""

from __future__ import annotations

from app.core.config import Settings
from app.security.method_policy import SafeHttpMethodPolicy
from app.security.url_validation import DestinationValidator
from app.tools.http_probe import HttpProbeTool
from app.tools.openapi_inspector import OpenApiInspectionTool


def build_tools(settings: Settings) -> tuple[HttpProbeTool, OpenApiInspectionTool]:
    validator = DestinationValidator(
        allowed_domains=tuple(settings.ALLOWED_TARGET_DOMAINS),
        allow_private_networks=settings.ALLOW_PRIVATE_NETWORK_TARGETS,
        allow_http=settings.ALLOW_HTTP_TARGETS,
        max_redirects=settings.HTTP_PROBE_MAX_REDIRECTS,
    )
    policy = SafeHttpMethodPolicy(
        allow_mutating_methods=settings.ALLOW_MUTATING_HTTP_METHODS,
        controlled_target_domains=tuple(settings.CONTROLLED_MUTATION_TARGET_DOMAINS),
    )
    probe = HttpProbeTool(
        validator=validator,
        method_policy=policy,
        timeout_seconds=settings.HTTP_PROBE_TIMEOUT_SECONDS,
        connect_timeout_seconds=settings.HTTP_PROBE_CONNECT_TIMEOUT_SECONDS,
        max_request_bytes=settings.HTTP_PROBE_MAX_REQUEST_BYTES,
        max_response_bytes=settings.HTTP_PROBE_MAX_RESPONSE_BYTES,
        max_retries=settings.HTTP_PROBE_MAX_RETRIES,
    )
    spec_probe = HttpProbeTool(
        validator=validator,
        method_policy=policy,
        timeout_seconds=settings.OPENAPI_FETCH_TIMEOUT_SECONDS,
        connect_timeout_seconds=settings.HTTP_PROBE_CONNECT_TIMEOUT_SECONDS,
        max_request_bytes=settings.HTTP_PROBE_MAX_REQUEST_BYTES,
        max_response_bytes=max(
            settings.HTTP_PROBE_MAX_RESPONSE_BYTES, settings.OPENAPI_MAX_SPEC_BYTES
        ),
        max_retries=settings.HTTP_PROBE_MAX_RETRIES,
    )
    inspector = OpenApiInspectionTool(
        probe=spec_probe, max_spec_bytes=settings.OPENAPI_MAX_SPEC_BYTES
    )
    return probe, inspector
