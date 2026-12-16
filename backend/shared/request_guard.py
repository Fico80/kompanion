"""Protects the local API against other websites in the user's browser.

The API controls the desktop and stores credentials, but has no login. Two
checks keep foreign pages out without one:

- Host header: only localhost names (plus ASSISTANT_ALLOWED_HOSTS). Blocks DNS
  rebinding, where an attacker's domain suddenly resolves to 127.0.0.1.
- Origin on state-changing requests: browsers always send it, so a POST from a
  foreign page (even a "simple" text/plain one that CORS lets through) is
  rejected. Clients without Origin (listener, curl) are not browsers and pass.
"""

import os
from urllib.parse import urlsplit

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_DEFAULT_HOSTS = ("127.0.0.1", "localhost", "::1")


def allowed_hosts() -> set[str]:
    extra = os.environ.get("ASSISTANT_ALLOWED_HOSTS", "")
    return set(_DEFAULT_HOSTS) | {h.strip().lower() for h in extra.split(",") if h.strip()}


def _hostname(netloc: str) -> str:
    """Host without port; handles "[::1]:8000"."""
    try:
        return (urlsplit(f"//{netloc}").hostname or "").lower()
    except ValueError:
        return ""


def host_allowed(host_header: str | None, hosts: set[str]) -> bool:
    return bool(host_header) and _hostname(host_header) in hosts


def origin_allowed(origin: str | None, host_header: str | None, cors_origins: list[str]) -> bool:
    if origin is None:
        return True  # not a browser request
    if origin in cors_origins:
        return True
    # Same origin: the page was served by this very server.
    parts = urlsplit(origin)
    return parts.scheme in ("http", "https") and bool(host_header) and parts.netloc.lower() == host_header.lower()


def check_request(method: str, host_header: str | None, origin: str | None,
                  cors_origins: list[str]) -> str | None:
    """Return a rejection reason, or None if the request may pass."""
    if not host_allowed(host_header, allowed_hosts()):
        return "host not allowed"
    if method.upper() not in SAFE_METHODS and not origin_allowed(origin, host_header, cors_origins):
        return "cross-site request blocked"
    return None
