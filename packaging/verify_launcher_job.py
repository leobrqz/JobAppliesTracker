#!/usr/bin/env python3
"""Focused disposable Windows checks for the launcher Job Object fix.

Usage:
    backend/.venv/Scripts/python.exe packaging/verify_launcher_job.py --zip dist-local/JobTracker-Windows-x64-0.3.1.zip

Checks normal stop, killing only the ready launcher PID, killing at startup,
backend tree cleanup, released port/folder, SQLite persistence on reopen, and
that an unrelated process is untouched. Never uses the real user data folder.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "JobTracker-Windows-x64"
EXPECTED_VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def log(message: str) -> None:
    print(f"[launcher-job] {message}", flush=True)


def wait_until(description: str, check, timeout: float = 60.0, interval: float = 0.1):
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            result = check()
            if result:
                return result
        except Exception as error:  # noqa: BLE001 - diagnostic polling
            last_error = error
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {description}" + (f": {last_error}" if last_error else ""))


def image_path(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)


def processes() -> list[dict]:
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE or not snapshot:
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    result = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            result.append({
                "pid": int(entry.th32ProcessID),
                "ppid": int(entry.th32ParentProcessID),
                "name": entry.szExeFile,
                "path": image_path(int(entry.th32ProcessID)),
            })
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return result


def norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def tree_processes(root: Path, launcher_pid: int, include_launcher: bool = False) -> list[dict]:
    entries = processes()
    root_prefix = norm(str(root)) + os.sep
    descendants = {launcher_pid}
    changed = True
    while changed:
        changed = False
        for item in entries:
            if item["pid"] not in descendants and item["ppid"] in descendants:
                descendants.add(item["pid"])
                changed = True
    found = []
    for item in entries:
        if item["pid"] == os.getpid():
            continue
        under_root = bool(item["path"]) and norm(item["path"]).startswith(root_prefix)
        in_tree = item["pid"] in descendants
        if in_tree or under_root:
            if not include_launcher and item["pid"] == launcher_pid:
                continue
            found.append(item)
    return found


def wait_no_processes(root: Path, watched: list[dict], timeout: float = 15.0) -> None:
    def gone():
        current = processes()
        current_pids = {item["pid"] for item in current}
        still_watched = [item for item in watched if item["pid"] in current_pids]
        root_prefix = norm(str(root)) + os.sep
        still_root = [item for item in current if item["path"] and norm(item["path"]).startswith(root_prefix)]
        return not still_watched and not still_root

    wait_until("launcher children and folder processes to exit", gone, timeout=timeout, interval=0.05)


def port_free(port: int) -> bool:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.3)
    try:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return False
    finally:
        probe.close()
    binder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        binder.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        binder.close()


def folder_released(root: Path) -> bool:
    renamed = root.with_name(root.name + ".released-check")
    if renamed.exists():
        shutil.rmtree(renamed, ignore_errors=True)
    try:
        root.rename(renamed)
        renamed.rename(root)
        return True
    except OSError:
        return False


def api(api_base: str, method: str, path: str, payload: dict | None = None, timeout: int = 20):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    request = urllib.request.Request(api_base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        return response.status, (json.loads(body) if body else None)


def http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status == 200
    except Exception:
        return False


def seed_application(runtime: dict, title: str) -> int:
    api_base = runtime["backendUrl"]
    _, platforms = api(api_base, "GET", "/api/job-platforms/")
    status, created = api(
        api_base,
        "POST",
        "/api/applications/",
        {
            "platform_id": platforms[0]["id"],
            "job_title": title,
            "company": "Fictional Co",
            "work_mode": "remote",
            "current_stage": "application",
            "status": "active",
            "applied_at": "2026-12-14",
        },
    )
    assert status == 201, f"application create returned {status}"
    return int(created["id"])


def find_application(runtime: dict, title: str) -> list[dict]:
    _, rows = api(runtime["backendUrl"], "GET", "/api/applications/")
    return [row for row in rows if row.get("job_title") == title]


class Install:
    def __init__(self, base: Path, name: str, zip_path: Path) -> None:
        self.root = base / name / PACKAGE_NAME
        self.root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(self.root.parent)
        self.exe = self.root / "JobTracker.exe"
        self.data_dir = self.root / "data"
        self.runtime_file = self.data_dir / "runtime.json"
        self.process: subprocess.Popen | None = None

    def launch(self) -> None:
        if self.runtime_file.exists():
            self.runtime_file.unlink()
        self.process = subprocess.Popen(
            [str(self.exe), "--no-browser"],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )

    def runtime(self) -> dict | None:
        if not self.runtime_file.exists():
            return None
        try:
            return json.loads(self.runtime_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def wait_ready(self, timeout: float = 120.0) -> dict:
        def ready():
            runtime = self.runtime()
            if runtime and runtime.get("version") == EXPECTED_VERSION and runtime.get("url"):
                return runtime
            return None

        runtime = wait_until("launcher to become ready", ready, timeout=timeout, interval=0.2)
        wait_until("dashboard endpoint", lambda: http_ok(runtime["url"]), timeout=30)
        wait_until("meta endpoint", lambda: api(runtime["backendUrl"], "GET", "/api/meta")[0] == 200, timeout=30)
        return runtime

    def stop(self) -> None:
        if self.process is None:
            return
        subprocess.run(
            [str(self.exe), "--stop"],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            timeout=30,
        )
        wait_until("launcher exit", lambda: self.process.poll() is not None, timeout=20, interval=0.05)
        wait_until("runtime file removal", lambda: not self.runtime_file.exists(), timeout=20, interval=0.05)
        self.process = None


def assert_clean_exit(install: Install, watched: list[dict], port: int | None, label: str) -> None:
    wait_no_processes(install.root, watched, timeout=15)
    if port is not None:
        wait_until(f"port {port} release ({label})", lambda: port_free(port), timeout=10, interval=0.1)
    wait_until(f"folder release ({label})", lambda: folder_released(install.root), timeout=10, interval=0.1)
    log(f"   {label}: zero children, port and folder released")


def test_ready_lifecycle(base: Path, zip_path: Path, independent: subprocess.Popen) -> None:
    log("1/2 Ready lifecycle: normal stop, kill only launcher PID, reopen with SQLite preserved")
    install = Install(base, "ready lifecycle", zip_path)
    try:
        install.launch()
        runtime = install.wait_ready()
        app_id = seed_application(runtime, "Job Object Persistence Role")
        port = int(runtime["backendPort"])
        launcher_pid = int(runtime["pid"])
        watched = tree_processes(install.root, launcher_pid, include_launcher=True)
        assert any(item["pid"] != launcher_pid for item in watched), "backend child was not found under launcher"
        log(f"   ready launcher {launcher_pid}, backend tree {[item['pid'] for item in watched if item['pid'] != launcher_pid]}, port {port}")

        install.stop()
        assert_clean_exit(install, watched, port, "normal stop")
        assert independent.poll() is None, "unrelated process exited during normal stop"

        install.launch()
        runtime = install.wait_ready()
        rows = find_application(runtime, "Job Object Persistence Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "SQLite record missing after normal stop/reopen"
        log("   SQLite record preserved after normal stop and reopen")

        launcher_pid = int(runtime["pid"])
        port = int(runtime["backendPort"])
        watched = tree_processes(install.root, launcher_pid, include_launcher=True)
        assert any(item["pid"] != launcher_pid for item in watched), "backend child was not found under launcher"
        install.process.kill()  # TerminateProcess on the launcher PID only
        install.process.wait(timeout=10)
        install.process = None
        assert_clean_exit(install, watched, port, "launcher PID killed while ready")
        assert independent.poll() is None, "unrelated process exited when launcher was killed"
        log("   unrelated independent process stayed alive")

        install.launch()
        runtime = install.wait_ready()
        rows = find_application(runtime, "Job Object Persistence Role")
        assert len(rows) == 1 and rows[0]["id"] == app_id, "SQLite record missing after launcher kill/reopen"
        log("   SQLite record preserved after launcher kill and reopen")
        runtime_port = int(runtime["backendPort"])
        launcher_pid = int(runtime["pid"])
        watched = tree_processes(install.root, launcher_pid, include_launcher=True)
        install.stop()
        assert_clean_exit(install, watched, runtime_port, "final normal stop")
    finally:
        if install.process is not None:
            try:
                install.process.kill()
            except Exception:
                pass


def test_startup_kills(base: Path, zip_path: Path, independent: subprocess.Popen) -> None:
    log("2/2 Startup kills: launcher killed before ready, both early and with backend child spawned")
    for mode in ("early", "after-child-spawn"):
        install = Install(base, f"startup {mode}", zip_path)
        try:
            install.launch()
            launcher_pid = install.process.pid
            watched = [{"pid": launcher_pid}]
            if mode == "early":
                time.sleep(0.05)
            else:
                def child_seen():
                    if install.runtime_file.exists():
                        return None  # already ready; retry is not possible in this install
                    children = tree_processes(install.root, launcher_pid, include_launcher=False)
                    return children or None

                try:
                    children = wait_until("backend child during startup", child_seen, timeout=20, interval=0.002)
                except AssertionError:
                    if install.runtime() is not None:
                        log("   startup window was faster than process polling; launcher still killed before ready-check assertion")
                        children = []
                    else:
                        raise
                watched = tree_processes(install.root, launcher_pid, include_launcher=True)
                if not children and install.runtime() is not None:
                    raise AssertionError("could not observe a startup child before the app became ready")
            if install.process.poll() is not None:
                raise AssertionError("launcher exited before the startup kill")
            install.process.kill()  # TerminateProcess on the launcher PID only
            install.process.wait(timeout=10)
            install.process = None
            port = None
            runtime = install.runtime()
            if runtime:
                port = int(runtime.get("backendPort") or runtime.get("frontendPort") or 0) or None
            assert_clean_exit(install, watched, port, f"startup kill ({mode})")
            assert independent.poll() is None, f"unrelated process exited during startup kill ({mode})"
            log(f"   startup kill ({mode}) cleaned; unrelated process stayed alive")
        finally:
            if install.process is not None:
                try:
                    install.process.kill()
                except Exception:
                    pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", default=str(ROOT / "dist-local" / f"{PACKAGE_NAME}-{EXPECTED_VERSION}.zip"))
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    zip_path = Path(args.zip)
    if not zip_path.is_file():
        raise SystemExit(f"ZIP not found: {zip_path}")

    preferred_temp = Path(os.environ.get("JOBAPPLIES_TEST_TMP") or r"C:\Users\Conta\AppData\Local\Temp\opencode")
    preferred_temp.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="JobTracker launcher job test ", dir=str(preferred_temp)))
    independent = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(180)"],
        cwd=str(base),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )
    ok = False
    try:
        log(f"Disposable test root: {base}")
        test_ready_lifecycle(base, zip_path, independent)
        test_startup_kills(base, zip_path, independent)
        ok = True
        log("Focused launcher Job Object checks passed.")
        return 0
    finally:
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
