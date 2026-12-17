"""Outbound URL / SSRF safety checks for webhooks, cloud OCR, and external connectors."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


class UnsafeExternalURLError(ValueError):
    """Raised when an outbound URL violates scheme or private-network SSRF rules."""


_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "100.100.100.200",
}


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_safe_external_url(
    raw_url: str,
    *,
    allow_http_in_dev: bool = True,
    is_prod: bool = False,
) -> str:
    """Validate URL scheme, host syntax, and public-routable IP resolution to mitigate SSRF."""
    url = (raw_url or "").strip()
    if not url:
        raise UnsafeExternalURLError("External URL must not be empty.")
    parsed = urlparse(url)
    allowed_schemes = {"https"} if (is_prod or not allow_http_in_dev) else {"https", "http"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise UnsafeExternalURLError(
            f"Unsupported URL scheme {parsed.scheme!r}; allowed: {', '.join(sorted(allowed_schemes))}."
        )
    if parsed.username or parsed.password:
        raise UnsafeExternalURLError("Embedded credentials in external URLs are forbidden.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise UnsafeExternalURLError("External URL is missing a valid hostname.")
    if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        raise UnsafeExternalURLError(f"Target host {host!r} is restricted (local/metadata endpoint).")

    # Literal IP check
    try:
        ip_literal = ipaddress.ip_address(host)
        if _is_forbidden_ip(ip_literal):
            raise UnsafeExternalURLError(f"Target IP {host} is non-public/restricted.")
        return url
    except ValueError:
        pass

    # Best-effort DNS resolution check when network DNS is reachable (never blocks offline dev with valid public FQDN unless resolved IP is internal)
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        for info in infos:
            addr_raw = str(info[4][0]).split("%")[0]
            ip_obj = ipaddress.ip_address(addr_raw)
            if _is_forbidden_ip(ip_obj):
                raise UnsafeExternalURLError(f"Hostname {host!r} resolved to restricted address {addr_raw}.")
    except socket.gaierror:
        # Offline environments cannot resolve public FQDNs; syntax + blocked-host checks already ran.
        pass

    return url
