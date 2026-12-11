"""Safe HTTP method policy for outbound API probing."""

from __future__ import annotations

from dataclasses import dataclass

SAFE_HTTP_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS"})
MUTATING_HTTP_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
SUPPORTED_HTTP_METHODS: frozenset[str] = SAFE_HTTP_METHODS | MUTATING_HTTP_METHODS


class MethodPolicyError(ValueError):
    """Raised when an HTTP method violates the safe probing policy."""


@dataclass(frozen=True, slots=True)
class MethodPolicyDecision:
    """Result of evaluating an HTTP method against target authorization rules."""

    method: str
    allowed: bool
    is_mutating: bool
    reason: str


class SafeHttpMethodPolicy:
    """Enforces read-only-by-default HTTP methods for API investigation probes.

    GET, HEAD, and OPTIONS are allowed by default.
    POST, PUT, PATCH, and DELETE are blocked by default and require:
      1. Explicit global/configuration opt-in (`allow_mutating_methods=True`),
      2. Explicit user authorization for the specific investigation,
      3. Target hostname matching an explicitly configured controlled-target domain list,
      4. Never allowing an LLM tool call to override or bypass the user policy.
    """

    def __init__(
        self,
        *,
        allow_mutating_methods: bool = False,
        controlled_target_domains: tuple[str, ...] = (),
    ) -> None:
        self.allow_mutating_methods = allow_mutating_methods
        self.controlled_target_domains = tuple(
            domain.strip().lower().lstrip(".")
            for domain in controlled_target_domains
            if domain.strip()
        )

    def evaluate(
        self,
        method: str,
        *,
        target_hostname: str,
        user_authorized_mutation: bool = False,
        requested_by_llm: bool = False,
    ) -> MethodPolicyDecision:
        """Evaluate whether `method` is permitted for `target_hostname`."""
        normalized_method = method.strip().upper()
        if normalized_method not in SUPPORTED_HTTP_METHODS:
            raise MethodPolicyError(f"Unsupported HTTP method: {normalized_method!r}")

        if normalized_method in SAFE_HTTP_METHODS:
            return MethodPolicyDecision(
                method=normalized_method,
                allowed=True,
                is_mutating=False,
                reason="Safe read-only HTTP method allowed by default.",
            )

        # Mutating method path (POST, PUT, PATCH, DELETE)
        if not self.allow_mutating_methods:
            raise MethodPolicyError(
                f"Mutating HTTP method {normalized_method} is blocked by policy."
            )

        if not user_authorized_mutation:
            if requested_by_llm:
                raise MethodPolicyError(
                    f"LLM cannot invoke mutating method {normalized_method} without explicit "
                    "user authorization."
                )
            raise MethodPolicyError(
                f"Mutating HTTP method {normalized_method} requires explicit user authorization."
            )

        if not self._is_controlled_domain(target_hostname):
            raise MethodPolicyError(
                f"Mutating HTTP method {normalized_method} is only permitted on explicitly "
                "configured controlled target domains."
            )

        return MethodPolicyDecision(
            method=normalized_method,
            allowed=True,
            is_mutating=True,
            reason="Mutating method explicitly authorized for a controlled target domain.",
        )

    def _is_controlled_domain(self, hostname: str) -> bool:
        if not self.controlled_target_domains:
            return False
        normalized_host = hostname.strip().lower().rstrip(".")
        return any(
            normalized_host == domain or normalized_host.endswith(f".{domain}")
            for domain in self.controlled_target_domains
        )
