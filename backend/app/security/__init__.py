"""Security primitives for URL/SSRF validation, method policy, redaction, and access control."""

from app.security.access_control import (
    extract_investigation_token,
    generate_capability_token,
    hash_capability_token,
    verify_capability_token,
)
from app.security.connection_strategy import (
    DisabledExternalProbingStrategy,
    PinnedConnectionTarget,
    ProbingDisabledError,
    SafeConnectionStrategy,
)
from app.security.method_policy import (
    MUTATING_HTTP_METHODS,
    SAFE_HTTP_METHODS,
    MethodPolicyDecision,
    MethodPolicyError,
    SafeHttpMethodPolicy,
)
from app.security.redaction import (
    REDACTED,
    redact_headers,
    redact_mapping,
    redact_text,
    redact_url,
)
from app.security.url_validation import (
    DestinationValidationError,
    DestinationValidator,
    ValidatedDestination,
    validate_ip_address,
)

__all__ = [
    "MUTATING_HTTP_METHODS",
    "REDACTED",
    "SAFE_HTTP_METHODS",
    "DestinationValidationError",
    "DestinationValidator",
    "DisabledExternalProbingStrategy",
    "MethodPolicyDecision",
    "MethodPolicyError",
    "PinnedConnectionTarget",
    "ProbingDisabledError",
    "SafeConnectionStrategy",
    "SafeHttpMethodPolicy",
    "ValidatedDestination",
    "extract_investigation_token",
    "generate_capability_token",
    "hash_capability_token",
    "redact_headers",
    "redact_mapping",
    "redact_text",
    "redact_url",
    "validate_ip_address",
    "verify_capability_token",
]
