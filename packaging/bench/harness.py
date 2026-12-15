#!/usr/bin/env python3
"""Shared benchmark helpers: package extraction, launcher lifecycle, HTTP, browser driver."""

from __future__ import annotations

import filecmp
import http.client
import json
import os
import queue
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import winmetrics  # noqa: E402

PACKAGE_NAME = "JobTracker-Windows-x64"
NO_PROXY = urllib.request.ProxyHandler({})
URL_OPENER = urllib.request.build_opener(NO_PROXY)


def log(message: str) -> None:
    print(f"[bench] {message}", flush=True)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(ordered) - 1)
    frac = k - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def summarize_numbers(values: list[float]) -> dict:
    if not values:
        return {}
    return {
        "n": len(values),
        "min": round(min(values), 3),
        "median": round(statistics.median(values), 3),
        "mean": round(statistics.mean(values), 3),
        "p95": round(percentile(values, 0.95) or 0, 3),
        "max": round(max(values), 3),
    }


def dir_stats(root: Path) -> dict:
    files = 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            files += 1
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return {"files": files, "bytes": total}


def extract_zip(zip_path: Path, dest: Path) -> dict:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    written = 0
    count = 0
    with zipfile.ZipFile(zip_path) as archive:
        count = len(archive.infolist())
        written = sum(info.file_size for info in archive.infolist())
        archive.extractall(dest)
    elapsed = time.perf_counter() - started
    stats = dir_stats(dest)
    return {
        "zip_path": str(zip_path),
        "zip_bytes": zip_path.stat().st_size,
        "extract_seconds": round(elapsed, 3),
        "entries": count,
        "extracted_files": stats["files"],
        "extracted_bytes": stats["bytes"],
        "extracted_root": str(dest),
    }


class UIPlayer:
    """One headless Chromium (Playwright) process, controlled over stdin/stdout JSON."""

    def __init__(self, workdir: Path):
        self.workdir = workdir
        self.proc: subprocess.Popen | None = None
        self.pid: int | None = None
        self._lines: queue.Queue = queue.Queue()
        self._reader: threading.Thread | None = None
        self.stderr_path = workdir / "ui-node.stderr.log"

    def start(self, timeout: float = 45.0) -> dict:
        env = os.environ.copy()
        env["NODE_NO_WARNINGS"] = "1"
        self._stderr_handle = self.stderr_path.open("wb")
        self.proc = subprocess.Popen(
            ["node", str(HERE / "ui-flow.mjs")],
            cwd=str(ROOT / "frontend"),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr_handle,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        assert self.proc.stdin
        self.proc.stdin.write(json.dumps({"cmd": "init"}) + "\n")
        self.proc.stdin.flush()
        response = self._wait(timeout)
        if not response.get("ok"):
            raise RuntimeError(f"UI init failed: {response}")
        self.pid = int(response.get("pid") or self.proc.pid)
        return response

    def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._lines.put(json.loads(line))
            except json.JSONDecodeError:
                self._lines.put({"ok": False, "error": "non-json: " + line[:300]})

    def _wait(self, timeout: float) -> dict:
        try:
            return self._lines.get(timeout=timeout)
        except queue.Empty:
            stderr = ""
            try:
                stderr = self.stderr_path.read_text(encoding="utf-8", errors="replace")[-1200:]
            except OSError:
                pass
            raise TimeoutError("UI driver timed out" + (": " + stderr if stderr else ""))

    def command(self, payload: dict, timeout: float = 60.0) -> dict:
        assert self.proc and self.proc.stdin
        if self.proc.poll() is not None:
            raise RuntimeError("UI driver exited unexpectedly")
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        response = self._wait(timeout)
        response["_roundtrip_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return response

    def close(self) -> None:
        if not self.proc:
            return
        try:
            if self.proc.poll() is None:
                try:
                    self.command({"cmd": "close"}, timeout=5)
                except Exception:
                    pass
                try:
                    self.proc.terminate()
                    self.proc.wait(timeout=5)
                except Exception:
                    winmetrics.kill_tree(self.proc.pid)
        finally:
            try:
                if self.proc and self.proc.stdin:
                    self.proc.stdin.close()
            except Exception:
                pass
            try:
                self._stderr_handle.close()
            except Exception:
                pass
            self.proc = None


def http_get(url: str, timeout: float = 10.0) -> tuple[int, bytes, str]:
    request = urllib.request.Request(url, method="GET")
    try:
        with URL_OPENER.open(request, timeout=timeout) as response:
            return response.status, response.read(), response.headers.get("content-type", "")
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers.get("content-type", "")


def wait_until(description: str, predicate, timeout: float = 90.0, interval: float = 0.05):
    deadline = time.perf_counter() + timeout
    last_error = None
    while time.perf_counter() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as error:  # noqa: BLE001
            last_error = error
        time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for {description}" + (f": {last_error}" if last_error else ""))


class AppInstance:
    """A disposable portable install + profile data folder."""

    def __init__(self, install_root: Path, data_dir: Path, workdir: Path):
        self.root = install_root
        self.exe = install_root / "JobTracker.exe"
        self.data_dir = data_dir
        self.workdir = workdir
        self.runtime_file = data_dir / "runtime.json"
        self.proc: subprocess.Popen | None = None
        self.runtime: dict | None = None

    def launch(self, extra_args: list[str] | None = None) -> float:
        if self.runtime_file.exists():
            self.runtime_file.unlink()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        args = [str(self.exe), "--no-browser", "--data-dir", str(self.data_dir)]
        if extra_args:
            args.extend(extra_args)
        self._launch_time = time.perf_counter()
        self.proc = subprocess.Popen(
            args,
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        return self._launch_time

    def wait_ready(self, *, browser_ready: bool = False, timeout: float = 120.0) -> tuple[dict, float]:
        def probe():
            if not self.runtime_file.exists():
                return None
            try:
                runtime = json.loads(self.runtime_file.read_text(encoding="utf-8"))
            except Exception:
                return None
            if not runtime.get("url") or not runtime.get("backendUrl"):
                return None
            status1, _body1, _ct1 = http_get(runtime["url"], timeout=5)
            status2, _body2, _ct2 = http_get(runtime["backendUrl"] + "/api/meta", timeout=5)
            if status1 == 200 and status2 == 200:
                return runtime
            return None

        runtime = wait_until("launcher runtime ready", probe, timeout=timeout, interval=0.05)
        self.runtime = runtime
        return runtime, (time.perf_counter() - self._launch_time) * 1000

    def stop(self) -> None:
        if self.runtime_file.exists():
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                subprocess.run(
                    [str(self.exe), "--stop", "--data-dir", str(self.data_dir)],
                    cwd=str(self.root),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                    timeout=30,
                )
            except Exception:
                pass
            try:
                wait_until("runtime file removal", lambda: not self.runtime_file.exists(), timeout=20, interval=0.1)
            except Exception:
                pass
        deadline = time.perf_counter() + 10
        while self.proc is not None and self.proc.poll() is None and time.perf_counter() < deadline:
            time.sleep(0.05)
        if self.proc is not None and self.proc.poll() is None:
            winmetrics.kill_tree(self.proc.pid)
            try:
                self.proc.wait(timeout=5)
            except Exception:
                pass
        # Make sure no child process from this run survives.
        if self.proc is not None:
            pids = winmetrics.process_tree_pids(self.proc.pid)
            for pid in pids:
                try:
                    os.kill(pid, 9)
                except Exception:
                    pass
        time.sleep(0.15)
        self.proc = None


def wait_idle(seconds: float) -> None:
    time.sleep(seconds)


class IdleMeasurement:
    """Measures CPU/IO deltas and memory peaks over an interval for app and browser trees."""

    def __init__(self, app_pid: int, browser_node_pid: int | None, seconds: float, interval: float = 0.1):
        self.app_pid = app_pid
        self.browser_node_pid = browser_node_pid
        self.seconds = seconds
        self.interval = interval

    def run(self) -> dict:
        app0 = winmetrics.sample_tree(self.app_pid)
        browser0 = winmetrics.sample_browser_tree(self.browser_node_pid) if self.browser_node_pid else None
        app_rss = [app0.rss]
        app_private = [app0.private]
        browser_rss = [browser0.rss] if browser0 else []
        browser_private = [browser0.private] if browser0 else []
        app_cpu = [app0.cpu]
        browser_cpu = [browser0.cpu] if browser0 else []
        deadline = time.perf_counter() + self.seconds
        while time.perf_counter() < deadline:
            time.sleep(self.interval)
            app = winmetrics.sample_tree(self.app_pid)
            app_rss.append(app.rss)
            app_private.append(app.private)
            app_cpu.append(app.cpu)
            if browser0 is not None:
                browser = winmetrics.sample_browser_tree(self.browser_node_pid)
                browser_rss.append(browser.rss)
                browser_private.append(browser.private)
                browser_cpu.append(browser.cpu)
        app1 = winmetrics.sample_tree(self.app_pid)
        browser1 = winmetrics.sample_browser_tree(self.browser_node_pid) if self.browser_node_pid else None
        elapsed = max(self.seconds, 0.001)
        result = {
            "seconds": self.seconds,
            "app": {
                "rss_avg_bytes": int(statistics.mean(app_rss)),
                "rss_peak_bytes": max(app_rss),
                "private_avg_bytes": int(statistics.mean(app_private)),
                "private_peak_bytes": max(app_private),
                "cpu_seconds": round(max(0.0, app1.cpu - app0.cpu), 4),
                "cpu_percent_one_core": round(max(0.0, app1.cpu - app0.cpu) / elapsed * 100, 2),
                "read_bytes": max(0, app1.read - app0.read),
                "write_bytes": max(0, app1.write - app0.write),
                "process_count": len(app1.pids),
                "processes": [{"pid": pid, "exe": exe, "rss_bytes": rss} for pid, exe, rss in app1.processes],
            },
        }
        if browser0 is not None and browser1 is not None:
            result["browser"] = {
                "rss_avg_bytes": int(statistics.mean(browser_rss)),
                "rss_peak_bytes": max(browser_rss),
                "private_avg_bytes": int(statistics.mean(browser_private)),
                "private_peak_bytes": max(browser_private),
                "cpu_seconds": round(max(0.0, browser1.cpu - browser0.cpu), 4),
                "cpu_percent_one_core": round(max(0.0, browser1.cpu - browser0.cpu) / elapsed * 100, 2),
                "read_bytes": max(0, browser1.read - browser0.read),
                "write_bytes": max(0, browser1.write - browser0.write),
                "process_count": len(browser1.pids),
            }
        return result


def api_benchmark(api_base: str, endpoints: list[str], reps: int, timeout: float = 30.0) -> dict:
    from urllib.parse import urlsplit

    base = urlsplit(api_base)
    results = {}
    for endpoint in endpoints:
        timings: list[float] = []
        bytes_list: list[int] = []
        statuses: list[int] = []
        errors: list[str] = []
        connection = http.client.HTTPConnection(base.hostname, base.port or 80, timeout=timeout)
        try:
            for _ in range(reps):
                started = time.perf_counter()
                try:
                    connection.request("GET", endpoint)
                    response = connection.getresponse()
                    body = response.read()
                    elapsed = (time.perf_counter() - started) * 1000
                    timings.append(elapsed)
                    bytes_list.append(len(body))
                    statuses.append(response.status)
                except Exception as error:
                    errors.append(str(error))
                    try:
                        connection.close()
                    except Exception:
                        pass
                    connection = http.client.HTTPConnection(base.hostname, base.port or 80, timeout=timeout)
        finally:
            try:
                connection.close()
            except Exception:
                pass
        results[endpoint] = {
            "reps": reps,
            "first_ms": round(timings[0], 2) if timings else None,
            "p50_ms": round(percentile(timings, 0.5), 2) if timings else None,
            "p95_ms": round(percentile(timings, 0.95), 2) if timings else None,
            "min_ms": round(min(timings), 2) if timings else None,
            "max_ms": round(max(timings), 2) if timings else None,
            "avg_bytes": int(statistics.mean(bytes_list)) if bytes_list else 0,
            "statuses": sorted(set(statuses)),
            "errors": errors[:3],
        }
    return results


def copy_profile(fixture: Path, data_dir: Path) -> None:
    if data_dir.exists():
        shutil.rmtree(data_dir)
    shutil.copytree(fixture, data_dir)
    storage = data_dir / "storage"
    storage.mkdir(parents=True, exist_ok=True)


def package_composition(zip_path: Path) -> dict:
    """Group package entries by frontend/backend/dependency for size evidence."""
    groups: dict[str, dict] = {}
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            parts = info.filename.split("/")
            if len(parts) > 2 and parts[1] == "app" and parts[2] == "frontend":
                key = "app/frontend/" + (parts[3] if len(parts) > 3 else "")
                if key == "app/frontend/node_modules" and len(parts) > 4:
                    key = "app/frontend/node_modules/" + parts[4].split("@")[0]
            elif len(parts) > 2 and parts[1] == "app" and parts[2] == "backend":
                key = "app/backend/" + (parts[3] if len(parts) > 3 else "")
                if len(parts) > 4:
                    key = "app/backend/" + (parts[3] + "/" + parts[4])
            else:
                key = "/".join(parts[:2]) if len(parts) > 2 else "/".join(parts[:1])
            bucket = groups.setdefault(key, {"files": 0, "bytes": 0, "zip_bytes": 0})
            bucket["files"] += 1
            bucket["bytes"] += info.file_size
            bucket["zip_bytes"] += info.compress_size
    top = sorted(groups.items(), key=lambda item: -item[1]["zip_bytes"])[:30]
    return {
        "entries": len(groups),
        "groups": [{"key": k, **v} for k, v in top],
    }
