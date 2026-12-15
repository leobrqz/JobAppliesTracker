import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.services import updater
from app.services.updater import UpdateError

ROOT = "JobTracker-Windows-x64"


def _keypair():
    key = Ed25519PrivateKey.generate()
    public = base64.b64encode(
        key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode("ascii")
    return key, public


def _sign(key, payload: bytes) -> bytes:
    return base64.b64encode(key.sign(payload)) + b"\n"


def _manifest(version="9.9.9", **overrides):
    payload = {
        "schema": 1,
        "product": "jobappliestracker",
        "channel": "stable",
        "version": version,
        "tag": f"v{version}",
        "platform": "windows-x64",
        "asset": f"JobTracker-Windows-x64-{version}.zip",
        "sha256": "a" * 64,
        "size": 1234,
        "published_at": "2026-12-14T00:00:00Z",
        "release_url": f"https://github.com/leobrqz/JobAppliesTracker/releases/tag/v{version}",
    }
    payload.update(overrides)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return payload, data


def _signed_manifest(version="9.9.9", **overrides):
    key, public = _keypair()
    manifest, data = _manifest(version, **overrides)
    return manifest, data, _sign(key, data), public, key


def _build_package_zip(version="9.9.9", *, prefix=ROOT, entries=None, version_payload=None):
    if entries is None:
        config = {
            "version": version,
            "platform": "windows-x64",
            "tag": f"v{version}",
        }
        if version_payload is not None:
            config.update(version_payload)
        entries = {
            f"{prefix}/JobTracker.exe": b"MZ" + b"\0" * 12000,
            f"{prefix}/README.md": b"readme",
            f"{prefix}/LICENSE": b"license",
            f"{prefix}/app/config.example.env": b"OPENAI_API_KEY=\n",
            f"{prefix}/app/version.json": json.dumps(config).encode("utf-8"),
            f"{prefix}/app/backend/jat-backend.exe": b"MZ" + b"\0" * 12000,
            f"{prefix}/app/frontend/node.exe": b"MZ" + b"\0" * 12000,
            f"{prefix}/app/frontend/server.js": b'import "./apps/web/server.js";\n',
            f"{prefix}/app/frontend/apps/web/.next/BUILD_ID": b"build-id",
        }
    buffer = io.BytesIO()
    pairs = entries.items() if isinstance(entries, dict) else entries
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in pairs:
            archive.writestr(name, content)
    return buffer.getvalue()


def _signed_candidate(version="9.9.9", zip_bytes=None):
    key, public = _keypair()
    if zip_bytes is None:
        zip_bytes = _build_package_zip(version)
    manifest, data = _manifest(
        version,
        sha256=hashlib.sha256(zip_bytes).hexdigest(),
        size=len(zip_bytes),
    )
    signature = _sign(key, data)
    candidate = updater.UpdateCandidate(
        version=version,
        tag=f"v{version}",
        asset=manifest["asset"],
        sha256=manifest["sha256"],
        size=manifest["size"],
        release_url=manifest["release_url"],
        published_at=manifest["published_at"],
        manifest_bytes=data,
        signature_bytes=signature,
    )
    return candidate, data, signature, public


def _release_json(version="9.9.9", *, zip_bytes=None, **overrides):
    if zip_bytes is None:
        zip_bytes = _build_package_zip(version)
    tag = f"v{version}"
    asset = f"JobTracker-Windows-x64-{version}.zip"
    release = {
        "draft": False,
        "prerelease": False,
        "tag_name": tag,
        "html_url": f"https://github.com/leobrqz/JobAppliesTracker/releases/tag/{tag}",
        "url": "https://api.github.com/repos/leobrqz/JobAppliesTracker/releases/1",
        "published_at": "2026-12-14T00:00:00Z",
        "assets": [
            {
                "name": updater.MANIFEST_ASSET,
                "state": "uploaded",
                "browser_download_url": f"https://github.com/leobrqz/JobAppliesTracker/releases/download/{tag}/{updater.MANIFEST_ASSET}",
            },
            {
                "name": updater.SIGNATURE_ASSET,
                "state": "uploaded",
                "browser_download_url": f"https://github.com/leobrqz/JobAppliesTracker/releases/download/{tag}/{updater.SIGNATURE_ASSET}",
            },
            {
                "name": asset,
                "state": "uploaded",
                "size": len(zip_bytes),
                "digest": "sha256:" + hashlib.sha256(zip_bytes).hexdigest(),
                "browser_download_url": f"https://github.com/leobrqz/JobAppliesTracker/releases/download/{tag}/{asset}",
            },
        ],
    }
    release.update(overrides)
    return release


def _mock_client(routes):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url not in routes:
            return httpx.Response(404, json={"message": "not found"})
        value = routes[url]
        if callable(value):
            return value(request)
        if isinstance(value, httpx.Response):
            return value
        return httpx.Response(200, content=value)

    return httpx.MockTransport(handler)


def _resolve_routes(key, public, version="9.9.9", zip_bytes=None, release=None):
    if zip_bytes is None:
        zip_bytes = _build_package_zip(version)
    manifest, data = _manifest(
        version,
        sha256=hashlib.sha256(zip_bytes).hexdigest(),
        size=len(zip_bytes),
    )
    signature = _sign(key, data)
    tag = f"v{version}"
    release = release if release is not None else _release_json(version, zip_bytes=zip_bytes)
    routes = {
        updater.LATEST_RELEASE_API: json.dumps(release).encode("utf-8"),
        f"https://github.com/leobrqz/JobAppliesTracker/releases/download/{tag}/{updater.MANIFEST_ASSET}": data,
        f"https://github.com/leobrqz/JobAppliesTracker/releases/download/{tag}/{updater.SIGNATURE_ASSET}": signature,
        f"https://github.com/leobrqz/JobAppliesTracker/releases/download/{tag}/JobTracker-Windows-x64-{version}.zip": zip_bytes,
    }
    return routes


def test_stable_semver_and_no_downgrade_helpers():
    assert updater.parse_semver("v0.3.0") == (0, 3, 0)
    assert updater.is_newer_version("0.3.0", "0.2.9")
    assert not updater.is_newer_version("0.3.0", "0.3.0")
    assert not updater.is_newer_version("0.2.9", "0.3.0")
    for bad in ("0.3", "0.3.0-beta.1", "01.2.3", "latest", ""):
        with pytest.raises(UpdateError):
            updater.parse_semver(bad)


def test_manifest_signature_and_validation_fields():
    manifest, data, signature, public, key = _signed_manifest()
    validated = updater.validate_manifest(data, signature, public_key_b64=public, expected_tag="v9.9.9")
    assert validated["version"] == "9.9.9"
    assert validated["sha256"] == "a" * 64

    with pytest.raises(UpdateError, match="signature"):
        updater.validate_manifest(data + b" ", signature, public_key_b64=public)
    with pytest.raises(UpdateError, match="signature"):
        updater.validate_manifest(data, _sign(key, b"other"), public_key_b64=public)
    with pytest.raises(UpdateError, match="signature"):
        updater.validate_manifest(data, b"not-base64", public_key_b64=public)
    with pytest.raises(UpdateError, match="published release tag"):
        updater.validate_manifest(data, signature, public_key_b64=public, expected_tag="v9.9.8")

    invalid_overrides = [
        {"product": "other"},
        {"channel": "beta"},
        {"platform": "linux-x64"},
        {"version": "9.9.9-beta.1", "tag": "v9.9.9-beta.1"},
        {"tag": "v1.2.3"},
        {"asset": "other.zip"},
        {"sha256": "not-a-hash"},
        {"size": 0},
        {"size": True},
        {"release_url": "https://evil.example/release"},
        {"schema": 2},
    ]
    for overrides in invalid_overrides:
        bad_key, bad_public = _keypair()
        _, bad_data = _manifest(**overrides)
        with pytest.raises(UpdateError):
            updater.validate_manifest(bad_data, _sign(bad_key, bad_data), public_key_b64=bad_public)


def test_resolve_latest_update_valid_and_up_to_date():
    key, public = _keypair()
    routes = _resolve_routes(key, public)
    client = httpx.Client(transport=_mock_client(routes), follow_redirects=False)
    candidate = updater.resolve_latest_update(client, "0.3.0", public_key_b64=public)
    assert candidate is not None
    assert candidate.version == "9.9.9"
    assert candidate.tag == "v9.9.9"
    assert candidate.asset == "JobTracker-Windows-x64-9.9.9.zip"
    assert candidate.size == len(_build_package_zip("9.9.9"))
    assert updater.resolve_latest_update(client, "9.9.9", public_key_b64=public) is None
    assert updater.resolve_latest_update(client, "10.0.0", public_key_b64=public) is None


@pytest.mark.parametrize(
    "mutation",
    [
        {"draft": True},
        {"prerelease": True},
        {"tag_name": "v9.9.9-beta.1"},
        {"html_url": "https://github.com/someone/else/releases/tag/v9.9.9"},
        {"url": "https://api.github.com/repos/someone/else/releases/1"},
    ],
)
def test_resolve_rejects_unstable_or_foreign_releases(mutation):
    key, public = _keypair()
    release = _release_json()
    release.update(mutation)
    routes = _resolve_routes(key, public, release=release)
    client = httpx.Client(transport=_mock_client(routes), follow_redirects=False)
    with pytest.raises(UpdateError):
        updater.resolve_latest_update(client, "0.3.0", public_key_b64=public)


def test_resolve_rejects_tampered_manifest_bad_asset_url_and_foreign_redirect():
    key, public = _keypair()
    routes = _resolve_routes(key, public)
    manifest_url = f"https://github.com/leobrqz/JobAppliesTracker/releases/download/v9.9.9/{updater.MANIFEST_ASSET}"
    signature_url = f"https://github.com/leobrqz/JobAppliesTracker/releases/download/v9.9.9/{updater.SIGNATURE_ASSET}"

    tampered = dict(routes)
    tampered[manifest_url] = routes[manifest_url] + b" "
    client = httpx.Client(transport=_mock_client(tampered), follow_redirects=False)
    with pytest.raises(UpdateError, match="signature"):
        updater.resolve_latest_update(client, "0.3.0", public_key_b64=public)

    bad_asset = _release_json()
    bad_asset["assets"][0]["browser_download_url"] = "https://evil.example/manifest.json"
    client = httpx.Client(transport=_mock_client(_resolve_routes(key, public, release=bad_asset)), follow_redirects=False)
    with pytest.raises(UpdateError):
        updater.resolve_latest_update(client, "0.3.0", public_key_b64=public)

    redirected = dict(routes)
    redirected[manifest_url] = httpx.Response(302, headers={"location": "https://evil.example/manifest.json"})
    client = httpx.Client(transport=_mock_client(redirected), follow_redirects=False)
    with pytest.raises(UpdateError, match="GitHub HTTPS"):
        updater.resolve_latest_update(client, "0.3.0", public_key_b64=public)

    redirected_ok = dict(routes)
    redirected_ok[signature_url] = httpx.Response(
        302,
        headers={
            "location": "https://release-assets.githubusercontent.com/github-production-release-asset/1/sig"
        },
    )
    redirected_ok["https://release-assets.githubusercontent.com/github-production-release-asset/1/sig"] = routes[signature_url]
    client = httpx.Client(transport=_mock_client(redirected_ok), follow_redirects=False)
    assert updater.resolve_latest_update(client, "0.3.0", public_key_b64=public) is not None


def test_resolve_handles_no_release_and_rate_limit():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    assert updater.resolve_latest_update(client, "0.3.0") is None

    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "rate limit"})

    client = httpx.Client(transport=httpx.MockTransport(limited), follow_redirects=False)
    with pytest.raises(UpdateError, match="limited"):
        updater.resolve_latest_update(client, "0.3.0")


def test_download_and_stage_valid_package_with_redirect_and_apply_request(tmp_path: Path):
    zip_bytes = _build_package_zip("9.9.9")
    signing_key, public = _keypair()
    manifest, manifest_bytes = _manifest(
        "9.9.9",
        sha256=hashlib.sha256(zip_bytes).hexdigest(),
        size=len(zip_bytes),
    )
    signature = _sign(signing_key, manifest_bytes)
    candidate = updater.UpdateCandidate(
        version="9.9.9",
        tag="v9.9.9",
        asset=manifest["asset"],
        sha256=manifest["sha256"],
        size=manifest["size"],
        release_url=manifest["release_url"],
        published_at=manifest["published_at"],
        manifest_bytes=manifest_bytes,
        signature_bytes=signature,
    )
    package_url = "https://github.com/leobrqz/JobAppliesTracker/releases/download/v9.9.9/JobTracker-Windows-x64-9.9.9.zip"
    final_url = "https://release-assets.githubusercontent.com/github-production-release-asset/1/pkg.zip"
    routes = {
        package_url: httpx.Response(302, headers={"location": final_url}),
        final_url: zip_bytes,
    }
    progress = []
    client = httpx.Client(transport=_mock_client(routes), follow_redirects=False)
    staged_manifest, stage_dir = updater.download_and_stage(
        client,
        "0.3.0",
        candidate,
        tmp_path,
        public_key_b64=public,
        progress=lambda phase, pct: progress.append((phase, pct)),
    )
    assert staged_manifest["version"] == "9.9.9"
    assert (stage_dir / "ready.json").is_file()
    assert (stage_dir / "payload" / "JobTracker.exe").read_bytes().startswith(b"MZ")
    assert json.loads((stage_dir / "payload" / "app" / "version.json").read_text())["version"] == "9.9.9"
    assert any(phase == "downloading" for phase, _ in progress)
    assert any(phase == "verifying" for phase, _ in progress)
    assert not list((tmp_path / "updates").glob(".download-*.zip.part"))

    request_path = updater.request_apply(staged_manifest, stage_dir, data_dir=tmp_path)
    request = json.loads(request_path.read_text(encoding="utf-8"))
    assert request["version"] == "9.9.9"
    assert request["sha256"] == candidate.sha256
    assert Path(request["stage"]) == stage_dir.resolve()


def test_download_rejects_tampered_archive_and_downgrade(tmp_path: Path):
    signing_key, public = _keypair()
    zip_bytes = _build_package_zip("9.9.9")
    manifest, manifest_bytes = _manifest(
        "9.9.9",
        sha256=hashlib.sha256(zip_bytes).hexdigest(),
        size=len(zip_bytes),
    )
    signature = _sign(signing_key, manifest_bytes)
    candidate = updater.UpdateCandidate(
        version="9.9.9",
        tag="v9.9.9",
        asset=manifest["asset"],
        sha256=manifest["sha256"],
        size=manifest["size"],
        release_url=manifest["release_url"],
        published_at=manifest["published_at"],
        manifest_bytes=manifest_bytes,
        signature_bytes=signature,
    )
    package_url = "https://github.com/leobrqz/JobAppliesTracker/releases/download/v9.9.9/JobTracker-Windows-x64-9.9.9.zip"

    tampered = bytearray(zip_bytes)
    tampered[-1] ^= 0xFF
    client = httpx.Client(transport=_mock_client({package_url: bytes(tampered)}), follow_redirects=False)
    with pytest.raises(UpdateError, match="SHA-256"):
        updater.download_and_stage(client, "0.3.0", candidate, tmp_path, public_key_b64=public)
    assert not list((tmp_path / "updates").glob("*.zip"))
    assert not (tmp_path / "updates" / "9.9.9").exists()

    client = httpx.Client(transport=_mock_client({package_url: zip_bytes[:100]}), follow_redirects=False)
    with pytest.raises(UpdateError, match="size"):
        updater.download_and_stage(client, "0.3.0", candidate, tmp_path, public_key_b64=public)

    client = httpx.Client(transport=_mock_client({package_url: zip_bytes}), follow_redirects=False)
    with pytest.raises(UpdateError, match="Downgrades are blocked"):
        updater.download_and_stage(client, "10.0.0", candidate, tmp_path, public_key_b64=public)
    with pytest.raises(UpdateError, match="Downgrades are blocked"):
        updater.download_and_stage(client, "9.9.9", candidate, tmp_path, public_key_b64=public)


def test_stage_rejects_tampered_signed_archive(tmp_path: Path):
    candidate, data, signature, public = _signed_candidate("9.9.9")
    bad = tmp_path / "bad.zip"
    good_zip = _build_package_zip("9.9.9")
    bad.write_bytes(good_zip + b"junk")
    with pytest.raises(UpdateError, match="size"):
        updater.stage_verified_archive(bad, data, signature, tmp_path, public_key_b64=public)
    bad.write_bytes(bytes([good_zip[0] ^ 0xFF]) + good_zip[1:])
    with pytest.raises(UpdateError, match="SHA-256"):
        updater.stage_verified_archive(bad, data, signature, tmp_path, public_key_b64=public)
    with pytest.raises(UpdateError, match="signature"):
        updater.stage_verified_archive(bad, data + b" ", signature, tmp_path, public_key_b64=public)


@pytest.mark.parametrize(
    "entries",
    [
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, f"{ROOT}/../evil.txt": b"x"},
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, "/evil.txt": b"x"},
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, f"{ROOT}\\evil.txt": b"x"},
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, "OtherRoot/evil.txt": b"x"},
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, f"{ROOT}/data/.env": b"SECRET=1"},
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, f"{ROOT}/app/jobappliestracker.db": b"db"},
        {f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000, f"{ROOT}/unknown.txt": b"x"},
    ],
)
def test_extraction_rejects_unsafe_or_foreign_entries(tmp_path: Path, entries):
    zip_bytes = _build_package_zip(entries=entries)
    archive = tmp_path / "evil.zip"
    archive.write_bytes(zip_bytes)
    manifest = {
        "version": "9.9.9",
        "tag": "v9.9.9",
        "asset": "JobTracker-Windows-x64-9.9.9.zip",
        "sha256": hashlib.sha256(zip_bytes).hexdigest(),
    }
    with pytest.raises(UpdateError):
        updater.stage_archive_with_manifest(archive, manifest, tmp_path / "data")
    assert not (tmp_path / "data" / "updates" / "9.9.9").exists()
    assert not (tmp_path / "evil.txt").exists()


def test_extraction_rejects_symlink_duplicate_and_invalid_payload(tmp_path: Path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo(f"{ROOT}/JobTracker.exe"), b"MZ" + b"0" * 12000)
        link = zipfile.ZipInfo(f"{ROOT}/app/link")
        link.external_attr = (0o120777 << 16)
        archive.writestr(link, "/etc/passwd")
    archive_path = tmp_path / "symlink.zip"
    archive_path.write_bytes(buffer.getvalue())
    manifest = {"version": "9.9.9", "tag": "v9.9.9", "asset": "a.zip", "sha256": "a" * 64}
    with pytest.raises(UpdateError, match="Symbolic"):
        updater.stage_archive_with_manifest(archive_path, manifest, tmp_path / "data")

    # Required files missing.
    zip_bytes = _build_package_zip(entries={f"{ROOT}/JobTracker.exe": b"MZ" + b"0" * 12000})
    archive_path.write_bytes(zip_bytes)
    with pytest.raises(UpdateError, match="missing|incomplete"):
        updater.stage_archive_with_manifest(archive_path, manifest, tmp_path / "data")

    # Version mismatch between payload metadata and signed manifest.
    zip_bytes = _build_package_zip("9.9.9", version_payload={"version": "1.0.0"})
    archive_path.write_bytes(zip_bytes)
    with pytest.raises(UpdateError, match="version does not match"):
        updater.stage_archive_with_manifest(archive_path, manifest, tmp_path / "data")

    # Wrong platform.
    zip_bytes = _build_package_zip("9.9.9", version_payload={"platform": "linux-x64"})
    archive_path.write_bytes(zip_bytes)
    with pytest.raises(UpdateError, match="platform"):
        updater.stage_archive_with_manifest(archive_path, manifest, tmp_path / "data")

    # Invalid executable signature.
    bad_entries = {
        f"{ROOT}/JobTracker.exe": b"XX" + b"0" * 12000,
        f"{ROOT}/app/config.example.env": b"",
        f"{ROOT}/app/version.json": json.dumps({"version": "9.9.9", "platform": "windows-x64"}).encode(),
        f"{ROOT}/app/backend/jat-backend.exe": b"MZ" + b"0" * 12000,
        f"{ROOT}/app/frontend/node.exe": b"MZ" + b"0" * 12000,
        f"{ROOT}/app/frontend/server.js": b"",
        f"{ROOT}/app/frontend/apps/web/.next/BUILD_ID": b"x",
    }
    zip_bytes = _build_package_zip(entries=bad_entries)
    archive_path.write_bytes(zip_bytes)
    with pytest.raises(UpdateError, match="Windows executable"):
        updater.stage_archive_with_manifest(archive_path, manifest, tmp_path / "data")


def test_extraction_rejects_duplicates_and_case_collisions(tmp_path: Path):
    zip_bytes = _build_package_zip(
        entries=[
            (f"{ROOT}/JobTracker.exe", b"MZ" + b"0" * 12000),
            (f"{ROOT}/app/version.json", b"{}"),
            (f"{ROOT}/APP/version.json", b"{}"),
        ]
    )
    archive = tmp_path / "dup.zip"
    archive.write_bytes(zip_bytes)
    manifest = {"version": "9.9.9", "tag": "v9.9.9", "asset": "a.zip", "sha256": "a" * 64}
    with pytest.raises(UpdateError, match="duplicate"):
        updater.stage_archive_with_manifest(archive, manifest, tmp_path / "data")


def test_update_manager_auto_check_disabled_outside_portable(monkeypatch):
    monkeypatch.delenv("JOBAPPLIES_APP_ROOT", raising=False)
    manager = updater.UpdateManager()
    try:
        status = manager.status()
        assert status["portable"] is False
        assert status["current_version"] == "0.3.1"
        assert status["releases_url"] == "https://github.com/leobrqz/JobAppliesTracker/releases"
        manager.start_background()
        assert manager._started is False
        with pytest.raises(UpdateError, match="portable"):
            manager.install_async()
    finally:
        manager.shutdown()


def test_update_manager_check_offline_reports_error_and_keeps_app_usable(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    manager = updater.UpdateManager()
    manager._http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    try:
        status = manager.check()
        assert status["status"] == "error"
        assert "internet" in maybe_message(status).lower() or "reach" in maybe_message(status).lower()
        assert status["installing"] is False
    finally:
        manager.shutdown()


def maybe_message(status):
    return status.get("error") or status.get("message") or ""
