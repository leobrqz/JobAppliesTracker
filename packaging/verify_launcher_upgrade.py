#!/usr/bin/env python3
"""Signed v0.3.1 -> v0.3.2 upgrade followed by launcher-kill orphan check.

Run with the backend virtualenv Python:
    backend/.venv/Scripts/python.exe packaging/verify_launcher_upgrade.py \
        --baseline-zip dist-candidate/JobTracker-Windows-x64-0.3.1.zip \
        --candidate-zip dist/JobTracker-Windows-x64-0.3.2.zip

The test runs in disposable copies under the temp folder, never in the real
profile or repository database.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))
import verify_launcher_job as jobcheck  # noqa: E402
from app.services.updater import request_apply, stage_verified_archive  # noqa: E402

PACKAGE_NAME = "JobTracker-Windows-x64"
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.TerminateProcess.restype = wintypes.BOOL
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL


def kill_pid_only(pid: int) -> None:
    handle = _kernel32.OpenProcess(0x0001 | 0x00100000, False, pid)
    if not handle:
        raise OSError(ctypes.get_last_error(), f"OpenProcess({pid}) failed")
    try:
        if not _kernel32.TerminateProcess(handle, 1):
            raise OSError(ctypes.get_last_error(), f"TerminateProcess({pid}) failed")
        _kernel32.WaitForSingleObject(handle, 5000)
    finally:
        _kernel32.CloseHandle(handle)


def log(message: str) -> None:
    print(f"[launcher-upgrade] {message}", flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def zip_member_sha256(zip_path: Path, member: str) -> str:
    with zipfile.ZipFile(zip_path) as archive:
        return hashlib.sha256(archive.read(member)).hexdigest()


class App:
    def __init__(self, root: Path, data_dir: Path) -> None:
        self.root = root
        self.data_dir = data_dir
        self.exe = root / "JobTracker.exe"
        self.runtime_file = data_dir / "runtime.json"
        self.process: subprocess.Popen | None = None

    def launch(self) -> None:
        if self.runtime_file.exists():
            self.runtime_file.unlink()
        self.process = subprocess.Popen(
            [str(self.exe), "--no-browser"],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=jobcheck.CREATE_NO_WINDOW,
        )

    def runtime(self) -> dict | None:
        if not self.runtime_file.exists():
            return None
        try:
            return json.loads(self.runtime_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def wait_ready(self, version: str, previous_pid: int | None = None, timeout: float = 150.0) -> dict:
        def ready():
            runtime = self.runtime()
            if not runtime or runtime.get("version") != version or not runtime.get("url"):
                return None
            if previous_pid is not None and runtime.get("pid") == previous_pid:
                return None
            return runtime

        runtime = jobcheck.wait_until(f"version {version} ready", ready, timeout=timeout, interval=0.2)
        jobcheck.wait_until("dashboard", lambda: jobcheck.http_ok(runtime["url"]), timeout=30)
        jobcheck.wait_until("meta", lambda: jobcheck.api(runtime["backendUrl"], "GET", "/api/meta")[0] == 200, timeout=30)
        return runtime

    def stop(self) -> None:
        if self.process is None:
            return
        subprocess.run(
            [str(self.exe), "--stop"],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=jobcheck.CREATE_NO_WINDOW,
            timeout=30,
        )
        jobcheck.wait_until("launcher exit", lambda: self.process.poll() is not None, timeout=20, interval=0.05)
        jobcheck.wait_until("runtime removal", lambda: not self.runtime_file.exists(), timeout=20, interval=0.05)
        self.process = None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-zip", required=True)
    parser.add_argument("--candidate-zip", default=str(ROOT / "dist" / f"{PACKAGE_NAME}-0.3.2.zip"))
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    baseline_zip = Path(args.baseline_zip).resolve()
    candidate_zip = Path(args.candidate_zip).resolve()
    candidate_dir = candidate_zip.parent
    manifest_bytes = (candidate_dir / "update-manifest.json").read_bytes()
    signature_bytes = (candidate_dir / "update-manifest.sig").read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    candidate_version = manifest["version"]
    candidate_exe_member = f"{PACKAGE_NAME}/JobTracker.exe"
    candidate_exe_sha = zip_member_sha256(candidate_zip, candidate_exe_member)

    preferred_temp = Path(os.environ.get("JOBAPPLIES_TEST_TMP") or r"C:\Users\Conta\AppData\Local\Temp\opencode")
    preferred_temp.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="JobTracker launcher upgrade test ", dir=str(preferred_temp)))
    install_parent = base / "install path with spaces"
    install_parent.mkdir(parents=True)
    with zipfile.ZipFile(baseline_zip) as archive:
        archive.extractall(install_parent)
    root = install_parent / PACKAGE_NAME
    baseline_version = json.loads((root / "app" / "version.json").read_text(encoding="utf-8"))["version"]
    data_dir = root / "data"
    app = App(root, data_dir)
    independent = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(180)"],
        cwd=str(base),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=jobcheck.CREATE_NO_WINDOW,
    )
    ok = False
    try:
        log(f"Disposable test root: {base}")
        log(f"Baseline v{baseline_version} -> candidate v{candidate_version}")
        old_exe_sha = sha256_file(root / "JobTracker.exe")
        assert old_exe_sha != candidate_exe_sha, "baseline launcher already equals candidate launcher"
        app.launch()
        old_runtime = app.wait_ready(baseline_version)
        old_pid = int(old_runtime["pid"])
        app_id = jobcheck.seed_application(old_runtime, "Upgrade Orphan Protection Role")
        env_path = data_dir / ".env"
        env_path.write_text(env_path.read_text(encoding="utf-8") + "\nJOBAPPLIES_TEST_SENTINEL=upgrade\n", encoding="utf-8")

        staged_manifest, stage_dir = stage_verified_archive(candidate_zip, manifest_bytes, signature_bytes, data_dir)
        assert staged_manifest["version"] == candidate_version
        request_apply(staged_manifest, stage_dir, data_dir=data_dir)
        log(f"Signed candidate v{candidate_version} staged with v{baseline_version} updater")

        upgraded = app.wait_ready(candidate_version, previous_pid=old_pid, timeout=150)
        assert int(upgraded["pid"]) != old_pid
        assert json.loads((root / "app" / "version.json").read_text(encoding="utf-8"))["version"] == candidate_version
        assert sha256_file(root / "JobTracker.exe") == candidate_exe_sha, "installed launcher was not replaced by candidate"
        assert not (data_dir / "update" / "pending.json").exists(), "pending marker was not cleared"
        launcher_log = (data_dir / "logs" / "launcher.log").read_text(encoding="utf-8", errors="replace")
        assert "Launcher job object created (kill-on-close, non-inheritable)." in launcher_log, "fixed launcher did not log Job Object startup"
        rows = jobcheck.find_application(upgraded, "Upgrade Orphan Protection Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "application lost during upgrade"
        assert "JOBAPPLIES_TEST_SENTINEL=upgrade" in env_path.read_text(encoding="utf-8"), ".env sentinel lost"
        log(f"Upgraded to v{candidate_version}: launcher replaced (sha256 {candidate_exe_sha[:12]}...), data preserved")

        new_pid = int(upgraded["pid"])
        port = int(upgraded["backendPort"])
        watched = jobcheck.tree_processes(root, new_pid, include_launcher=True)
        assert any(item["pid"] != new_pid for item in watched), "upgraded backend child not found under launcher"
        if app.process is not None:
            try:
                app.process.wait(timeout=10)
            except Exception:
                pass
            app.process = None
        kill_pid_only(new_pid)  # TerminateProcess on the upgraded launcher PID only
        jobcheck.wait_no_processes(root, watched, timeout=15)
        jobcheck.wait_until(f"port {port} release after upgrade kill", lambda: jobcheck.port_free(port), timeout=10, interval=0.1)
        jobcheck.wait_until("folder release after upgrade kill", lambda: jobcheck.folder_released(root), timeout=10, interval=0.1)
        assert independent.poll() is None, "unrelated process exited"
        log("Killed upgraded launcher PID only: zero children left, port/folder released, unrelated process intact")

        app.launch()
        reopened = app.wait_ready(candidate_version)
        rows = jobcheck.find_application(reopened, "Upgrade Orphan Protection Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "SQLite record missing after upgraded launcher kill and reopen"
        reopened_pid = int(reopened["pid"])
        watched = jobcheck.tree_processes(root, reopened_pid, include_launcher=True)
        reopened_port = int(reopened["backendPort"])
        app.stop()
        jobcheck.wait_no_processes(root, watched, timeout=15)
        jobcheck.wait_until(f"port {reopened_port} release", lambda: jobcheck.port_free(reopened_port), timeout=10, interval=0.1)
        ok = True
        log("Reopened with SQLite preserved and stopped cleanly. Cross-version upgrade check passed.")
        return 0
    finally:
        if app.process is not None:
            try:
                app.process.kill()
            except Exception:
                pass
        if independent.poll() is None:
            independent.terminate()
            try:
                independent.wait(timeout=5)
            except Exception:
                independent.kill()
        if ok and not args.keep:
            shutil.rmtree(base, ignore_errors=True)
        else:
            log(f"Test files kept at: {base}")


if __name__ == "__main__":
    raise SystemExit(main())
