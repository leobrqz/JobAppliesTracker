#!/usr/bin/env python3
"""Real cross-version signed update + rollback test.

1. Extracts the immutable published v0.3.0 baseline into a disposable path with spaces.
2. Launches v0.3.0, saves an application and a .env sentinel.
3. Stages the candidate v0.3.1 ZIP using the *old v0.3.0 updater code* from git HEAD
   (proving the immutable old validator accepts the new static package layout).
4. The old launcher swaps app+EXE, relaunches v0.3.1 and the data survives.
5. Then a broken v0.3.2 staged update is rolled back by the candidate launcher to v0.3.1.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import harness  # noqa: E402

PACKAGE_NAME = "JobTracker-Windows-x64"


def log(message: str) -> None:
    print(f"[cross] {message}", flush=True)


def load_old_updater(tmp: Path):
    source = subprocess.check_output(
        ["git", "show", "HEAD:backend/app/services/updater.py"], cwd=str(ROOT), text=True
    )
    path = tmp / "old_updater.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("old_updater", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    sys.modules["old_updater"] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-zip", default=str(ROOT / "dist" / "JobTracker-Windows-x64-0.3.0.zip"))
    parser.add_argument("--candidate-zip", default=str(ROOT / "dist-candidate" / "JobTracker-Windows-x64-0.3.1.zip"))
    parser.add_argument("--out", default=str(ROOT / "reports" / "item102" / "evidence" / "cross-version-update.json"))
    args = parser.parse_args()
    baseline_zip = Path(args.baseline_zip).resolve()
    candidate_zip = Path(args.candidate_zip).resolve()
    candidate_dir = candidate_zip.parent
    manifest_bytes = (candidate_dir / "update-manifest.json").read_bytes()
    signature_bytes = (candidate_dir / "update-manifest.sig").read_bytes()

    work = Path(r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\work\cross version") / str(os.getpid())
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    install_parent = work / "install path with spaces"
    meta = harness.extract_zip(baseline_zip, install_parent)
    root = install_parent / PACKAGE_NAME
    data_dir = work / "profile data"
    data_dir.mkdir(parents=True)
    result: dict = {"baseline_zip": str(baseline_zip), "candidate_zip": str(candidate_zip), "steps": [], "ok": False}

    def step(name: str, ok: bool, detail: str = "") -> None:
        result["steps"].append({"step": name, "ok": bool(ok), "detail": detail[:500]})
        log(("PASS " if ok else "FAIL ") + name + (f" - {detail[:200]}" if not ok else ""))
        if not ok:
            raise AssertionError(f"{name}: {detail}")

    app = None
    try:
        old_updater = load_old_updater(work)
        app = harness.AppInstance(root, data_dir, work)
        app.launch()
        runtime, ready_ms = app.wait_ready(timeout=150)
        step("baseline v0.3.0 launched", runtime.get("version") == "0.3.0" and runtime.get("backendUrl") != runtime.get("url"), str(runtime))
        # Save data using the old baseline backend.
        client = harness
        status, body, _ct = harness.http_get(runtime["backendUrl"] + "/api/job-platforms/")
        platforms = json.loads(body)
        import urllib.request
        req = urllib.request.Request(
            runtime["backendUrl"] + "/api/applications/",
            data=json.dumps({
                "platform_id": platforms[0]["id"], "job_title": "Cross Version Role", "company": "Fictional Co",
                "work_mode": "remote", "current_stage": "application", "status": "active", "applied_at": "2026-12-01",
            }).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with harness.URL_OPENER.open(req, timeout=10) as response:
            created = json.loads(response.read())
        app_id = created["id"]
        env_path = data_dir / ".env"
        env_path.write_text(env_path.read_text(encoding="utf-8") + "\nJOBAPPLIES_TEST_SENTINEL=cross-version\n", encoding="utf-8")
        old_runtime_pid = runtime["pid"]

        # Old v0.3.0 updater validates and stages the new static export candidate.
        staged_manifest, stage_dir = old_updater.stage_verified_archive(
            candidate_zip, manifest_bytes, signature_bytes, data_dir
        )
        old_updater.request_apply(staged_manifest, stage_dir, data_dir=data_dir)
        step("old v0.3.0 updater accepted candidate payload", staged_manifest["version"] == "0.3.1", str(staged_manifest))

        # Old launcher swaps app+EXE and relaunches candidate.
        new_runtime = app.wait_ready  # noqa: F841 - clarity
        deadline = time.time() + 150
        upgraded = None
        while time.time() < deadline:
            if app.runtime_file.exists():
                try:
                    current = json.loads(app.runtime_file.read_text(encoding="utf-8"))
                    if current.get("version") == "0.3.1" and current.get("pid") != old_runtime_pid:
                        status_code, _b, _c = harness.http_get(current["url"], timeout=5)
                        if status_code == 200:
                            upgraded = current
                            break
                except Exception:
                    pass
            time.sleep(0.2)
        step("old launcher upgraded to candidate v0.3.1", upgraded is not None and upgraded["version"] == "0.3.1", str(upgraded))
        app.runtime = upgraded
        step("candidate shares single loopback origin", upgraded["url"].startswith(upgraded["backendUrl"]), str(upgraded))
        status, body, _ct = harness.http_get(upgraded["backendUrl"] + "/api/applications/")
        rows = json.loads(body)
        step("application survived v0.3.0 -> v0.3.1", any(row.get("id") == app_id and row.get("job_title") == "Cross Version Role" for row in rows), str(rows[:2]))
        step(".env sentinel survived update", "JOBAPPLIES_TEST_SENTINEL=cross-version" in env_path.read_text(encoding="utf-8"))
        status, html, ct = harness.http_get(upgraded["url"])
        html_text = html.decode("utf-8", "replace") if isinstance(html, bytes) else html
        step("candidate static UI served", status == 200 and "text/html" in ct and "JobTracker" in html_text, f"{status} {ct}")
        status, script, ct = harness.http_get(upgraded["backendUrl"] + "/runtime-config")
        script_text = script.decode("utf-8", "replace") if isinstance(script, bytes) else script
        step("runtime-config points to same origin", status == 200 and upgraded["backendUrl"] in script_text, script_text[:120])
        version_file = json.loads((root / "app" / "version.json").read_text(encoding="utf-8"))
        step("version.json is 0.3.1", version_file["version"] == "0.3.1", str(version_file))

        # Now stage a broken v0.3.2 update to verify candidate launcher rollback.
        stage_dir = data_dir / "updates" / "0.3.2"
        payload = stage_dir / "payload"
        payload.mkdir(parents=True, exist_ok=True)
        shutil.copytree(root / "app", payload / "app")
        shutil.copy2(root / "JobTracker.exe", payload / "JobTracker.exe")
        vp = payload / "app" / "version.json"
        vdata = json.loads(vp.read_text(encoding="utf-8"))
        vdata.update({"version": "0.3.2", "tag": "v0.3.2"})
        vp.write_text(json.dumps(vdata, indent=2) + "\n", encoding="utf-8")
        broken = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "where.exe"
        shutil.copy2(broken, payload / "app" / "backend" / "jat-backend.exe")
        fake_sha = "b" * 64
        (stage_dir / "ready.json").write_text(json.dumps({
            "version": "0.3.2", "tag": "v0.3.2", "asset": "broken.zip", "sha256": fake_sha, "size": 1,
        }), encoding="utf-8")
        update_dir = data_dir / "update"
        update_dir.mkdir(parents=True, exist_ok=True)
        current_pid = upgraded["pid"]
        (update_dir / "apply-request.json").write_text(json.dumps({
            "version": "0.3.2", "tag": "v0.3.2", "asset": "broken.zip", "sha256": fake_sha,
            "stage": str(stage_dir), "requested_at": "2026-12-14T00:00:00Z",
        }), encoding="utf-8")
        deadline = time.time() + 150
        rolled_back = None
        while time.time() < deadline:
            if app.runtime_file.exists():
                try:
                    current = json.loads(app.runtime_file.read_text(encoding="utf-8"))
                    if current.get("version") == "0.3.1" and current.get("pid") != current_pid:
                        status_code, _b, _c = harness.http_get(current["url"], timeout=5)
                        if status_code == 200:
                            rolled_back = current
                            break
                except Exception:
                    pass
            time.sleep(0.2)
        step("broken v0.3.2 rolled back to v0.3.1", rolled_back is not None and rolled_back["version"] == "0.3.1", str(rolled_back))
        app.runtime = rolled_back
        status, body, _ct = harness.http_get(rolled_back["backendUrl"] + "/api/applications/")
        rows = json.loads(body)
        step("data preserved after rollback", any(row.get("id") == app_id for row in rows))
        step(".env sentinel preserved after rollback", "JOBAPPLIES_TEST_SENTINEL=cross-version" in env_path.read_text(encoding="utf-8"))
        step("rollback error recorded", (update_dir / "last-error.json").is_file())
        step("pending marker cleared", not (update_dir / "pending.json").exists())
        result["ok"] = True
        app.stop()
    except Exception as error:
        result["error"] = str(error)
        log("FAILED: " + str(error))
        if app is not None:
            try:
                app.stop_via_binary = None
            except Exception:
                pass
    finally:
        if app is not None:
            try:
                app.stop()
            except Exception:
                pass
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if result["ok"]:
        shutil.rmtree(work, ignore_errors=True)
    else:
        log(f"Kept disposable folder: {work}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
