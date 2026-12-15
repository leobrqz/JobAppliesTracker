"""Serve the static Next.js export from the same loopback origin as the API.

Only the portable Windows package enables this (the launcher sets
``JOBAPPLIES_FRONTEND_DIR``). Development and source runs keep using the Next
dev/preview server, so no existing workflow changes.

The handler is deliberately small and strict:
* only GET/HEAD;
* rejects traversal, NUL bytes, backslashes and paths that resolve outside
  the export directory;
* serves clean URLs from ``<route>.html`` (and ``<route>.txt`` RSC payloads),
  hashed ``/_next/static`` assets with immutable caching, HTML/RSC with
  revalidation, and ``/runtime-config`` with the launcher-selected loopback
  origin and ``no-store``;
* never falls through for unknown ``/api`` paths (the API keeps JSON 404s).
"""

from __future__ import annotations

import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".webmanifest": "application/manifest+json",
    ".xml": "application/xml; charset=utf-8",
    ".map": "application/json; charset=utf-8",
}

SAFE_ORIGIN_PREFIXES = ("http://127.0.0.1:", "http://localhost:", "http://[::1]:")
MAX_CACHED_BYTES = 12 * 1024 * 1024
_STATIC_CACHE: dict[Path, tuple[bytes, str, dict[str, str]]] = {}
_STATIC_CACHE_BYTES = 0
_ROUTE_CHUNKS_CACHE: dict[str, dict[str, list[str]]] = {}


def _route_chunks(root: Path) -> dict[str, list[str]]:
    key = str(root)
    cached = _ROUTE_CHUNKS_CACHE.get(key)
    if cached is not None:
        return cached
    mapping: dict[str, list[str]] = {}
    manifest = root / "route-chunks.json"
    try:
        if manifest.is_file() and manifest.stat().st_size <= 256 * 1024:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for route, chunks in data.items():
                    if (
                        isinstance(route, str)
                        and route.startswith("/")
                        and isinstance(chunks, list)
                        and all(isinstance(chunk, str) and chunk.startswith("/_next/static/chunks/") for chunk in chunks)
                    ):
                        mapping[route] = chunks
    except (OSError, ValueError):
        mapping = {}
    _ROUTE_CHUNKS_CACHE[key] = mapping
    return mapping


def _runtime_config_js(root: Path | None = None) -> str:
    origin = os.environ.get("JOBAPPLIES_ORIGIN", "").strip().rstrip("/")
    valid_origin = origin.startswith(SAFE_ORIGIN_PREFIXES) and urlsplit(origin).path in ("", "/")
    config: dict = {}
    if valid_origin:
        config["apiUrl"] = origin
    if root is not None:
        chunks = _route_chunks(root)
        if chunks:
            config["routeChunks"] = chunks
    payload = json.dumps(config).replace("<", "\\u003c")
    if valid_origin:
        script = f"window.__JOBTRACKER_CONFIG__={payload};"
    else:
        # Same-origin fallback evaluated by the browser; no request data is
        # interpolated into the script.
        script = f"window.__JOBTRACKER_CONFIG__=Object.assign({{apiUrl:window.location.origin}},{payload});"
    return script


def _safe_relative(path: str) -> Path | None:
    if "\x00" in path or "\\" in path:
        return None
    decoded = path.strip("/")
    if not decoded:
        return Path()
    parts = decoded.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    # Tokens cannot contain ':' in any URL segment; reject Windows drive or
    # alternate stream syntax explicitly as well.
    if any(":" in part for part in parts):
        return None
    return Path(*parts)


def register_frontend(app: FastAPI, static_root: Path) -> None:
    root = static_root.resolve()
    if not (root / "dashboard.html").is_file():
        # No exported interface in this build (e.g. source checkout); keep the
        # API-only app unchanged.
        return

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend_root(request: Request):
        target = "/dashboard"
        if request.url.query:
            target += "?" + request.url.query
        return RedirectResponse(target, status_code=307)

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend_asset(path: str, request: Request):
        stripped = path.lstrip("/")
        if stripped == "api" or stripped.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        if stripped in {"runtime-config", "runtime-config/"}:
            return Response(
                _runtime_config_js(root),
                media_type="application/javascript; charset=utf-8",
                headers={
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )

        relative = _safe_relative(stripped)
        if relative is None:
            raise HTTPException(status_code=404, detail="Not Found")

        candidates: list[Path] = []
        if relative != Path():
            candidates.append(root / relative)
            if relative.suffix == "":
                candidates.append(root / (str(relative) + ".html"))
                candidates.append(root / relative / "index.html")
                query = request.url.query
                if "_rsc" in query:
                    candidates.insert(0, root / (str(relative) + ".txt"))
            # Next 16 static export stores segment prefetch payloads under
            # "__next.<segment>/__PAGE__.txt" while the client requests
            # "__next.<segment>.__PAGE__.txt" (dot-joined).
            filename = relative.name
            if filename.startswith("__next.") and filename.endswith(".txt"):
                rest = filename[len("__next."):-4]
                parts = rest.split(".")
                for split_at in range(1, len(parts)):
                    dirname = "__next." + ".".join(parts[:split_at])
                    leaf = ".".join(parts[split_at:]) + ".txt"
                    candidates.append(root / relative.parent / dirname / leaf)
        else:
            candidates.append(root / "index.html")

        target: Path | None = None
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if root not in resolved.parents:
                continue
            if resolved.is_file():
                target = resolved
                break

        if target is None:
            not_found = root / "404.html"
            if not_found.is_file():
                return FileResponse(
                    not_found,
                    status_code=404,
                    media_type="text/html; charset=utf-8",
                    headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
                )
            raise HTTPException(status_code=404, detail="Not Found")

        suffix = target.suffix.lower()
        media_type = MIME_TYPES.get(suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        rel_posix = target.relative_to(root).as_posix()
        if rel_posix.startswith("_next/static/"):
            cache_control = "public, max-age=31536000, immutable"
        elif suffix in {".html", ".txt"}:
            cache_control = "no-cache"
        else:
            cache_control = "public, max-age=3600"
        headers = {
            "Cache-Control": cache_control,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "same-origin",
        }
        if suffix == ".txt":
            headers["Vary"] = "RSC, Next-Router-State-Tree, Next-Router-Prefetch"
        global _STATIC_CACHE_BYTES
        cached = _STATIC_CACHE.get(target)
        if cached is None:
            try:
                size = target.stat().st_size
                if size <= 2 * 1024 * 1024 and _STATIC_CACHE_BYTES + size <= MAX_CACHED_BYTES:
                    data = target.read_bytes()
                    cached = (data, media_type, headers)
                    _STATIC_CACHE[target] = cached
                    _STATIC_CACHE_BYTES += len(data)
            except OSError:
                cached = None
        if cached is not None:
            data, cached_media_type, cached_headers = cached
            return Response(
                content=data if request.method != "HEAD" else b"",
                media_type=cached_media_type,
                headers={**cached_headers, "Content-Length": str(len(data))},
            )
        return FileResponse(target, media_type=media_type, headers=headers)
