#!/usr/bin/env python3
"""End-to-end verification of the packaged portable ZIP in disposable profiles.

Run with the backend virtualenv Python after build_portable.py:
    backend/.venv/Scripts/python.exe packaging/verify_portable.py

Requires the built dist/JobTracker-Windows-x64-<version>.zip and its signed
manifest/signature. It never touches the real user data folder, desktop
profile or the repository database.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "backend"))

from app.services.updater import (  # noqa: E402
    UpdateError,
    request_apply,
    stage_verified_archive,
)

PACKAGE_NAME = "JobTracker-Windows-x64"
EXPECTED_VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]


def log(message: str) -> None:
    print(f"[verify] {message}", flush=True)


def api(api_base: str, method: str, path: str, payload: dict | None = None, timeout: int = 20):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    request = urllib.request.Request(api_base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        return response.status, (json.loads(body) if body else None)


def http_text(url: str, timeout: int = 15) -> tuple[int, str, str]:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.status, response.headers.get("content-type", ""), response.read().decode("utf-8", "replace")


def wait_until(description: str, check, timeout: float = 90.0, interval: float = 0.5):
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            result = check()
            if result:
                return result
        except Exception as error:  # noqa: BLE001 - diagnostic polling helper
            last_error = error
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {description}" + (f": {last_error}" if last_error else ""))


class Install:
    def __init__(self, base: Path, name: str, zip_path: Path) -> None:
        self.install_dir = base / name / "JobTracker app"
        self.install_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(self.install_dir)
        self.root = self.install_dir / PACKAGE_NAME
        self.exe = self.root / "JobTracker.exe"
        self.data_dir = base / name / "profile data"
        self.runtime_file = self.data_dir / "runtime.json"
        self._pid = None

    def launch(self) -> None:
        if self.runtime_file.exists():
            self.runtime_file.unlink()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = subprocess.Popen(
            [str(self.exe), "--no-browser", "--data-dir", str(self.data_dir)],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        self._pid = process.pid

    def stop(self) -> None:
        if not self.runtime_file.exists():
            return
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            [str(self.exe), "--stop", "--data-dir", str(self.data_dir)],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            timeout=30,
        )
        wait_until("launcher to stop", lambda: not self.runtime_file.exists(), timeout=20)
        time.sleep(1)

    def runtime(self) -> dict | None:
        if not self.runtime_file.exists():
            return None
        try:
            return json.loads(self.runtime_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def wait_ready(self, version: str, previous_pid: int | None = None, timeout: float = 120.0) -> dict:
        def ready():
            runtime = self.runtime()
            if not runtime or runtime.get("version") != version:
                return None
            if previous_pid is not None and runtime.get("pid") == previous_pid:
                return None
            if not runtime.get("url"):
                return None
            return runtime

        runtime = wait_until(f"version {version} to be ready", ready, timeout=timeout)
        # Confirm both endpoints answer before using them.
        wait_until("frontend dashboard", lambda: http_text(runtime["url"])[0] == 200, timeout=30)
        wait_until("backend meta", lambda: api(runtime["backendUrl"], "GET", "/api/meta")[0] == 200, timeout=30)
        return runtime

    def read_version_file(self) -> dict:
        return json.loads((self.root / "app" / "version.json").read_text(encoding="utf-8"))

    def write_version_file(self, version: str) -> None:
        path = self.root / "app" / "version.json"
        payload = self.read_version_file()
        payload["version"] = version
        payload["tag"] = f"v{version}"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def seed_application(runtime: dict, title: str, company: str) -> int:
    api_base = runtime["backendUrl"]
    _, platforms = api(api_base, "GET", "/api/job-platforms/")
    assert platforms, "default platforms were not seeded"
    status, created = api(
        api_base,
        "POST",
        "/api/applications/",
        {
            "platform_id": platforms[0]["id"],
            "job_title": title,
            "company": company,
            "work_mode": "remote",
            "current_stage": "application",
            "status": "active",
            "applied_at": "2026-12-14",
        },
    )
    assert status == 201, f"application create returned {status}"
    return int(created["id"])


def find_application(runtime: dict, title: str):
    _, rows = api(runtime["backendUrl"], "GET", "/api/applications/")
    return [row for row in rows if row.get("job_title") == title]


def assert_profile_files(data_dir: Path) -> None:
    assert (data_dir / "jobappliestracker.db").is_file(), "SQLite database missing from data folder"
    assert (data_dir / ".env").is_file(), "config .env missing from data folder"
    assert (data_dir / "storage").is_dir(), "storage folder missing from data folder"


def audit_zip(zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    for name in names:
        lower = name.lower()
        parts = lower.split("/")
        assert parts[0] == PACKAGE_NAME.lower(), f"unexpected root entry {name}"
        assert "data" not in parts, f"personal data folder in package: {name}"
        assert not lower.endswith("/.env") and not lower.endswith(".db"), f"private file in package: {name}"
        if lower.endswith((".pem", ".key", ".p12")) and "certifi/cacert.pem" not in lower:
            raise AssertionError(f"key material in package: {name}")
    assert any(name.endswith("JobTracker.exe") for name in names)
    log(f"ZIP audit passed ({len(names)} files)")


def test_smoke(base: Path, zip_path: Path) -> None:
    log("1/3 Smoke: extract to path with spaces, launch EXE, save, stop, reopen")
    install = Install(base, "fresh install", zip_path)
    try:
        install.launch()
        runtime = install.wait_ready(EXPECTED_VERSION)
        assert_profile_files(install.data_dir)
        assert " " in str(install.root) and " " in str(install.data_dir)

        status, content_type, script = http_text(runtime["url"].rsplit("/dashboard", 1)[0] + "/runtime-config")
        assert status == 200 and "javascript" in content_type
        assert runtime["backendUrl"] in script, "runtime config does not point to the selected backend port"
        status, content_type, html = http_text(runtime["url"])
        assert status == 200 and "text/html" in content_type and "JobTracker" in html
        # Single loopback origin: deep links and the static export are served by the backend process (no Node server).
        assert runtime["url"].startswith(runtime["backendUrl"]), "portable UI must share the backend origin"
        for deep_path, expected_text in [("/applications", "Applications"), ("/settings", "Settings"), ("/studio", "Resume studio")]:
            status, content_type, body = http_text(runtime["backendUrl"] + deep_path)
            assert status == 200 and "text/html" in content_type and expected_text in body, f"deep link {deep_path} failed"
        asset_path = runtime["backendUrl"] + "/_next/static/"
        status, _ct, _body = http_text(runtime["backendUrl"] + "/dashboard")
        assert "src=\"/_next/static/" in _body or "/_next/static/" in _body

        _, update = api(runtime["backendUrl"], "GET", "/api/update/status")
        assert update["portable"] is True and update["current_version"] == EXPECTED_VERSION
        assert update["releases_url"] == "https://github.com/leobrqz/JobAppliesTracker/releases"
        # Check endpoint should not crash in portable mode even offline; it may report no release or a network error.
        status, checked = api(runtime["backendUrl"], "POST", "/api/update/check", {})
        assert status == 200 and checked["current_version"] == EXPECTED_VERSION

        app_id = seed_application(runtime, "Portable Smoke Role", "Fictional Co")
        env_path = install.data_dir / ".env"
        env_path.write_text(env_path.read_text(encoding="utf-8") + "\nJOBAPPLIES_TEST_SENTINEL=keep-me\n", encoding="utf-8")
        log(f"   saved application {app_id} in disposable profile {install.data_dir}")

        first_pid = runtime["pid"]
        install.stop()
        assert not install.runtime_file.exists()
        install.launch()
        reopened = install.wait_ready(EXPECTED_VERSION)
        rows = find_application(reopened, "Portable Smoke Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "saved application did not survive reopen"
        assert "JOBAPPLIES_TEST_SENTINEL=keep-me" in env_path.read_text(encoding="utf-8")
        assert reopened["pid"] != first_pid
        log("   saved record and data folder persisted after stop and relaunch")
    finally:
        try:
            install.stop()
        except Exception:
            pass


def test_upgrade(base: Path, zip_path: Path, manifest_bytes: bytes, signature_bytes: bytes, manifest: dict) -> None:
    log(f"2/3 Upgrade: simulated v0.2.9 -> candidate v{EXPECTED_VERSION} with swap, relaunch and data preserved")
    install = Install(base, "upgrade install", zip_path)
    try:
        install.write_version_file("0.2.9")
        install.launch()
        old_runtime = install.wait_ready("0.2.9")
        app_id = seed_application(old_runtime, "Upgrade Survival Role", "Fictional Co")
        env_path = install.data_dir / ".env"
        env_path.write_text(env_path.read_text(encoding="utf-8") + "\nJOBAPPLIES_TEST_SENTINEL=upgrade\n", encoding="utf-8")

        # Real signature + hash verification and safe extraction, exactly as the backend does for GitHub.
        staged_manifest, stage_dir = stage_verified_archive(
            zip_path, manifest_bytes, signature_bytes, install.data_dir
        )
        assert staged_manifest["version"] == manifest["version"]
        request_apply(staged_manifest, stage_dir, data_dir=install.data_dir)

        new_runtime = install.wait_ready(EXPECTED_VERSION, previous_pid=old_runtime["pid"], timeout=150)
        assert new_runtime["pid"] != old_runtime["pid"]
        new_version = install.read_version_file()["version"]
        assert new_version == EXPECTED_VERSION
        rows = find_application(new_runtime, "Upgrade Survival Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "application lost during upgrade"
        assert "JOBAPPLIES_TEST_SENTINEL=upgrade" in env_path.read_text(encoding="utf-8"), ".env config lost during upgrade"
        assert not (install.data_dir / "update" / "pending.json").exists(), "pending update marker was not cleared"
        log("   updater staged signed package, launcher swapped app+EXE and relaunched new version with data intact")

        # Tampered package must be rejected before any staging.
        tampered = base / "tampered-candidate.zip"
        data = bytearray(zip_path.read_bytes())
        data[-1] ^= 0xFF
        tampered.write_bytes(bytes(data))
        try:
            stage_verified_archive(tampered, manifest_bytes, signature_bytes, install.data_dir / "reject-test")
        except UpdateError as error:
            log(f"   tampered package rejected: {error}")
        else:
            raise AssertionError("tampered package was accepted")
        assert not (install.data_dir / "reject-test" / "update" / "apply-request.json").exists()
    finally:
        try:
            install.stop()
        except Exception:
            pass


def test_rollback(base: Path, zip_path: Path) -> None:
    log("3/3 Rollback: broken candidate fails startup, launcher restores v0.2.9 and keeps data")
    install = Install(base, "rollback install", zip_path)
    try:
        install.write_version_file("0.2.9")
        install.launch()
        old_runtime = install.wait_ready("0.2.9")
        app_id = seed_application(old_runtime, "Rollback Survival Role", "Fictional Co")
        env_path = install.data_dir / ".env"
        env_path.write_text(env_path.read_text(encoding="utf-8") + "\nJOBAPPLIES_TEST_SENTINEL=rollback\n", encoding="utf-8")

        # Stand up a structurally complete but broken v0.3.1 stage in the disposable profile.
        stage_dir = install.data_dir / "updates" / "0.3.1"
        payload = stage_dir / "payload"
        payload.mkdir(parents=True, exist_ok=True)
        shutil.copytree(install.root / "app", payload / "app")
        shutil.copy2(install.exe, payload / "JobTracker.exe")
        version_path = payload / "app" / "version.json"
        version_payload = json.loads(version_path.read_text(encoding="utf-8"))
        version_payload.update({"version": "0.3.1", "tag": "v0.3.1"})
        version_path.write_text(json.dumps(version_payload, indent=2) + "\n", encoding="utf-8")
        # Replace the backend with a real Windows executable that fails on --init.
        broken_backend = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "where.exe"
        shutil.copy2(broken_backend, payload / "app" / "backend" / "jat-backend.exe")
        fake_sha = "b" * 64
        (stage_dir / "ready.json").write_text(
            json.dumps({"version": "0.3.1", "tag": "v0.3.1", "asset": "broken.zip", "sha256": fake_sha, "size": 1}),
            encoding="utf-8",
        )
        request = {
            "version": "0.3.1",
            "tag": "v0.3.1",
            "asset": "broken.zip",
            "sha256": fake_sha,
            "stage": str(stage_dir),
            "requested_at": "2026-12-14T00:00:00Z",
        }
        update_dir = install.data_dir / "update"
        update_dir.mkdir(parents=True, exist_ok=True)
        (update_dir / "apply-request.json").write_text(json.dumps(request), encoding="utf-8")

        restored = install.wait_ready("0.2.9", previous_pid=old_runtime["pid"], timeout=150)
        assert restored["pid"] != old_runtime["pid"]
        assert install.read_version_file()["version"] == "0.2.9"
        rows = find_application(restored, "Rollback Survival Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "application lost during rollback"
        assert "JOBAPPLIES_TEST_SENTINEL=rollback" in env_path.read_text(encoding="utf-8")
        assert not (update_dir / "pending.json").exists()
        error_file = update_dir / "last-error.json"
        assert error_file.is_file(), "rollback error was not recorded"
        log("   broken update rolled back to v0.2.9 and relaunched with all profile data preserved")
    finally:
        try:
            install.stop()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", default=None)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()

    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    zip_path = Path(args.zip) if args.zip else DIST / f"{PACKAGE_NAME}-{version}.zip"
    manifest_path = zip_path.parent / "update-manifest.json"
    signature_path = zip_path.parent / "update-manifest.sig"
    for required in (zip_path, manifest_path, signature_path):
        if not required.is_file():
            raise SystemExit(f"Missing build output: {required}. Run packaging/build_portable.py first.")
    manifest_bytes = manifest_path.read_bytes()
    signature_bytes = signature_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    assert manifest["version"] == version == manifest["asset"].removeprefix(f"{PACKAGE_NAME}-").removesuffix(".zip")

    preferred_temp = Path(os.environ.get("JOBAPPLIES_TEST_TMP") or r"C:\Users\Conta\AppData\Local\Temp\opencode")
    preferred_temp.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="JobTracker portable test ", dir=str(preferred_temp)))
    log(f"Disposable test root: {base}")
    ok = False
    try:
        audit_zip(zip_path)
        test_smoke(base, zip_path)
        test_upgrade(base, zip_path, manifest_bytes, signature_bytes, manifest)
        test_rollback(base, zip_path)
        ok = True
        log("All portable E2E checks passed.")
        return 0
    finally:
        if ok and not args.keep:
            shutil.rmtree(base, ignore_errors=True)
        else:
            log(f"Test files kept at: {base}")


if __name__ == "__main__":
    sys.exit(main())
