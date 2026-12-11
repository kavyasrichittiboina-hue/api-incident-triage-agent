"""Connection strategy boundary for DNS-rebinding-safe outbound HTTP requests.

Design Note (Milestone 2):
Validating DNS once in Python and then passing the hostname to a standard HTTPX client
leaves a Time-of-Check to Time-of-Use (TOCTOU) DNS rebinding window, because the HTTP
client performs a second DNS lookup when opening the TCP socket.

In Milestone 2, external HTTP probing is intentionally disabled. This module defines the
abstract connection strategy boundary that Milestone 3 must implement using an IP-pinned
transport (e.g., custom httpcore/HTTPX transport connecting to `selected_ip` while sending
the original `Host` header and preserving strict TLS SNI + certificate verification).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.security.url_validation import ValidatedDestination


class ProbingDisabledError(RuntimeError):
    """Raised when outbound HTTP probing is invoked before DNS-pinned transport is ready."""


@dataclass(frozen=True, slots=True)
class PinnedConnectionTarget:
    """Connection parameters binding a validated IP to the original Host and TLS SNI."""

    destination: ValidatedDestination
    host_header: str
    sni_hostname: str
    verify_tls: bool = True

    @classmethod
    def from_validated_destination(
        cls, destination: ValidatedDestination
    ) -> PinnedConnectionTarget:
        """Build a connection target preserving Host and TLS SNI from a validated destination."""
        default_port = 443 if destination.scheme == "https" else 80
        host_header = (
            destination.hostname
            if destination.port == default_port
            else f"{destination.hostname}:{destination.port}"
        )
        return cls(
            destination=destination,
            host_header=host_header,
            sni_hostname=destination.hostname,
            verify_tls=True,
        )


class SafeConnectionStrategy(Protocol):
    """Protocol for transports that pin TCP connections to validated IP addresses."""

    def build_transport(self, target: PinnedConnectionTarget) -> Any:
        """Return a configured transport pinned to `target.destination.selected_ip`."""


class DisabledExternalProbingStrategy:
    """Placeholder strategy keeping external HTTP probing disabled until Milestone 3.

    Why this exists:
    - We do NOT pretend DNS pinning is active when no HTTPX transport is wired yet.
    - We do NOT fall back silently to an unpinned standard HTTPX client.
    - Certificate verification (`verify_tls=True`) must never be weakened.
    """

    recommended_implementation: str = (
        "Implement a custom httpx.AsyncBaseTransport / httpcore network backend that connects "
        "TCP sockets directly to `target.destination.selected_ip` while passing "
        "`Host: target.host_header` and `extensions={'sni_hostname': target.sni_hostname}` "
        "with full TLS certificate verification enabled."
    )

    def build_transport(self, target: PinnedConnectionTarget) -> Any:
        """Refuse to construct an unpinned transport in Milestone 2."""
        raise ProbingDisabledError(
            "External HTTP probing is disabled in Milestone 2 until a DNS-pinned transport "
            f"for {target.destination.hostname} ({target.destination.selected_ip}) is implemented."
        )
