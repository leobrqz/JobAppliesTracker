"""Host and Origin checks for state-changing requests.

The app has no authentication by design, so a malicious web page must not be
able to drive writes from the user's browser. Native clients (CLI/MCP) send no
Origin and keep working; browser writes are accepted only when the Host is a
known local/configured host and the Origin/Referer matches an allowed origin.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from app.core.config import settings

# Loopback names and the bind address are always acceptable Host values.
SAFE_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _hostname(value: str | None) -> str | None:
    if not value:
        return None
    try:
        hostname = urlsplit(f"//{value}").hostname
    except ValueError:
        return None
    return hostname.lower() if hostname else None


def trusted_hosts() -> set[str]:
    hosts = set(SAFE_HOSTS) | set(settings.trusted_hosts_list)
    for origin in settings.cors_origins_list:
        if origin.strip() == "*":
            continue
        parsed = _origin_parts(origin)
        if parsed is not None:
            hosts.add(parsed[0])
    return hosts


def _origin_parts(value: str) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if not parsed.scheme or not parsed.hostname:
        return None
    hostname = parsed.hostname.lower()
    port = parsed.port
    netloc = hostname if port is None else f"{hostname}:{port}"
    return hostname, f"{parsed.scheme.lower()}://{netloc}"


def allowed_origins(request: Request) -> set[str]:
    origins = {
        parts[1]
        for origin in settings.cors_origins_list
        if origin.strip() != "*"
        for parts in [_origin_parts(origin)]
        if parts is not None
    }
    # Same-origin writes are fine once Host itself passed the allowlist. This
    # never trusts base_url on its own: Host is validated first.
    host = request.headers.get("host")
    if host:
        origins.add(f"{request.url.scheme.lower()}://{host.lower()}")
    return origins


def enforce_trusted_origin(request: Request) -> None:
    if request.method.upper() in SAFE_METHODS:
        return
    if request.headers.get("sec-fetch-site", "").strip().lower() == "cross-site":
        raise HTTPException(status_code=403, detail="Cross-site requests are not allowed")

    origin_header = request.headers.get("origin")
    referer_header = request.headers.get("referer")
    if not origin_header and not referer_header:
        # CLI, MCP and other non-browser clients do not send these headers.
        return

    request_host = _hostname(request.headers.get("host"))
    if request_host is None or request_host not in trusted_hosts():
        raise HTTPException(status_code=403, detail="The request host is not trusted")

    allowed = allowed_origins(request)
    for value in (origin_header, referer_header):
        if not value:
            continue
        parsed = _origin_parts(value)
        if parsed is None or parsed[1] not in allowed:
            raise HTTPException(
                status_code=403, detail="The request came from an untrusted origin"
            )


def require_trusted_origin(request: Request) -> None:
    """FastAPI dependency form (used by the restore endpoint)."""
    enforce_trusted_origin(request)
