"""Signed, verified updates from the project's own stable GitHub releases.

Security model
--------------
* The only update source is ``https://api.github.com/repos/leobrqz/JobAppliesTracker/releases/latest``.
  Draft and prerelease entries and non-stable tags are rejected. Download URLs
  are constructed from the repository/tag/asset names (never taken blindly
  from API data) and every redirect must stay on HTTPS GitHub hosts.
* ``update-manifest.json`` is authenticated with Ed25519 (detached
  ``update-manifest.sig``). The public key is compiled into the backend; the
  private key is kept outside the repository.
* The package SHA-256 and byte size are checked against the signed manifest
  before extraction. Extraction rejects absolute paths, ``..``, symlinks,
  duplicate/case-colliding names, encrypted entries, excess sizes/counts and
  anything outside the expected package layout. User data lives in
  ``<install>/data`` and is never part of the archive or replaced by it.
* Downgrades and same-version re-installs are refused.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

from app.core.config import bundled_data_dir
from app.core.version import get_app_version

PRODUCT = "jobappliestracker"
REPO = "leobrqz/JobAppliesTracker"
PLATFORM = "windows-x64"
CHANNEL = "stable"
GITHUB_API_URL = "https://api.github.com"
LATEST_RELEASE_API = f"{GITHUB_API_URL}/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases"
LATEST_RELEASE_URL = f"{RELEASES_URL}/latest"
MANIFEST_ASSET = "update-manifest.json"
SIGNATURE_ASSET = "update-manifest.sig"
MANIFEST_SCHEMA = 1
PACKAGE_ROOT = "JobTracker-Windows-x64"

# Ed25519 public key (raw 32 bytes, base64) paired with the offline release key.
PUBLIC_KEY_B64 = "/uDb43H1Gx09SRm/Z+sXcfWBGefH0yoKKo91Z0juelQ="

ALLOWED_HOSTS = frozenset({
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
})
MAX_MANIFEST_BYTES = 64 * 1024
MAX_SIGNATURE_BYTES = 2 * 1024
MAX_API_BYTES = 1024 * 1024
MAX_ARCHIVE_BYTES = 1_500_000_000
MAX_SINGLE_ENTRY_BYTES = 800_000_000
MAX_EXTRACTED_BYTES = 2_500_000_000
MAX_ENTRIES = 60_000
CHECK_INTERVAL_SECONDS = 6 * 3600
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
ALLOWED_ROOT_FILES = {"JobTracker.exe", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md"}


class UpdateError(Exception):
    """A user-presentable update failure."""


class _HttpResponse:
    """Minimal response object compatible with the updater's httpx usage."""

    def __init__(self, status_code: int, headers: dict[str, str], content: bytes = b"", stream=None, connection=None):
        self.status_code = status_code
        self.headers = headers
        self.content = content
        self._stream = stream
        self._connection = connection

    def iter_bytes(self, chunk_size: int = 65536):
        response = self._stream
        try:
            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                response.close()
            except Exception:
                pass
            if self._connection is not None:
                try:
                    self._connection.close()
                except Exception:
                    pass
            self._stream = None


class _StreamContext:
    def __init__(self, client: "_StdlibClient", url: str, headers: dict[str, str], timeout: float):
        self.client = client
        self.url = url
        self.headers = headers
        self.timeout = timeout
        self.response = None

    def __enter__(self) -> _HttpResponse:
        self.response = self.client._open(self.url, self.headers, self.timeout, stream=True)
        return self.response

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.response is not None and self.response._stream is not None:
            try:
                self.response._stream.close()
            except Exception:
                pass


class _StdlibClient:
    """Tiny HTTPS client backed by urllib/http.client (no httpx import at idle).

    Implements only the two operations the updater uses: non-following GET and
    streaming GET. Redirects are returned as-is so the updater's allowlist can
    validate each hop. TLS uses certifi's CA bundle when available.
    """

    def __init__(self, timeout: float = 20.0, connect_timeout: float = 10.0):
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self._connection = None

    def _ssl_context(self):
        import ssl

        try:
            import certifi

            return ssl.create_default_context(cafile=certifi.where())
        except Exception:
            return ssl.create_default_context()

    def _open(self, url: str, headers: dict[str, str], timeout: float, *, stream: bool) -> _HttpResponse:
        import http.client
        import urllib.parse

        parsed = urllib.parse.urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        request_headers = {"User-Agent": "JobAppliesTracker-Updater", **headers}
        if parsed.scheme.lower() == "https":
            connection = http.client.HTTPSConnection(host, port or 443, timeout=timeout, context=self._ssl_context())
        else:
            connection = http.client.HTTPConnection(host, port or 80, timeout=timeout)
        try:
            connection.request("GET", path, headers=request_headers)
            response = connection.getresponse()
            header_map = {key.lower(): value for key, value in response.getheaders()}
            status = response.status
            if stream:
                return _HttpResponse(status, header_map, stream=response, connection=connection)
            try:
                content = response.read()
            finally:
                response.close()
            return _HttpResponse(status, header_map, content=content)
        finally:
            if not stream:
                connection.close()

    def get(self, url: str, *, headers: dict[str, str] | None = None, follow_redirects: bool = False) -> _HttpResponse:
        # Redirects are never followed internally; the caller validates each
        # Location against the GitHub allowlist.
        return self._open(url, headers or {}, self.timeout, stream=False)

    def stream(self, method: str, url: str, *, headers: dict[str, str] | None = None, follow_redirects: bool = False) -> _StreamContext:
        return _StreamContext(self, url, headers or {}, self.timeout)

    def close(self) -> None:
        connection = self._connection
        self._connection = None
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


@dataclass
class UpdateCandidate:
    version: str
    tag: str
    asset: str
    sha256: str
    size: int
    release_url: str
    published_at: str
    manifest_bytes: bytes
    signature_bytes: bytes


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_version(value: str) -> str:
    value = (value or "").strip()
    return value[1:] if value[:1] in {"v", "V"} else value


def parse_semver(value: str) -> tuple[int, int, int]:
    normalized = normalize_version(value)
    if not SEMVER_RE.fullmatch(normalized):
        raise UpdateError(f"Unsupported version '{value}'. Stable versions use MAJOR.MINOR.PATCH.")
    return tuple(int(part) for part in normalized.split("."))  # type: ignore[return-value]


def is_newer_version(candidate: str, current: str) -> bool:
    return parse_semver(candidate) > parse_semver(current)


def _validate_https_url(url: str) -> None:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as error:
        raise UpdateError("The update server returned an invalid URL.") from error
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme.lower() != "https"
        or host not in ALLOWED_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or not parsed.path.startswith("/")
    ):
        raise UpdateError("Refusing update traffic outside GitHub HTTPS hosts.")


def _github_asset_url(tag: str, asset: str) -> str:
    if not ASSET_RE.fullmatch(tag) or not ASSET_RE.fullmatch(asset):
        raise UpdateError("Invalid release asset name.")
    return f"https://github.com/{REPO}/releases/download/{tag}/{asset}"


def verify_manifest_signature(
    manifest_bytes: bytes,
    signature_bytes: bytes,
    public_key_b64: str = PUBLIC_KEY_B64,
) -> None:
    if not manifest_bytes or len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise UpdateError("The update manifest has an invalid size.")
    if not signature_bytes or len(signature_bytes) > MAX_SIGNATURE_BYTES:
        raise UpdateError("The update manifest signature has an invalid size.")
    # Imported lazily so cryptography's native extension is not loaded during
    # startup; the first background/manual update check loads the maintained,
    # audited Ed25519 implementation bundled with the app.
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
        signature = base64.b64decode(signature_bytes.strip(), validate=True)
        key.verify(signature, manifest_bytes)
    except (ValueError, binascii.Error, InvalidSignature) as error:
        raise UpdateError("The update manifest signature is invalid.") from error


def validate_manifest(
    manifest_bytes: bytes,
    signature_bytes: bytes,
    *,
    public_key_b64: str = PUBLIC_KEY_B64,
    expected_tag: str | None = None,
) -> dict[str, Any]:
    verify_manifest_signature(manifest_bytes, signature_bytes, public_key_b64)
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise UpdateError("The update manifest is not valid JSON.") from error
    if not isinstance(manifest, dict):
        raise UpdateError("The update manifest must be a JSON object.")
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise UpdateError("Unsupported update manifest schema.")
    if manifest.get("product") != PRODUCT or manifest.get("channel") != CHANNEL:
        raise UpdateError("The update manifest is for a different product or channel.")
    if manifest.get("platform") != PLATFORM:
        raise UpdateError("The update package is not for Windows x64.")

    version = parse_semver(manifest.get("version"))  # validates string type too
    version_text = normalize_version(manifest["version"])
    tag = manifest.get("tag")
    if tag != f"v{version_text}":
        raise UpdateError("The update manifest version and tag do not match.")
    if expected_tag is not None and tag != expected_tag:
        raise UpdateError("The update manifest does not match the published release tag.")
    asset = manifest.get("asset")
    if asset != f"JobTracker-Windows-x64-{version_text}.zip":
        raise UpdateError("The update package name does not match this version.")
    sha256 = manifest.get("sha256")
    if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
        raise UpdateError("The update manifest has an invalid SHA-256 digest.")
    size = manifest.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0 or size > MAX_ARCHIVE_BYTES:
        raise UpdateError("The update manifest has an invalid package size.")
    release_url = manifest.get("release_url")
    if release_url != f"{RELEASES_URL}/tag/{tag}":
        raise UpdateError("The update manifest points to an unexpected release URL.")
    published_at = manifest.get("published_at", "")
    if not isinstance(published_at, str) or len(published_at) > 64:
        raise UpdateError("The update manifest has an invalid publication date.")
    return {
        "schema": MANIFEST_SCHEMA,
        "product": PRODUCT,
        "channel": CHANNEL,
        "version": version_text,
        "tag": tag,
        "platform": PLATFORM,
        "asset": asset,
        "sha256": sha256,
        "size": size,
        "release_url": release_url,
        "published_at": published_at,
    }


def _request_small(
    client: "httpx.Client",
    url: str,
    *,
    max_bytes: int,
    headers: dict[str, str],
) -> bytes:
    current = url
    for _ in range(6):
        _validate_https_url(current)
        try:
            response = client.get(current, headers=headers, follow_redirects=False)
        except UpdateError:
            raise
        except Exception as error:
            raise UpdateError("Could not reach GitHub. Check your internet connection and try again.") from error
        if response.status_code in REDIRECT_STATUSES:
            location = response.headers.get("location")
            if not location:
                raise UpdateError("The update server returned an invalid redirect.")
            current = urljoin(current, location)
            continue
        if response.status_code == 404:
            raise UpdateError("No stable update is available yet.")
        if response.status_code in {403, 429}:
            raise UpdateError("GitHub limited update checks right now. Try again later.")
        if response.status_code != 200:
            raise UpdateError(f"GitHub returned HTTP {response.status_code} while checking for updates.")
        content = response.content
        if len(content) > max_bytes:
            raise UpdateError("The update response was larger than expected.")
        return content
    raise UpdateError("Too many redirects while contacting GitHub.")


def _find_asset(release: dict[str, Any], name: str) -> dict[str, Any]:
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("The GitHub release has no assets.")
    matches = [item for item in assets if isinstance(item, dict) and item.get("name") == name]
    if len(matches) != 1:
        raise UpdateError(f"The GitHub release is missing the {name} asset.")
    asset = matches[0]
    if asset.get("state") not in {"uploaded", "open"}:
        raise UpdateError(f"The {name} asset is not ready for download.")
    return asset


def resolve_latest_update(
    client: httpx.Client,
    current_version: str,
    *,
    public_key_b64: str = PUBLIC_KEY_B64,
    api_url: str = LATEST_RELEASE_API,
) -> UpdateCandidate | None:
    """Return a verified candidate newer than ``current_version`` or ``None``."""
    api_headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"JobAppliesTracker-Updater/{normalize_version(current_version)}",
    }
    try:
        raw_release = _request_small(client, api_url, max_bytes=MAX_API_BYTES, headers=api_headers)
    except UpdateError as error:
        if str(error) == "No stable update is available yet.":
            return None
        raise
    try:
        release = json.loads(raw_release.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise UpdateError("GitHub returned an unreadable release description.") from error
    if not isinstance(release, dict):
        raise UpdateError("GitHub returned an unexpected release description.")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise UpdateError("Only stable releases can be installed.")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v") or not SEMVER_RE.fullmatch(tag[1:]):
        raise UpdateError("The latest release is not a stable version.")
    version = tag[1:]
    expected_release_url = f"{RELEASES_URL}/tag/{tag}"
    if release.get("html_url") != expected_release_url:
        raise UpdateError("The GitHub release points to an unexpected URL.")
    api_release_url = release.get("url")
    if api_release_url is not None:
        if not isinstance(api_release_url, str) or not api_release_url.startswith(
            f"{GITHUB_API_URL}/repos/{REPO}/releases/"
        ):
            raise UpdateError("The GitHub release belongs to an unexpected repository.")

    manifest_asset = _find_asset(release, MANIFEST_ASSET)
    signature_asset = _find_asset(release, SIGNATURE_ASSET)
    manifest_url = _github_asset_url(tag, MANIFEST_ASSET)
    signature_url = _github_asset_url(tag, SIGNATURE_ASSET)
    if (
        manifest_asset.get("browser_download_url") != manifest_url
        or signature_asset.get("browser_download_url") != signature_url
    ):
        raise UpdateError("The GitHub release asset URLs are not from this repository.")

    download_headers = {"User-Agent": api_headers["User-Agent"], "Accept": "application/octet-stream"}
    manifest_bytes = _request_small(client, manifest_url, max_bytes=MAX_MANIFEST_BYTES, headers=download_headers)
    signature_bytes = _request_small(client, signature_url, max_bytes=MAX_SIGNATURE_BYTES, headers=download_headers)
    manifest = validate_manifest(
        manifest_bytes,
        signature_bytes,
        public_key_b64=public_key_b64,
        expected_tag=tag,
    )

    payload_asset = _find_asset(release, manifest["asset"])
    if payload_asset.get("browser_download_url") != _github_asset_url(tag, manifest["asset"]):
        raise UpdateError("The update package URL is not from this repository.")
    reported_size = payload_asset.get("size")
    if isinstance(reported_size, int) and not isinstance(reported_size, bool) and reported_size != manifest["size"]:
        raise UpdateError("The release package size does not match the signed manifest.")
    digest = payload_asset.get("digest")
    if isinstance(digest, str) and digest.startswith("sha256:"):
        if not hmac.compare_digest(digest[7:].lower(), manifest["sha256"]):
            raise UpdateError("The release package digest does not match the signed manifest.")

    candidate = UpdateCandidate(
        version=manifest["version"],
        tag=manifest["tag"],
        asset=manifest["asset"],
        sha256=manifest["sha256"],
        size=manifest["size"],
        release_url=manifest["release_url"],
        published_at=manifest["published_at"] or str(release.get("published_at") or ""),
        manifest_bytes=manifest_bytes,
        signature_bytes=signature_bytes,
    )
    if not is_newer_version(candidate.version, current_version):
        return None
    return candidate


def check_summary(current_version: str, candidate: UpdateCandidate | None) -> dict[str, Any]:
    if candidate is None:
        return {
            "current_version": normalize_version(current_version),
            "latest_version": normalize_version(current_version),
            "update_available": False,
            "release_url": LATEST_RELEASE_URL,
            "tag": None,
            "asset": None,
            "sha256": None,
            "size": None,
            "published_at": None,
        }
    return {
        "current_version": normalize_version(current_version),
        "latest_version": candidate.version,
        "update_available": True,
        "release_url": candidate.release_url,
        "tag": candidate.tag,
        "asset": candidate.asset,
        "sha256": candidate.sha256,
        "size": candidate.size,
        "published_at": candidate.published_at or None,
    }


def _download_package(
    client: "httpx.Client",
    url: str,
    destination: Path,
    *,
    expected_size: int,
    expected_sha256: str,
    progress: Callable[[int, int], None] | None = None,
) -> None:
    current = url
    headers = {
        "User-Agent": "JobAppliesTracker-Updater",
        "Accept": "application/octet-stream",
    }
    for _ in range(6):
        _validate_https_url(current)
        try:
            with client.stream("GET", current, headers=headers, follow_redirects=False) as response:
                if response.status_code in REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise UpdateError("The download server returned an invalid redirect.")
                    current = urljoin(current, location)
                    continue
                if response.status_code != 200:
                    raise UpdateError(f"The update download failed (HTTP {response.status_code}).")
                total = 0
                digest = hashlib.sha256()
                with destination.open("wb") as handle:
                    for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > expected_size or total > MAX_ARCHIVE_BYTES:
                            raise UpdateError("The downloaded update is larger than the signed manifest declares.")
                        handle.write(chunk)
                        digest.update(chunk)
                        if progress is not None:
                            progress(total, expected_size)
                if total != expected_size:
                    raise UpdateError("The downloaded update size does not match the signed manifest.")
                if not hmac.compare_digest(digest.hexdigest(), expected_sha256):
                    raise UpdateError("The downloaded update failed integrity verification (SHA-256 mismatch).")
                return
        except UpdateError:
            raise
        except Exception as error:
            raise UpdateError("The update download was interrupted. Check your connection and try again.") from error
    raise UpdateError("Too many redirects while downloading the update.")


def _validate_and_extract_archive(
    archive_path: Path,
    destination: Path,
    manifest: dict[str, Any],
) -> None:
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as error:
        raise UpdateError("The update package is not a valid ZIP archive.") from error

    with archive:
        infos = archive.infolist()
        if not infos:
            raise UpdateError("The update package is empty.")
        if len(infos) > MAX_ENTRIES:
            raise UpdateError("The update package contains too many files.")
        seen: set[str] = set()
        planned: list[tuple[zipfile.ZipInfo, str]] = []
        declared_total = 0
        for info in infos:
            name = info.filename
            if "\x00" in name or "\\" in name:
                raise UpdateError("The update package contains an unsafe path.")
            if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
                raise UpdateError("The update package contains an absolute path.")
            if info.flag_bits & 0x1:
                raise UpdateError("Encrypted update entries are not allowed.")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise UpdateError("Symbolic links are not allowed in update packages.")
            is_dir = name.endswith("/")
            raw = name.rstrip("/")
            parts = raw.split("/")
            if not raw or any(part in {"", ".", ".."} for part in parts):
                raise UpdateError("The update package contains an unsafe path.")
            if parts[0] != PACKAGE_ROOT:
                raise UpdateError("The update package has an unexpected folder layout.")
            relative = "/".join(parts[1:])
            if not relative:
                if not is_dir:
                    raise UpdateError("The update package has an unexpected root entry.")
                continue
            folded = relative.casefold()
            if folded in seen:
                raise UpdateError("The update package contains duplicate entries.")
            seen.add(folded)
            if is_dir:
                continue
            if not (
                relative in ALLOWED_ROOT_FILES
                or relative == "app"
                or relative.startswith("app/")
            ):
                raise UpdateError("The update package contains files outside the application folder.")
            lower_parts = [part.casefold() for part in parts[1:]]
            if (
                "data" in lower_parts
                or "storage" in lower_parts
                or ".env" in lower_parts
                or any(part.endswith((".db", ".sqlite", ".sqlite3", ".pyc")) for part in lower_parts)
                or any(part == "__pycache__" for part in lower_parts)
            ):
                raise UpdateError("The update package must not contain user data or development files.")
            if info.file_size < 0 or info.file_size > MAX_SINGLE_ENTRY_BYTES:
                raise UpdateError("The update package contains an oversized file.")
            declared_total += info.file_size
            if declared_total > MAX_EXTRACTED_BYTES:
                raise UpdateError("The update package expands beyond the allowed size.")
            planned.append((info, relative))

        destination.mkdir(parents=True, exist_ok=False)
        extracted_total = 0
        root_resolved = destination.resolve()
        try:
            for info, relative in planned:
                target = (destination / relative).resolve()
                if target != root_resolved and root_resolved not in target.parents:
                    raise UpdateError("The update package contains an unsafe path.")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info, "r") as source, target.open("wb") as output:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        extracted_total += len(chunk)
                        if extracted_total > MAX_EXTRACTED_BYTES or extracted_total > declared_total:
                            raise UpdateError("The update package expands beyond the allowed size.")
                        output.write(chunk)
        except UpdateError:
            shutil.rmtree(destination, ignore_errors=True)
            raise
        except (OSError, zipfile.BadZipFile, RuntimeError) as error:
            shutil.rmtree(destination, ignore_errors=True)
            raise UpdateError("The update package could not be extracted safely.") from error

    _validate_extracted_layout(destination, manifest)


def _validate_extracted_layout(payload: Path, manifest: dict[str, Any]) -> None:
    frontend = payload / "app" / "frontend"
    static_frontend = (frontend / "dashboard.html").is_file()
    required_windows = [
        payload / "JobTracker.exe",
        payload / "app" / "backend" / "jat-backend.exe",
    ]
    if not static_frontend:
        # Packages up to v0.3.0 shipped a Node standalone frontend.
        required_windows.append(frontend / "node.exe")
    for executable in required_windows:
        if not executable.is_file() or executable.stat().st_size < 10_000:
            raise UpdateError("The update package is missing a required executable.")
        with executable.open("rb") as handle:
            if handle.read(2) != b"MZ":
                raise UpdateError("The update package contains an invalid Windows executable.")

    if static_frontend:
        if not (frontend / "_next" / "static").is_dir():
            raise UpdateError("The update package is incomplete.")
        required_files = [payload / "app" / "config.example.env"]
    else:
        required_files = [
            frontend / "server.js",
            frontend / "apps" / "web" / ".next" / "BUILD_ID",
            payload / "app" / "config.example.env",
        ]
    for required in required_files:
        if not required.is_file():
            raise UpdateError("The update package is incomplete.")

    version_file = payload / "app" / "version.json"
    try:
        version_payload = json.loads(version_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UpdateError("The update package has no valid version metadata.") from error
    if not isinstance(version_payload, dict):
        raise UpdateError("The update package has invalid version metadata.")
    if normalize_version(str(version_payload.get("version", ""))) != manifest["version"]:
        raise UpdateError("The update package version does not match the signed manifest.")
    if version_payload.get("platform") != PLATFORM:
        raise UpdateError("The update package platform does not match this installer.")


def stage_verified_archive(
    archive_path: Path,
    manifest_bytes: bytes,
    signature_bytes: bytes,
    data_dir: Path,
    *,
    public_key_b64: str = PUBLIC_KEY_B64,
    progress: Callable[[str, int], None] | None = None,
) -> tuple[dict[str, Any], Path]:
    """Verify a local downloaded archive and stage its payload for the launcher."""
    manifest = validate_manifest(manifest_bytes, signature_bytes, public_key_b64=public_key_b64)
    try:
        archive_size = archive_path.stat().st_size
    except OSError as error:
        raise UpdateError("The downloaded update file is missing.") from error
    if archive_size != manifest["size"]:
        raise UpdateError("The update package size does not match the signed manifest.")
    digest = hashlib.sha256()
    with archive_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if not hmac.compare_digest(digest.hexdigest(), manifest["sha256"]):
        raise UpdateError("The update package failed integrity verification (SHA-256 mismatch).")
    return stage_archive_with_manifest(archive_path, manifest, data_dir, progress=progress)


def stage_archive_with_manifest(
    archive_path: Path,
    manifest: dict[str, Any],
    data_dir: Path,
    *,
    progress: Callable[[str, int], None] | None = None,
) -> tuple[dict[str, Any], Path]:
    updates_dir = data_dir / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    version = manifest["version"]
    if progress is not None:
        progress("verifying", 0)
    temporary = Path(tempfile.mkdtemp(prefix=f".stage-{version}-", dir=updates_dir))
    try:
        payload = temporary / "payload"
        _validate_and_extract_archive(archive_path, payload, manifest)
        if progress is not None:
            progress("verifying", 100)
        ready = {
            "version": version,
            "tag": manifest["tag"],
            "asset": manifest["asset"],
            "sha256": manifest["sha256"],
            "size": manifest["size"],
            "staged_at": utc_now(),
        }
        (temporary / "ready.json").write_text(json.dumps(ready, indent=2), encoding="utf-8")
        final_stage = updates_dir / version
        if final_stage.exists():
            shutil.rmtree(final_stage)
        os.replace(temporary, final_stage)
        return manifest, final_stage
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def request_apply(
    manifest: dict[str, Any],
    stage_dir: Path,
    *,
    data_dir: Path | None = None,
) -> Path:
    root_dir = data_dir if data_dir is not None else bundled_data_dir()
    if root_dir is None:
        raise UpdateError("Automatic updates only apply to the portable Windows app.")
    update_dir = root_dir / "update"
    update_dir.mkdir(parents=True, exist_ok=True)
    request = {
        "version": manifest["version"],
        "tag": manifest["tag"],
        "asset": manifest["asset"],
        "sha256": manifest["sha256"],
        "stage": str(stage_dir.resolve()),
        "requested_at": utc_now(),
    }
    destination = update_dir / "apply-request.json"
    temporary = update_dir / f".apply-request-{os.getpid()}.tmp"
    temporary.write_text(json.dumps(request, indent=2), encoding="utf-8")
    os.replace(temporary, destination)
    return destination


def download_and_stage(
    client: "httpx.Client",
    current_version: str,
    candidate: UpdateCandidate,
    data_dir: Path,
    *,
    public_key_b64: str = PUBLIC_KEY_B64,
    progress: Callable[[str, int], None] | None = None,
) -> tuple[dict[str, Any], Path]:
    if not is_newer_version(candidate.version, current_version):
        raise UpdateError("This update would not upgrade the installed version. Downgrades are blocked.")
    manifest = validate_manifest(
        candidate.manifest_bytes,
        candidate.signature_bytes,
        public_key_b64=public_key_b64,
        expected_tag=candidate.tag,
    )
    if manifest["version"] != candidate.version or manifest["sha256"] != candidate.sha256 or manifest["size"] != candidate.size:
        raise UpdateError("The update metadata changed after verification. Check for updates again.")

    updates_dir = data_dir / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    temp_zip = updates_dir / f".download-{candidate.version}-{os.getpid()}.zip.part"
    try:
        if progress is not None:
            progress("downloading", 0)
        _download_package(
            client,
            _github_asset_url(candidate.tag, candidate.asset),
            temp_zip,
            expected_size=candidate.size,
            expected_sha256=candidate.sha256,
            progress=(lambda done, total: progress("downloading", int(done * 55 / max(total, 1)))) if progress else None,
        )
        if progress is not None:
            progress("verifying", 55)
        manifest, stage_dir = stage_verified_archive(
            temp_zip,
            candidate.manifest_bytes,
            candidate.signature_bytes,
            data_dir,
            public_key_b64=public_key_b64,
            progress=(lambda phase, pct: progress("verifying", 55 + int(pct * 45 / 100))) if progress else None,
        )
        return manifest, stage_dir
    finally:
        try:
            temp_zip.unlink(missing_ok=True)
        except OSError:
            pass


class UpdateManager:
    """Non-blocking update state shared by the API and the background checker."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._check_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._candidate: UpdateCandidate | None = None
        self._stop = threading.Event()
        self._started = False
        self._http = None
        self._state: dict[str, Any] = {
            "status": "idle",
            "message": "",
            "error": None,
            "latest_version": None,
            "update_available": False,
            "release_url": LATEST_RELEASE_URL,
            "tag": None,
            "asset": None,
            "sha256": None,
            "size": None,
            "published_at": None,
            "progress": 0,
            "last_checked": None,
            "checking": False,
            "installing": False,
        }

    @property
    def portable(self) -> bool:
        app_root = os.environ.get("JOBAPPLIES_APP_ROOT", "").strip()
        return bool(app_root) and bundled_data_dir() is not None

    def _get_http(self):
        if self._http is None:
            self._http = _StdlibClient(timeout=20.0, connect_timeout=10.0)
        return self._http

    def _current_version(self) -> str:
        return normalize_version(get_app_version())

    def status(self) -> dict[str, Any]:
        with self._lock:
            payload = dict(self._state)
            payload["current_version"] = self._current_version()
            payload["portable"] = self.portable
            payload["releases_url"] = RELEASES_URL
            payload["manual_update_url"] = LATEST_RELEASE_URL
            payload["platform"] = PLATFORM
            return payload

    def _set(self, **changes: Any) -> None:
        with self._lock:
            self._state.update(changes)

    def start_background(self) -> None:
        if self._started or not self.portable:
            return
        if os.environ.get("JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK", "").strip() == "1":
            return
        self._started = True
        thread = threading.Thread(target=self._auto_loop, name="jobtracker-update-check", daemon=True)
        thread.start()

    def _auto_loop(self) -> None:
        if self._stop.wait(1.5):
            return
        while not self._stop.is_set():
            try:
                self.check()
            except Exception:
                pass
            if self._stop.wait(CHECK_INTERVAL_SECONDS):
                return

    def check(self) -> dict[str, Any]:
        if not self._check_lock.acquire(blocking=False):
            return self.status()
        try:
            current = self._current_version()
            self._set(
                status="checking",
                message="Checking GitHub for updates…",
                error=None,
                checking=True,
                installing=False,
                progress=0,
            )
            try:
                candidate = resolve_latest_update(self._get_http(), current)
                summary = check_summary(current, candidate)
                with self._lock:
                    self._candidate = candidate
                    self._state.update(summary)
                    self._state.update({
                        "checking": False,
                        "installing": False,
                        "error": None,
                        "progress": 0,
                        "last_checked": utc_now(),
                        "status": "available" if candidate is not None else "up_to_date",
                        "message": (
                            f"Version {candidate.version} is available."
                            if candidate is not None
                            else "You're using the latest version."
                        ),
                    })
            except UpdateError as error:
                with self._lock:
                    self._state.update({
                        "status": "error",
                        "checking": False,
                        "installing": False,
                        "error": str(error),
                        "message": str(error),
                        "last_checked": utc_now(),
                    })
            except Exception:
                with self._lock:
                    self._state.update({
                        "status": "error",
                        "checking": False,
                        "installing": False,
                        "error": "Could not check for updates right now.",
                        "message": "Could not check for updates right now.",
                        "last_checked": utc_now(),
                    })
            return self.status()
        finally:
            self._check_lock.release()

    def install_async(self) -> dict[str, Any]:
        if not self.portable:
            raise UpdateError("Automatic updates only apply to the portable Windows app.")
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                raise UpdateError("An update is already in progress.")
            if self._candidate is None or not self._state.get("update_available"):
                raise UpdateError("Check for updates before installing.")
            if self._state.get("status") in {"downloading", "verifying", "restarting"}:
                raise UpdateError("An update is already in progress.")
            candidate = self._candidate
            current = self._current_version()
            if not is_newer_version(candidate.version, current):
                raise UpdateError("This update would not upgrade the installed version. Downgrades are blocked.")
            self._state.update({
                "status": "downloading",
                "installing": True,
                "checking": False,
                "error": None,
                "progress": 0,
                "message": f"Downloading version {candidate.version}…",
            })
            self._worker = threading.Thread(
                target=self._install_worker,
                args=(candidate, current),
                name="jobtracker-update-install",
                daemon=True,
            )
            self._worker.start()
            return self.status()

    def _install_worker(self, candidate: UpdateCandidate, current: str) -> None:
        data_dir = bundled_data_dir()
        if data_dir is None:
            self._set(status="error", installing=False, error="Update data folder is unavailable.")
            return

        def progress(phase: str, percent: int) -> None:
            if phase == "downloading":
                self._set(status="downloading", progress=max(0, min(55, percent)), message=f"Downloading version {candidate.version}…")
            elif phase == "verifying":
                self._set(status="verifying", progress=max(55, min(99, percent)), message=f"Verifying and preparing version {candidate.version}…")

        try:
            manifest, stage_dir = download_and_stage(
                self._get_http(),
                current,
                candidate,
                data_dir,
                progress=progress,
            )
            request_apply(manifest, stage_dir, data_dir=data_dir)
            self._set(
                status="restarting",
                installing=False,
                progress=100,
                message=f"Version {candidate.version} is ready. Restarting JobTracker…",
                error=None,
            )
        except UpdateError as error:
            self._set(status="error", installing=False, error=str(error), message=str(error))
        except Exception:
            self._set(
                status="error",
                installing=False,
                error="The update could not be installed. Your current version and data are unchanged.",
                message="The update could not be installed. Your current version and data are unchanged.",
            )

    def shutdown(self) -> None:
        self._stop.set()
        try:
            if self._http is not None:
                self._http.close()
        except Exception:
            pass


updater_manager = UpdateManager()
