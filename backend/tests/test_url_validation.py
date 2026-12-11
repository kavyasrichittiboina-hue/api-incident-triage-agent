"""Tests for destination URL validation, IP/DNS SSRF checks, redirects, and probing guard."""

from __future__ import annotations

import pytest

from app.security.connection_strategy import (
    DisabledExternalProbingStrategy,
    PinnedConnectionTarget,
    ProbingDisabledError,
)
from app.security.url_validation import (
    DestinationValidationError,
    DestinationValidator,
    validate_ip_address,
)


def _public_dns(_hostname: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "ftp://example.com/resource",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://user:pass@api.example.com/v1",
        "https://api.example.com/path with spaces",
        "not-a-url",
        "https://localhost/health",
        "https://api.localhost/health",
        "https://localhost.localdomain/health",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.100.100.200/latest/meta-data/",
        "http://[fd00:ec2::254]/latest/meta-data/",
    ],
)
def test_validator_rejects_prohibited_urls_and_schemes(bad_url: str) -> None:
    validator = DestinationValidator(resolver=_public_dns)
    with pytest.raises(DestinationValidationError):
        validator.validate_url(bad_url)


@pytest.mark.parametrize(
    "prohibited_ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.10",
        "192.168.1.50",
        "169.254.169.254",
        "169.254.1.1",
        "100.64.0.1",      # CGNAT start
        "100.127.255.254", # CGNAT end
        "224.0.0.1",       # Multicast
        "0.0.0.0",         # Unspecified
        "::1",             # IPv6 loopback
        "fc00::1",         # IPv6 ULA
        "fd12:3456::1",    # IPv6 ULA
        "fe80::1",         # IPv6 link-local
        "ff02::1",         # IPv6 multicast
        "::",              # IPv6 unspecified
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "::ffff:169.254.169.254",
        "::ffff:100.64.0.5",
    ],
)
def test_validate_ip_address_blocks_ssrf_ranges(prohibited_ip: str) -> None:
    with pytest.raises(DestinationValidationError):
        validate_ip_address(prohibited_ip)


def test_validate_ip_address_accepts_public_ipv4_and_ipv6() -> None:
    assert str(validate_ip_address("93.184.216.34")) == "93.184.216.34"
    assert str(validate_ip_address("2606:2800:220:1:248:1893:25c8:1946")) == (
        "2606:2800:220:1:248:1893:25c8:1946"
    )


def test_dns_resolution_rejects_if_any_resolved_ip_is_prohibited() -> None:
    def mixed_dns(_hostname: str, _port: int) -> list[str]:
        return ["93.184.216.34", "127.0.0.1"]

    validator = DestinationValidator(resolver=mixed_dns)
    with pytest.raises(DestinationValidationError, match="Loopback"):
        validator.validate_url("https://dual-record.example.com/v1/orders")


def test_domain_allowlist_enforcement() -> None:
    validator = DestinationValidator(
        allowed_domains=("api.example.com",),
        resolver=_public_dns,
    )
    ok = validator.validate_url("https://api.example.com/v1/orders#frag")
    assert ok.normalized_url == "https://api.example.com/v1/orders"
    assert ok.selected_ip == "93.184.216.34"

    sub_ok = validator.validate_url("https://v2.api.example.com/health")
    assert sub_ok.hostname == "v2.api.example.com"

    with pytest.raises(DestinationValidationError, match="ALLOWED_TARGET_DOMAINS"):
        validator.validate_url("https://evil.example.org/v1/orders")


def test_redirect_validation_blocks_unsafe_hops_and_excess_redirects() -> None:
    validator = DestinationValidator(max_redirects=2, resolver=_public_dns)

    safe_hop = validator.validate_redirect(
        current_url="https://api.example.com/v1/start",
        location_header="/v1/next",
        redirect_count=0,
    )
    assert safe_hop.normalized_url == "https://api.example.com/v1/next"

    with pytest.raises(DestinationValidationError):
        validator.validate_redirect(
            current_url="https://api.example.com/v1/start",
            location_header="http://169.254.169.254/latest/meta-data",
            redirect_count=0,
        )

    with pytest.raises(DestinationValidationError, match="Redirect limit exceeded"):
        validator.validate_redirect(
            current_url="https://api.example.com/v1/start",
            location_header="https://api.example.com/v1/third",
            redirect_count=2,
        )


def test_external_probing_strategy_is_disabled_until_dns_pinning_exists() -> None:
    validator = DestinationValidator(resolver=_public_dns)
    dest = validator.validate_url("https://api.example.com/v1/orders")
    target = PinnedConnectionTarget.from_validated_destination(dest)

    assert target.host_header == "api.example.com"
    assert target.sni_hostname == "api.example.com"
    assert target.verify_tls is True

    strategy = DisabledExternalProbingStrategy()
    with pytest.raises(ProbingDisabledError):
        strategy.build_transport(target)
