"""Host, Origin and browser-extension pairing checks.

The app has no user authentication by design. Browser writes are accepted
only when the Host is known local/configured and the Origin/Referer matches an
allowed origin; native clients (CLI/MCP) send no Origin and keep working.

The browser extension is the exception. It talks to the loopback API from a
``chrome-extension://`` origin. Access is granted only when the request carries
the bearer token created in Settings and targets a small, explicit read/write
allowlist. Only a SHA-256 digest of that token is kept in the system keyring,
or in memory for the current process when the keyring is unavailable.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from threading import Lock
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from app.core.config import settings

# Loopback names and the bind address are always acceptable Host values.
SAFE_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
EXTENSION_SCHEME = "chrome-extension"

# The extension may only call these endpoints. Keep this list explicit: adding
# a route here grants a paired extension access to it.
_EXTENSION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GET", re.compile(r"^/api/extension/health/?$")),
    ("POST", re.compile(r"^/api/extension/match/?$")),
    ("GET", re.compile(r"^/api/job-capture/duplicates/?$")),
    ("POST", re.compile(r"^/api/applications/?$")),
    ("PATCH", re.compile(r"^/api/applications/\d+/?$")),
    ("GET", re.compile(r"^/api/job-platforms/?$")),
    ("GET", re.compile(r"^/api/resumes/?$")),
    ("GET", re.compile(r"^/api/resumes/\d+/download/?$")),
    ("GET", re.compile(r"^/api/profile-data/?$")),
    ("GET", re.compile(r"^/api/profile-about-me/?$")),
    ("GET", re.compile(r"^/api/profile-experience/?$")),
    ("GET", re.compile(r"^/api/profile-education/?$")),
    ("GET", re.compile(r"^/api/profile-skills/?$")),
    ("GET", re.compile(r"^/api/profile-projects/?$")),
    ("GET", re.compile(r"^/api/profile-certifications/?$")),
    ("GET", re.compile(r"^/api/profile-courses/?$")),
)
# Reading a single application (GET /api/applications/{id}) stays UI-only. The
# extension receives the application in the POST/PATCH response, so it does not
# need, and must not get, broad read access to saved applications.

_PAIRING_PATHS = {"/api/extension/pairing", "/api/extension/pairing/"}
_KEYRING_SERVICE = "jobappliestracker.extension"
_KEYRING_USERNAME = "api-token-digest"
_TOKEN_PREFIX = "jat_ext_"
_token_lock = Lock()
_memory_digest: str | None = None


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


def _origin_parts(
    value: str, *, allow_referer_path_query: bool = False
) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if (
        not parsed.scheme
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or (not allow_referer_path_query and (parsed.path or parsed.query))
        or parsed.fragment
    ):
        return None
    hostname = parsed.hostname.lower()
    try:
        port = parsed.port
    except ValueError:
        return None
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


def _is_loopback_host(value: str | None) -> bool:
    if not value:
        return False
    try:
        parsed = urlsplit(f"//{value.strip()}")
        _ = parsed.port  # Validate the port syntax; an omitted port is fine.
        # Host headers do not contain user info, paths or query components.
        # Reject malformed values instead of trusting only their parsed host.
        return (
            parsed.username is None
            and parsed.password is None
            and parsed.hostname in LOOPBACK_HOSTS
            and parsed.path == ""
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def _is_extension_origin(value: str | None) -> bool:
    if not value:
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    try:
        extension_id = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == EXTENSION_SCHEME
        and len(extension_id) == 32
        and all("a" <= char <= "p" for char in extension_id)
        and parsed.username is None
        and parsed.password is None
        and port is None
        and parsed.path == ""
        and not parsed.query
        and not parsed.fragment
    )


def _is_pairing_path(path: str) -> bool:
    return path in _PAIRING_PATHS


def _is_extension_path_allowed(method: str, path: str) -> bool:
    method = method.upper()
    if method == "OPTIONS":
        return any(rule.match(path) for _, rule in _EXTENSION_RULES)
    return any(
        request_method == method and rule.match(path)
        for request_method, rule in _EXTENSION_RULES
    )


def bearer_token(request: Request) -> str | None:
    """Return a bounded bearer token from the Authorization header."""
    value = request.headers.get("authorization")
    if not value:
        return None
    scheme, _, raw = value.strip().partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = raw.strip()
    if not token or len(token) > 512:
        return None
    return token


def is_extension_request(request: Request) -> bool:
    """Identify extension traffic even when the browser omits Origin on GET."""
    if _is_extension_origin(request.headers.get("origin")):
        return True
    if _is_extension_origin(request.headers.get("referer")):
        return True
    return bool(request.headers.get("authorization"))


def _assert_loopback_host(request: Request) -> None:
    if not _is_loopback_host(request.headers.get("host")):
        raise HTTPException(
            status_code=403,
            detail="The browser extension can only reach a loopback API address",
        )


def _assert_extension_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and not _is_extension_origin(origin):
        raise HTTPException(
            status_code=403,
            detail="The pairing token is only accepted from the browser extension",
        )


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _load_keyring():
    try:
        import keyring

        return keyring
    except Exception:
        # Headless systems may not have a usable keyring backend. The caller
        # falls back to process memory and never writes the token to disk.
        return None


def _read_stored_digest() -> tuple[str | None, str | None]:
    """Return (digest, persistence) without exposing either to clients.

    Memory comes first: when a keyring write fails, the process-only token is
    the current pairing and a stale keyring entry must not shadow it.
    """
    with _token_lock:
        if _memory_digest:
            return _memory_digest, "session"
    keyring = _load_keyring()
    if keyring is not None:
        try:
            stored = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
        except Exception:
            stored = None
        if stored:
            return stored, "system"
    return None, None


def extension_pairing_status() -> dict:
    digest, persistence = _read_stored_digest()
    return {"paired": digest is not None, "persistence": persistence}


def create_extension_token() -> dict:
    """Create a token, store only its digest, and return the token once."""
    token = f"{_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    digest = _digest(token)
    global _memory_digest
    with _token_lock:
        keyring = _load_keyring()
        persisted = False
        if keyring is not None:
            try:
                keyring.set_password(_KEYRING_SERVICE, _KEYRING_USERNAME, digest)
                persisted = True
            except Exception:
                persisted = False
        if persisted:
            _memory_digest = None
        else:
            _memory_digest = digest
    return {
        "paired": True,
        "token": token,
        "persistence": "system" if persisted else "session",
    }


def revoke_extension_token() -> bool:
    """Remove the saved pairing. Returns False when the keyring cannot be cleared."""
    global _memory_digest
    with _token_lock:
        _memory_digest = None
        keyring = _load_keyring()
        if keyring is None:
            return True
        try:
            keyring.delete_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
        except Exception:
            # Deleting a missing entry is harmless. Do not call get_password
            # here because some backends raise for an absent service too.
            try:
                stored = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
            except Exception:
                return False
            return stored is None
        return True


def verify_extension_token(token: str | None) -> bool:
    if not token:
        return False
    digest, _ = _read_stored_digest()
    if not digest:
        return False
    return hmac.compare_digest(digest, _digest(token))


def _enforce_extension_request(request: Request) -> None:
    # Extension requests always validate the loopback host, even when the
    # browser sends Sec-Fetch metadata or omits Origin on a GET.
    _assert_loopback_host(request)

    if _is_pairing_path(request.url.path):
        raise HTTPException(
            status_code=403,
            detail="Manage extension pairing from the JobAppliesTracker Settings page",
        )

    if request.method.upper() == "OPTIONS":
        if _is_extension_path_allowed("OPTIONS", request.url.path):
            return
        raise HTTPException(status_code=403, detail="This endpoint is not available to the browser extension")

    _assert_extension_origin(request)
    token = bearer_token(request)
    if not token or not verify_extension_token(token):
        raise HTTPException(
            status_code=401,
            detail="Pair the browser extension in Settings before using it",
        )
    if not _is_extension_path_allowed(request.method, request.url.path):
        raise HTTPException(
            status_code=403,
            detail="This endpoint is not available to the browser extension",
        )


def require_extension_access(request: Request) -> None:
    """FastAPI dependency for extension-only endpoints (works without Origin)."""
    _assert_loopback_host(request)
    _assert_extension_origin(request)
    token = bearer_token(request)
    if not token or not verify_extension_token(token):
        raise HTTPException(
            status_code=401,
            detail="Pair the browser extension in Settings before using it",
        )


def require_trusted_ui(request: Request) -> None:
    """Pairing management is for the trusted app UI, never for the extension."""
    _assert_loopback_host(request)
    if is_extension_request(request):
        raise HTTPException(
            status_code=403,
            detail="Manage extension pairing from the JobAppliesTracker Settings page",
        )
    if request.headers.get("sec-fetch-site", "").strip().lower() == "cross-site":
        raise HTTPException(status_code=403, detail="Cross-site requests are not allowed")

    origin_header = request.headers.get("origin")
    referer_header = request.headers.get("referer")
    if not origin_header and not referer_header:
        # Pairing is a deliberate action in the app. Requiring a real browser
        # origin keeps scripts and native clients from minting extension tokens.
        raise HTTPException(
            status_code=403,
            detail="Manage extension pairing from the Settings page in the app",
        )

    allowed = allowed_origins(request)
    for value, is_referer in ((origin_header, False), (referer_header, True)):
        if not value:
            continue
        parsed = _origin_parts(value, allow_referer_path_query=is_referer)
        if parsed is None or parsed[1] not in allowed:
            raise HTTPException(
                status_code=403, detail="The request came from an untrusted origin"
            )


def enforce_trusted_origin(request: Request) -> None:
    if is_extension_request(request):
        _enforce_extension_request(request)
        return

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
    for value, is_referer in ((origin_header, False), (referer_header, True)):
        if not value:
            continue
        parsed = _origin_parts(value, allow_referer_path_query=is_referer)
        if parsed is None or parsed[1] not in allowed:
            raise HTTPException(
                status_code=403, detail="The request came from an untrusted origin"
            )


def require_trusted_origin(request: Request) -> None:
    """FastAPI dependency form (used by the restore endpoint)."""
    enforce_trusted_origin(request)
