"""Destination URL, IP, DNS resolution, and redirect validation (SSRF protection)."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
ResolverFunc = Callable[[str, int], Sequence[str]]

ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})

# Explicit CGNAT (RFC 6598) and cloud metadata / special IP ranges.
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_METADATA_NETWORKS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (
    ipaddress.ip_network("169.254.169.254/32"),
    ipaddress.ip_network("100.100.100.200/32"),  # Alibaba Cloud metadata
    ipaddress.ip_network("fd00:ec2::254/128"),   # AWS IPv6 IMDS
)

PROHIBITED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
    }
)


class DestinationValidationError(ValueError):
    """Raised when a URL, hostname, IP address, or redirect violates SSRF policy."""


@dataclass(frozen=True, slots=True)
class ValidatedDestination:
    """Normalized destination validated against scheme, allowlist, DNS, and IP rules."""

    normalized_url: str
    scheme: str
    hostname: str
    port: int
    resolved_ips: tuple[str, ...]
    selected_ip: str


def default_dns_resolver(hostname: str, port: int) -> list[str]:
    """Resolve a hostname to deduplicated IPv4/IPv6 strings using socket.getaddrinfo."""
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DestinationValidationError(
            f"DNS resolution failed for hostname {hostname!r}: {exc}"
        ) from exc

    ips: list[str] = []
    seen: set[str] = set()
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip_str = str(sockaddr[0]).split("%", 1)[0]
        if ip_str not in seen:
            seen.add(ip_str)
            ips.append(ip_str)

    if not ips:
        raise DestinationValidationError(f"DNS resolution returned no addresses for {hostname!r}")
    return ips


def validate_ip_address(ip_str: str, *, allow_private_networks: bool = False) -> IPAddress:
    """Validate an IPv4/IPv6 address against SSRF, metadata, CGNAT, and mapped ranges."""
    clean_ip = ip_str.strip().split("%", 1)[0]
    try:
        ip_obj = ipaddress.ip_address(clean_ip)
    except ValueError as exc:
        raise DestinationValidationError(f"Invalid IP address: {ip_str!r}") from exc

    # Unwrap IPv4-mapped IPv6 addresses (e.g., ::ffff:127.0.0.1, ::ffff:169.254.169.254).
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            validate_ip_address(
                str(ip_obj.ipv4_mapped),
                allow_private_networks=allow_private_networks,
            )
            return ip_obj
        if ip_obj.sixtofour is not None:
            validate_ip_address(
                str(ip_obj.sixtofour),
                allow_private_networks=allow_private_networks,
            )
        if ip_obj.teredo is not None:
            validate_ip_address(
                str(ip_obj.teredo[0]),
                allow_private_networks=allow_private_networks,
            )
            validate_ip_address(
                str(ip_obj.teredo[1]),
                allow_private_networks=allow_private_networks,
            )

    # Always block cloud metadata endpoints regardless of allow_private_networks.
    for meta_net in _METADATA_NETWORKS:
        if ip_obj in meta_net:
            raise DestinationValidationError(
                f"Cloud metadata IP address is prohibited: {ip_obj}"
            )

    if ip_obj.is_link_local:
        raise DestinationValidationError(
            f"Link-local IP address is prohibited: {ip_obj}"
        )
    if ip_obj.is_multicast:
        raise DestinationValidationError(
            f"Multicast IP address is prohibited: {ip_obj}"
        )
    if ip_obj.is_unspecified:
        raise DestinationValidationError(
            f"Unspecified IP address is prohibited: {ip_obj}"
        )

    if not allow_private_networks:
        if ip_obj.is_loopback:
            raise DestinationValidationError(
                f"Loopback IP address is prohibited: {ip_obj}"
            )
        if ip_obj.is_private:
            raise DestinationValidationError(
                f"Private IP address is prohibited: {ip_obj}"
            )
        if ip_obj.is_reserved:
            raise DestinationValidationError(
                f"Reserved IP address is prohibited: {ip_obj}"
            )
        if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK:
            raise DestinationValidationError(
                f"Carrier-grade NAT (CGNAT) IP address is prohibited: {ip_obj}"
            )
        if not ip_obj.is_global:
            raise DestinationValidationError(
                f"Non-global IP address is prohibited: {ip_obj}"
            )

    return ip_obj


class DestinationValidator:
    """Validates HTTP/HTTPS destination URLs, DNS records, and redirect targets."""

    def __init__(
        self,
        *,
        allowed_domains: Sequence[str] = (),
        allow_private_networks: bool = False,
        allow_http: bool = True,
        max_redirects: int = 3,
        resolver: ResolverFunc | None = None,
    ) -> None:
        self.allowed_domains = tuple(
            domain.strip().lower().lstrip(".")
            for domain in allowed_domains
            if domain.strip()
        )
        self.allow_private_networks = allow_private_networks
        self.allow_http = allow_http
        self.max_redirects = max_redirects
        self._resolver = resolver or default_dns_resolver

    def validate_url(self, raw_url: str) -> ValidatedDestination:
        """Validate a target URL, normalize it, and validate all resolved IP addresses."""
        if not raw_url or any(ch.isspace() or ord(ch) < 32 for ch in raw_url):
            raise DestinationValidationError("URL must be non-empty and free of control/whitespace characters.")

        try:
            parsed = urlsplit(raw_url)
        except ValueError as exc:
            raise DestinationValidationError(f"Malformed URL: {exc}") from exc

        scheme = parsed.scheme.lower()
        if scheme not in ALLOWED_SCHEMES:
            raise DestinationValidationError(
                f"Unsupported URL scheme {scheme!r}; only http and https are allowed."
            )
        if scheme == "http" and not self.allow_http:
            raise DestinationValidationError("Plain HTTP is disabled; HTTPS is required.")

        if parsed.username is not None or parsed.password is not None:
            raise DestinationValidationError("Embedded credentials in URLs are prohibited.")

        if not parsed.netloc or not parsed.hostname:
            raise DestinationValidationError("URL must include a valid host.")

        try:
            port = parsed.port
        except ValueError as exc:
            raise DestinationValidationError(f"Invalid port in URL: {exc}") from exc

        resolved_port = port if port is not None else (443 if scheme == "https" else 80)
        if not (1 <= resolved_port <= 65535):
            raise DestinationValidationError(f"Port out of range: {resolved_port}")

        raw_hostname = parsed.hostname.strip().rstrip(".")
        if not raw_hostname:
            raise DestinationValidationError("URL hostname cannot be empty.")

        ascii_hostname = self._normalize_hostname(raw_hostname)
        self._check_prohibited_hostname(ascii_hostname)
        self._check_domain_allowlist(ascii_hostname)

        resolved_ips = self._resolve_and_validate_ips(ascii_hostname, resolved_port)

        # Strip fragments when normalizing target URLs.
        normalized_url = urlunsplit(
            (scheme, parsed.netloc, parsed.path or "/", parsed.query, "")
        )
        return ValidatedDestination(
            normalized_url=normalized_url,
            scheme=scheme,
            hostname=ascii_hostname,
            port=resolved_port,
            resolved_ips=resolved_ips,
            selected_ip=resolved_ips[0],
        )

    def validate_redirect(
        self,
        *,
        current_url: str,
        location_header: str,
        redirect_count: int,
    ) -> ValidatedDestination:
        """Validate a redirect hop against max_redirects and full SSRF rules."""
        if redirect_count >= self.max_redirects:
            raise DestinationValidationError(
                f"Redirect limit exceeded (max_redirects={self.max_redirects})."
            )
        if not location_header or not location_header.strip():
            raise DestinationValidationError("Redirect Location header is empty.")

        next_url = urljoin(current_url, location_header.strip())
        return self.validate_url(next_url)

    def _normalize_hostname(self, hostname: str) -> str:
        # Check if literal IP first.
        try:
            ip_obj = ipaddress.ip_address(hostname.split("%", 1)[0])
            return str(ip_obj)
        except ValueError:
            pass

        try:
            return hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise DestinationValidationError(
                f"Invalid internationalized hostname {hostname!r}: {exc}"
            ) from exc

    def _check_prohibited_hostname(self, hostname: str) -> None:
        if hostname in PROHIBITED_HOSTNAMES or hostname.endswith(".localhost"):
            if hostname == "localhost" and self.allow_private_networks:
                # Even in local-dev opt-in mode, never allow cloud metadata hostnames.
                return
            raise DestinationValidationError(
                f"Prohibited destination hostname: {hostname!r}"
            )

    def _check_domain_allowlist(self, hostname: str) -> None:
        if not self.allowed_domains:
            return
        if any(
            hostname == domain or hostname.endswith(f".{domain}")
            for domain in self.allowed_domains
        ):
            return
        raise DestinationValidationError(
            f"Destination hostname {hostname!r} is not in ALLOWED_TARGET_DOMAINS."
        )

    def _resolve_and_validate_ips(self, hostname: str, port: int) -> tuple[str, ...]:
        # If literal IP, validate directly without calling DNS.
        try:
            ip_obj = validate_ip_address(
                hostname, allow_private_networks=self.allow_private_networks
            )
            return (str(ip_obj),)
        except DestinationValidationError:
            # Re-raise if it actually parsed as a prohibited IP literal.
            try:
                ipaddress.ip_address(hostname.split("%", 1)[0])
            except ValueError:
                pass
            else:
                raise

        resolved = list(self._resolver(hostname, port))
        if not resolved:
            raise DestinationValidationError(f"No IP addresses resolved for {hostname!r}")

        validated_ips: list[str] = []
        for candidate_ip in resolved:
            ip_obj = validate_ip_address(
                candidate_ip, allow_private_networks=self.allow_private_networks
            )
            validated_ips.append(str(ip_obj))

        return tuple(validated_ips)
