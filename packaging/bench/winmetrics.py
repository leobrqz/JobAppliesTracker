"""Windows process-tree metrics using only ctypes (no extra dependencies).

Measures memory (resident/private), CPU time, I/O counters and a bounded peak
working set for a root process and all of its descendants. Used by the portable
benchmark harness to keep launcher/frontend/backend and the headless test
browser in separate process trees.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
STILL_ACTIVE = 259


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wt.BOOL
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.GetProcessTimes.argtypes = [wt.HANDLE, ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME),
                                     ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME)]
kernel32.GetProcessTimes.restype = wt.BOOL
kernel32.GetProcessIoCounters.argtypes = [wt.HANDLE, ctypes.POINTER(IO_COUNTERS)]
kernel32.GetProcessIoCounters.restype = wt.BOOL
psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wt.DWORD]
psapi.GetProcessMemoryInfo.restype = wt.BOOL


def _snapshot_processes() -> list[dict]:
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE or not snapshot:
        return []
    result: list[dict] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                result.append({
                    "pid": int(entry.th32ProcessID),
                    "ppid": int(entry.th32ParentProcessID),
                    "exe": entry.szExeFile,
                })
                if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)
    return result


def process_tree_pids(root_pid: int, processes: list[dict] | None = None) -> set[int]:
    procs = processes if processes is not None else _snapshot_processes()
    children: dict[int, list[int]] = {}
    alive = set()
    for proc in procs:
        alive.add(proc["pid"])
        children.setdefault(proc["ppid"], []).append(proc["pid"])
    if root_pid not in alive:
        return set()
    out: set[int] = set()
    stack = [root_pid]
    while stack:
        pid = stack.pop()
        if pid in out:
            continue
        out.add(pid)
        stack.extend(children.get(pid, []))
    return out


def _read_pid(pid: int) -> dict | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        creation, exit_t, kernel_t, user_t = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        cpu = 0.0
        if kernel32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_t),
                                    ctypes.byref(kernel_t), ctypes.byref(user_t)):
            def ft(value: wt.FILETIME) -> int:
                return (value.dwHighDateTime << 32) | value.dwLowDateTime
            cpu = (ft(kernel_t) + ft(user_t)) / 1e7
        mem = PROCESS_MEMORY_COUNTERS_EX()
        mem.cb = ctypes.sizeof(mem)
        rss = private = 0
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(mem), mem.cb):
            rss = int(mem.WorkingSetSize)
            private = int(mem.PrivateUsage)
        io = IO_COUNTERS()
        read_b = write_b = 0
        if kernel32.GetProcessIoCounters(handle, ctypes.byref(io)):
            read_b = int(io.ReadTransferCount)
            write_b = int(io.WriteTransferCount)
        return {"rss": rss, "private": private, "cpu": cpu, "read": read_b, "write": write_b}
    finally:
        kernel32.CloseHandle(handle)


@dataclass
class TreeSample:
    pids: set[int]
    processes: list[tuple[int, str, int]]  # pid, exe, rss
    rss: int
    private: int
    cpu: float
    read: int
    write: int

    def as_dict(self, baseline: "TreeSample | None" = None) -> dict:
        data = {
            "pids": sorted(self.pids),
            "rss_bytes": self.rss,
            "private_bytes": self.private,
            "cpu_seconds": round(self.cpu, 4),
            "read_bytes": self.read,
            "write_bytes": self.write,
        }
        if baseline is not None:
            data["cpu_delta_seconds"] = round(self.cpu - baseline.cpu, 4)
            data["read_delta_bytes"] = self.read - baseline.read
            data["write_delta_bytes"] = self.write - baseline.write
        return data


def _sum_pids(pids: set[int], exe_filter=None) -> TreeSample:
    procs = _snapshot_processes()
    if exe_filter is not None:
        # Keep processes whose exe matches, plus all their descendants.
        parent_map = {p["pid"]: p["ppid"] for p in procs}
        selected: set[int] = set()
        for p in procs:
            if p["pid"] in pids and exe_filter(p["exe"]):
                # include this pid and all descendants
                children: dict[int, list[int]] = {}
                for q in procs:
                    children.setdefault(q["ppid"], []).append(q["pid"])
                stack = [p["pid"]]
                while stack:
                    cur = stack.pop()
                    if cur in selected:
                        continue
                    selected.add(cur)
                    stack.extend(children.get(cur, []))
        pids = selected
    rss = private = read = write = 0
    cpu = 0.0
    rows = []
    exe_by_pid = {p["pid"]: p["exe"] for p in procs}
    for pid in pids:
        info = _read_pid(pid)
        if info is None:
            continue
        rss += info["rss"]
        private += info["private"]
        cpu += info["cpu"]
        read += info["read"]
        write += info["write"]
        rows.append((pid, exe_by_pid.get(pid, ""), info["rss"]))
    return TreeSample(set(pids), rows, rss, private, cpu, read, write)


def sample_tree(root_pid: int, processes: list[dict] | None = None) -> TreeSample:
    pids = process_tree_pids(root_pid, processes)
    return _sum_pids(pids)


def sample_browser_tree(node_pid: int) -> TreeSample:
    """Chromium processes launched under the Playwright Node driver, excluding Node itself."""
    procs = _snapshot_processes()
    pids = process_tree_pids(node_pid, procs)
    return _sum_pids(pids, exe_filter=lambda name: "chrome" in name.lower() or "headless" in name.lower())


class Sampler:
    """Background sampler recording peak RSS/private and CPU/IO deltas over an interval."""

    def __init__(self, root_pid: int, *, browser_node_pid: int | None = None, interval: float = 0.1):
        self.root_pid = root_pid
        self.browser_node_pid = browser_node_pid
        self.interval = interval
        self._stop = False
        self.samples: list[dict] = []
        self.peak_app_rss = 0
        self.peak_app_private = 0
        self.peak_browser_rss = 0
        self.peak_browser_private = 0
        self._thread = None

    def _run(self) -> None:
        while not self._stop:
            procs = _snapshot_processes()
            app_pids = process_tree_pids(self.root_pid, procs)
            app = _sum_pids(app_pids)
            browser = None
            if self.browser_node_pid:
                bpids = process_tree_pids(self.browser_node_pid, procs)
                browser = _sum_pids(bpids, exe_filter=lambda name: "chrome" in name.lower() or "headless" in name.lower())
                self.peak_browser_rss = max(self.peak_browser_rss, browser.rss)
                self.peak_browser_private = max(self.peak_browser_private, browser.private)
            self.peak_app_rss = max(self.peak_app_rss, app.rss)
            self.peak_app_private = max(self.peak_app_private, app.private)
            self.samples.append({
                "t": time.perf_counter(),
                "app_rss": app.rss,
                "app_private": app.private,
                "app_cpu": app.cpu,
                "app_read": app.read,
                "app_write": app.write,
                "browser_rss": browser.rss if browser else 0,
                "browser_private": browser.private if browser else 0,
                "browser_cpu": browser.cpu if browser else 0.0,
                "browser_read": browser.read if browser else 0,
                "browser_write": browser.write if browser else 0,
            })
            time.sleep(self.interval)

    def start(self) -> "Sampler":
        import threading
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> dict:
        self._stop = True
        if self._thread:
            self._thread.join(timeout=2)
        return {
            "samples": len(self.samples),
            "peak_app_rss_bytes": self.peak_app_rss,
            "peak_app_private_bytes": self.peak_app_private,
            "peak_browser_rss_bytes": self.peak_browser_rss,
            "peak_browser_private_bytes": self.peak_browser_private,
        }


def process_is_alive(pid: int) -> bool:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = wt.DWORD()
        kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def kill_tree(pid: int) -> None:
    import subprocess
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20)
