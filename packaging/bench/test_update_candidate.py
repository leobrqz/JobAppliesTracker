#!/usr/bin/env python3
"""Isolated-profile update verification for the final candidate.

Checks:
1. final signed manifest verifies with the maintained cryptography verifier;
2. tampered signature, tampered manifest and tampered ZIP are rejected;
3. a valid future v0.3.1 payload upgrades an isolated v0.2.9 candidate install
   via the launcher with data/.env preserved;
4. a broken v0.3.2 payload is rolled back to v0.3.1 by the candidate launcher.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))
import harness  # noqa: E402

from app.services import updater  # noqa: E402
from app.services.updater import UpdateError  # noqa: E402

PACKAGE_NAME = "JobTracker-Windows-x64"


def log(message: str) -> None:
    print(f"[update-check] {message}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-zip", default=str(ROOT / "dist-candidate" / "JobTracker-Windows-x64-0.3.1.zip"))
    parser.add_argument("--out", default=str(ROOT / "reports" / "item102" / "evidence" / "update-verification.json"))
    args = parser.parse_args()
    zip_path = Path(args.candidate_zip).resolve()
    manifest_bytes = (zip_path.parent / "update-manifest.json").read_bytes()
    signature_bytes = (zip_path.parent / "update-manifest.sig").read_bytes()
    work = Path(r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\work\update check") / str(os.getpid())
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    meta = harness.extract_zip(zip_path, work / "install path with spaces")
    root = Path(meta["extracted_root"]) / PACKAGE_NAME
    data_dir = work / "profile data"
    data_dir.mkdir(parents=True)
    results: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append({"check": name, "ok": bool(ok), "detail": detail[:500]})
        log(("PASS " if ok else "FAIL ") + name + (f" - {detail[:180]}" if not ok else ""))

    def expect_reject(name: str, manifest_b: bytes, signature_b: bytes, archive: Path) -> None:
        try:
            updater.stage_verified_archive(archive, manifest_b, signature_b, data_dir / ("reject " + name))
        except UpdateError as error:
            check(name, True, str(error))
        else:
            check(name, False, "unexpectedly accepted")

    try:
        # 1-2. Cryptography verifier and rejection paths.
        manifest = updater.validate_manifest(manifest_bytes, signature_bytes)
        check("valid signed manifest verifies (cryptography)", manifest["version"] == "0.3.1", str(manifest))
        bad_sig = bytearray(signature_bytes.strip())
        bad_sig[0] = ord("A") if bad_sig[0] != ord("A") else ord("B")
        expect_reject("tampered manifest signature rejected", manifest_bytes, bytes(bad_sig) + b"\n", zip_path)
        tampered_manifest = manifest_bytes.replace(b'"version":"0.3.1"', b'"version":"0.3.2"')
        if tampered_manifest == manifest_bytes:
            tampered_manifest = manifest_bytes.replace(b'"version": "0.3.1"', b'"version": "0.3.2"')
        expect_reject("tampered manifest bytes rejected", tampered_manifest, signature_bytes, zip_path)
        tampered_zip = work / "tampered-candidate.zip"
        blob = bytearray(zip_path.read_bytes())
        blob[-1] ^= 0xFF
        tampered_zip.write_bytes(bytes(blob))
        expect_reject("tampered ZIP rejected (SHA-256)", manifest_bytes, signature_bytes, tampered_zip)
        short_blob = bytearray(zip_path.read_bytes()[:-10])
        short_zip = work / "truncated-candidate.zip"
        short_zip.write_bytes(bytes(short_blob))
        expect_reject("truncated ZIP rejected (size)", manifest_bytes, signature_bytes, short_zip)

        # 3. Valid future update on isolated simulated v0.2.9 install.
        version_file = root / "app" / "version.json"
        vdata = json.loads(version_file.read_text(encoding="utf-8"))
        vdata.update({"version": "0.2.9", "tag": "v0.2.9"})
        version_file.write_text(json.dumps(vdata, indent=2) + "\n", encoding="utf-8")
        harness.copy_profile(Path(r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\fixtures\voluminous"), data_dir)
        env_path = data_dir / ".env"
        env_path.write_text((root / "app" / "config.example.env").read_text(encoding="utf-8") + "\nJOBAPPLIES_TEST_SENTINEL=update-round2\n", encoding="utf-8")
        app = harness.AppInstance(root, data_dir, work)
        app.launch()
        runtime, _ready = app.wait_ready(timeout=150)
        check("simulated old v0.2.9 candidate launched", runtime.get("version") == "0.2.9", str(runtime))
        platforms_status, platforms_body, _ct = harness.http_get(runtime["backendUrl"] + "/api/job-platforms/")
        platforms = json.loads(platforms_body)
        req = urllib.request.Request(
            runtime["backendUrl"] + "/api/applications/",
            data=json.dumps({
                "platform_id": platforms[0]["id"], "job_title": "Update Survival Role", "company": "Fictional Co",
                "work_mode": "remote", "current_stage": "application", "status": "active", "applied_at": "2026-12-14",
            }).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with harness.URL_OPENER.open(req, timeout=10) as response:
            created = json.loads(response.read())
        app_id = created["id"]
        old_pid = runtime["pid"]
        staged_manifest, stage_dir = updater.stage_verified_archive(zip_path, manifest_bytes, signature_bytes, data_dir)
        updater.request_apply(staged_manifest, stage_dir, data_dir=data_dir)
        deadline = time.time() + 150
        upgraded = None
        while time.time() < deadline:
            if app.runtime_file.exists():
                try:
                    current = json.loads(app.runtime_file.read_text(encoding="utf-8"))
                    if current.get("version") == "0.3.1" and current.get("pid") != old_pid:
                        if harness.http_get(current["url"], timeout=5)[0] == 200:
                            upgraded = current
                            break
                except Exception:
                    pass
            time.sleep(0.2)
        check("valid signed future update applied and relaunched", upgraded is not None and upgraded["version"] == "0.3.1", str(upgraded))
        if upgraded:
            app.runtime = upgraded
            status, body, _ct = harness.http_get(upgraded["backendUrl"] + "/api/applications/")
            rows = json.loads(body)
            check("data survived update", any(row.get("id") == app_id and row.get("job_title") == "Update Survival Role" for row in rows))
            check(".env sentinel survived update", "JOBAPPLIES_TEST_SENTINEL=update-round2" in env_path.read_text(encoding="utf-8"))
            status, html, ct = harness.http_get(upgraded["url"])
            text = html.decode("utf-8", "replace") if isinstance(html, bytes) else html
            check("static UI available after update", status == 200 and "JobTracker" in text)
            status, script, _ct = harness.http_get(upgraded["backendUrl"] + "/runtime-config")
            script_text = script.decode("utf-8", "replace") if isinstance(script, bytes) else script
            check("runtime-config contains preload map", "routeChunks" in script_text and "/applications" in script_text, script_text[:160])

            # 4. Broken v0.3.2 rollback by candidate launcher.
            stage32 = data_dir / "updates" / "0.3.2"
            payload = stage32 / "payload"
            payload.mkdir(parents=True, exist_ok=True)
            shutil.copytree(root / "app", payload / "app")
            shutil.copy2(root / "JobTracker.exe", payload / "JobTracker.exe")
            vp = payload / "app" / "version.json"
            badv = json.loads(vp.read_text(encoding="utf-8"))
            badv.update({"version": "0.3.2", "tag": "v0.3.2"})
            vp.write_text(json.dumps(badv, indent=2) + "\n", encoding="utf-8")
            broken = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "where.exe"
            shutil.copy2(broken, payload / "app" / "backend" / "jat-backend.exe")
            fake_sha = "b" * 64
            (stage32 / "ready.json").write_text(json.dumps({
                "version": "0.3.2", "tag": "v0.3.2", "asset": "broken.zip", "sha256": fake_sha, "size": 1,
            }), encoding="utf-8")
            update_dir = data_dir / "update"
            update_dir.mkdir(parents=True, exist_ok=True)
            (update_dir / "apply-request.json").write_text(json.dumps({
                "version": "0.3.2", "tag": "v0.3.2", "asset": "broken.zip", "sha256": fake_sha,
                "stage": str(stage32), "requested_at": "2026-12-14T00:00:00Z",
            }), encoding="utf-8")
            current_pid = upgraded["pid"]
            deadline = time.time() + 150
            rolled = None
            while time.time() < deadline:
                if app.runtime_file.exists():
                    try:
                        current = json.loads(app.runtime_file.read_text(encoding="utf-8"))
                        if current.get("version") == "0.3.1" and current.get("pid") != current_pid:
                            if harness.http_get(current["url"], timeout=5)[0] == 200:
                                rolled = current
                                break
                    except Exception:
                        pass
                time.sleep(0.2)
            check("broken future update rolled back to 0.3.1", rolled is not None, str(rolled))
            if rolled:
                app.runtime = rolled
                status, body, _ct = harness.http_get(rolled["backendUrl"] + "/api/applications/")
                rows = json.loads(body)
                check("data preserved after rollback", any(row.get("id") == app_id for row in rows))
                check(".env preserved after rollback", "JOBAPPLIES_TEST_SENTINEL=update-round2" in env_path.read_text(encoding="utf-8"))
                check("rollback error recorded", (update_dir / "last-error.json").is_file())
        # Bundled cryptography presence evidence
        rust = root / "app" / "backend" / "_internal" / "cryptography" / "hazmat" / "bindings" / "_rust.pyd"
        check("bundled cryptography native verifier present", rust.is_file() and rust.stat().st_size > 1_000_000, str(rust))
        check("own Ed25519 implementation removed", not (ROOT / "backend" / "app" / "services" / "ed25519_verify.py").exists())
        app.stop()
    finally:
        try:
            app.stop()
        except Exception:
            pass
    out = {"candidate_zip": str(zip_path), "checks": len(results), "failed": sum(1 for r in results if not r["ok"]), "results": results}
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    log(f"{out['checks']} checks, {out['failed']} failures -> {out_path}")
    if out["failed"] == 0:
        shutil.rmtree(work, ignore_errors=True)
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
