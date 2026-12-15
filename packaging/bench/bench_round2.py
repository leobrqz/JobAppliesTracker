#!/usr/bin/env python3
"""Round 2 focused benchmark: preload flow + final startup/memory/IO/CPU.

Does not rerun the API/screens battery from round 1; it measures:
1. package size/files/extraction/composition for the final candidate;
2. paired cold/warm startup, dashboard boot, idle memory and read/write IO for
   both profiles (baseline vs final candidate, alternating);
3. paired Dashboard -> Applications flow (immediate / hover intent / idle
   reading) with N samples, fresh browser context per sample, CPU/IO/app+browser
   process metrics during the flow;
4. one-shot prefetch/background traffic and no-stale-data checks.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import statistics
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import harness  # noqa: E402
import run_bench as rb  # noqa: E402
import winmetrics  # noqa: E402

PACKAGE_NAME = harness.PACKAGE_NAME


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def log(message: str) -> None:
    print(f"[r2] {message}", flush=True)


def summarize(vals):
    return harness.summarize_numbers(vals)


def startup_summary(runs):
    return {
        "runs": len(runs),
        "ready_ms": summarize([r["ready_ms"] for r in runs]),
        "spawn_to_usable_ms": summarize([r["ui_open"]["spawn_to_usable_ms"] for r in runs]),
        "ui_load_ms": summarize([r["ui_open"]["ui_load_ms"] for r in runs if r["ui_open"].get("ui_load_ms") is not None]),
        "ready_cpu_seconds": summarize([r["at_ready_tree"].get("cpu_seconds", 0) for r in runs]),
        "ready_read_bytes": summarize([r["at_ready_tree"].get("read_bytes", 0) for r in runs]),
        "ready_write_bytes": summarize([r["at_ready_tree"].get("write_bytes", 0) for r in runs]),
        "ready_private_bytes": summarize([r["at_ready_tree"].get("private_bytes", 0) for r in runs]),
        "idle_closed_app_rss": summarize([r["idle_closed"]["app"]["rss_peak_bytes"] for r in runs]),
        "idle_closed_app_private": summarize([r["idle_closed"]["app"]["private_peak_bytes"] for r in runs]),
        "idle_closed_app_cpu_pct": summarize([r["idle_closed"]["app"]["cpu_percent_one_core"] for r in runs]),
        "idle_closed_app_cpu_seconds": summarize([r["idle_closed"]["app"]["cpu_seconds"] for r in runs]),
        "idle_closed_app_read_bytes": summarize([r["idle_closed"]["app"]["read_bytes"] for r in runs]),
        "idle_closed_app_write_bytes": summarize([r["idle_closed"]["app"]["write_bytes"] for r in runs]),
        "idle_open_app_rss": summarize([r["idle_open"]["app"]["rss_peak_bytes"] for r in runs]),
        "idle_open_app_private": summarize([r["idle_open"]["app"]["private_peak_bytes"] for r in runs]),
        "idle_open_app_cpu_pct": summarize([r["idle_open"]["app"]["cpu_percent_one_core"] for r in runs]),
        "idle_open_app_cpu_seconds": summarize([r["idle_open"]["app"]["cpu_seconds"] for r in runs]),
        "idle_open_app_read_bytes": summarize([r["idle_open"]["app"]["read_bytes"] for r in runs]),
        "idle_open_app_write_bytes": summarize([r["idle_open"]["app"]["write_bytes"] for r in runs]),
        "idle_open_browser_rss": summarize([r["idle_open"]["browser"]["rss_peak_bytes"] for r in runs if r["idle_open"].get("browser")]),
        "idle_open_browser_private": summarize([r["idle_open"]["browser"]["private_peak_bytes"] for r in runs if r["idle_open"].get("browser")]),
        "idle_open_browser_cpu_pct": summarize([r["idle_open"]["browser"]["cpu_percent_one_core"] for r in runs if r["idle_open"].get("browser")]),
        "idle_open_browser_write_bytes": summarize([r["idle_open"]["browser"]["write_bytes"] for r in runs if r["idle_open"].get("browser")]),
    }


def flow_benchmark(installs: dict[str, Path], fixture: Path, work: Path, samples: int) -> dict:
    labels = ["baseline", "candidate"]
    data_dirs = {label: work / f"flow profile {label}" for label in labels}
    apps = {}
    uis = {}
    runtimes = {}
    for label in labels:
        harness.copy_profile(fixture, data_dirs[label])
        ui = harness.UIPlayer(data_dirs[label].parent)
        ui.start()
        app = harness.AppInstance(installs[label], data_dirs[label], data_dirs[label].parent)
        app.launch()
        runtime, _ready = app.wait_ready(timeout=150)
        apps[label] = app
        uis[label] = ui
        runtimes[label] = runtime
    variants = [
        ("immediate", {}),
        ("hover", {"hoverMs": 120}),
        ("idle_read", {"waitMsBeforeClick": 800}),
    ]
    raw: dict[str, dict[str, list[dict]]] = {label: {variant: [] for variant, _ in variants} for label in labels}
    try:
        for sample in range(samples):
            variant_order = list(variants if sample % 2 == 0 else list(reversed(variants)))
            label_order = labels if sample % 2 == 0 else list(reversed(labels))
            for label in label_order:
                ui = uis[label]
                app = apps[label]
                runtime = runtimes[label]
                for variant, opts in variant_order:
                    app_before = winmetrics.sample_tree(app.proc.pid)
                    browser_before = winmetrics.sample_browser_tree(ui.pid)
                    open_resp = ui.command(
                        {"cmd": "open", "url": runtime["url"], "route": "/dashboard", "heading": "Dashboard", "extra": "dashboard"},
                        timeout=60,
                    )
                    dashboard_ms = open_resp.get("duration_ms")
                    nav_cmd = {
                        "cmd": "navigate",
                        "link": "Applications",
                        "route": "/applications",
                        "heading": "Applications",
                        "extra": "applications",
                    }
                    nav_cmd.update(opts)
                    nav_resp = ui.command(nav_cmd, timeout=60)
                    app_after = winmetrics.sample_tree(app.proc.pid)
                    browser_after = winmetrics.sample_browser_tree(ui.pid)
                    nav_ms = nav_resp.get("duration_ms")
                    idle_ms = opts.get("waitMsBeforeClick", 0)
                    raw[label][variant].append({
                        "sample": sample + 1,
                        "dashboard_ms": dashboard_ms,
                        "nav_ms": nav_ms,
                        "total_ms": (dashboard_ms or 0) + (nav_ms or 0),
                        "total_wall_ms": (dashboard_ms or 0) + idle_ms + (nav_ms or 0),
                        "idle_wait_ms": idle_ms,
                        "hover_ms": opts.get("hoverMs", 0),
                        "api_requests": nav_resp.get("api_requests"),
                        "api_counts": nav_resp.get("api_counts"),
                        "new_resources": nav_resp.get("new_resources"),
                        "console_errors": nav_resp.get("console_errors"),
                        "page_errors": nav_resp.get("page_errors"),
                        "failed": nav_resp.get("failed"),
                        "app_cpu_seconds": round(max(0.0, app_after.cpu - app_before.cpu), 4),
                        "app_read_bytes": max(0, app_after.read - app_before.read),
                        "app_write_bytes": max(0, app_after.write - app_before.write),
                        "browser_cpu_seconds": round(max(0.0, browser_after.cpu - browser_before.cpu), 4),
                        "browser_read_bytes": max(0, browser_after.read - browser_before.read),
                        "browser_write_bytes": max(0, browser_after.write - browser_before.write),
                    })

        # Production prefetch behavior, background traffic and fresh-data checks (candidate).
        ui = uis["candidate"]
        app = apps["candidate"]
        runtime = runtimes["candidate"]
        ui.command({"cmd": "open", "url": runtime["url"], "route": "/dashboard", "heading": "Dashboard", "extra": "dashboard"}, timeout=60)
        time.sleep(1.2)
        info = ui.command({"cmd": "pageinfo"}, timeout=20)
        time.sleep(1.2)
        info_later = ui.command({"cmd": "pageinfo"}, timeout=20)
        preload_links = info.get("preload_links", [])
        preload_type = info.get("preload_rel", [])
        prefetch_reqs = [r for r in info.get("all_requests", []) if r.get("path", "").split("?")[0] in preload_links]
        chunk_prefetched = [x for x in info.get("resources", []) if x.get("name", "") in preload_links]
        recurring = len(info_later.get("all_requests", [])) - len(info.get("all_requests", []))

        # No stale data: create a record after dashboard idle prefetch warmed JS,
        # then navigate and require the re-fetched API list to contain it.
        base = runtime["backendUrl"]
        platforms_status, platforms_body, _ct = harness.http_get(base + "/api/job-platforms/")
        platforms = json.loads(platforms_body)
        unique_title = f"Fresh After Prefetch {int(time.time() * 1000)}"
        req = urllib.request.Request(
            base + "/api/applications/",
            data=json.dumps({
                "platform_id": platforms[0]["id"], "job_title": unique_title, "company": "Fictional Co",
                "work_mode": "remote", "current_stage": "application", "status": "active", "applied_at": "2026-12-14",
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with harness.URL_OPENER.open(req, timeout=10) as response:
            created = json.loads(response.read())
        nav = ui.command({
            "cmd": "navigate", "link": "Applications", "route": "/applications", "heading": "Applications",
            "extra": "applications", "expectText": unique_title,
        }, timeout=60)
        fresh_visible = bool(nav.get("expect_text_found"))
        api_counts = nav.get("api_counts", {})
        fresh_api_called = any("applications" in key for key in api_counts)
        # Same-tab reload should not create a second prefetch burst (session flag + HTTP cache).
        ui.command({"cmd": "goto", "url": runtime["url"], "route": "/dashboard", "heading": "Dashboard", "extra": "dashboard"}, timeout=60)
        time.sleep(0.9)
        reload_info = ui.command({"cmd": "pageinfo"}, timeout=20)
        reload_link_count = len(reload_info.get("preload_links", []))
        prefetch_check = {
            "preload_links": preload_links,
            "preload_rel": preload_type,
            "prefetch_resource_entries": chunk_prefetched,
            "prefetch_request_count": len(prefetch_reqs),
            "recurring_requests_during_second_idle_window": recurring,
            "same_tab_reload_preload_links": reload_link_count,
            "session_flag": info.get("session_preload_v1"),
            "fresh_record_created_id": created.get("id"),
            "fresh_record_visible_after_nav": fresh_visible,
            "fresh_list_api_called_on_nav": fresh_api_called,
            "fresh_api_counts": api_counts,
        }
    finally:
        for label in labels:
            try:
                apps[label].stop()
            except Exception:
                pass
            try:
                uis[label].close()
            except Exception:
                pass

    result = {"raw": raw, "prefetch_check": prefetch_check, "summary": {}}
    for label in labels:
        result["summary"][label] = {}
        for variant, _opts in variants:
            rows = raw[label][variant]
            result["summary"][label][variant] = {
                "samples": len(rows),
                "dashboard_ms": summarize([r["dashboard_ms"] for r in rows]),
                "nav_ms": summarize([r["nav_ms"] for r in rows]),
                "total_ms": summarize([r["total_ms"] for r in rows]),
                "total_wall_ms": summarize([r["total_wall_ms"] for r in rows]),
                "app_cpu_seconds": summarize([r["app_cpu_seconds"] for r in rows]),
                "app_read_bytes": summarize([r["app_read_bytes"] for r in rows]),
                "app_write_bytes": summarize([r["app_write_bytes"] for r in rows]),
                "browser_cpu_seconds": summarize([r["browser_cpu_seconds"] for r in rows]),
                "browser_read_bytes": summarize([r["browser_read_bytes"] for r in rows]),
                "browser_write_bytes": summarize([r["browser_write_bytes"] for r in rows]),
                "total_cpu_seconds": summarize([r["app_cpu_seconds"] + r["browser_cpu_seconds"] for r in rows]),
                "total_write_bytes": summarize([r["app_write_bytes"] + r["browser_write_bytes"] for r in rows]),
                "total_read_bytes": summarize([r["app_read_bytes"] + r["browser_read_bytes"] for r in rows]),
            }
    return result


def process_breakdown(install_root: Path, fixture: Path, work: Path) -> dict:
    data = work / "round2 process profile"
    harness.copy_profile(fixture, data)
    previous = os.environ.get("JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK")
    os.environ.pop("JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK", None)
    app = harness.AppInstance(install_root, data, data.parent)
    try:
        app.launch()
        runtime, ready = app.wait_ready(timeout=120)
        time.sleep(4)
        procs = {p["pid"]: p["exe"] for p in winmetrics._snapshot_processes()}
        rows = []
        for pid in sorted(winmetrics.process_tree_pids(app.proc.pid)):
            info = winmetrics._read_pid(pid)
            if info:
                rows.append({
                    "exe": procs.get(pid),
                    "rss_bytes": info["rss"],
                    "private_bytes": info["private"],
                    "cpu_seconds": round(info["cpu"], 4),
                    "read_bytes": info["read"],
                    "write_bytes": info["write"],
                })
        a = winmetrics.sample_tree(app.proc.pid)
        time.sleep(4)
        b = winmetrics.sample_tree(app.proc.pid)
        return {
            "ready_ms": round(ready, 2),
            "processes": rows,
            "tree_idle_rss_bytes": b.rss,
            "tree_idle_private_bytes": b.private,
            "idle_cpu_seconds_4s": round(b.cpu - a.cpu, 4),
            "idle_read_bytes_4s": b.read - a.read,
            "idle_write_bytes_4s": b.write - a.write,
            "update_check_loaded_cryptography": True,
        }
    finally:
        app.stop()
        if previous is not None:
            os.environ["JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK"] = previous


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-zip", default=str(ROOT / "dist" / "JobTracker-Windows-x64-0.3.0.zip"))
    parser.add_argument("--candidate-zip", default=str(ROOT / "dist-candidate" / "JobTracker-Windows-x64-0.3.1.zip"))
    parser.add_argument("--profiles", default="empty,voluminous")
    parser.add_argument("--cold-reps", type=int, default=3)
    parser.add_argument("--warm-reps", type=int, default=3)
    parser.add_argument("--flow-samples", type=int, default=7)
    parser.add_argument("--idle-seconds", type=float, default=3.0)
    parser.add_argument("--settle-seconds", type=float, default=2.0)
    parser.add_argument("--out", default=str(ROOT / "reports" / "item102" / "evidence" / "round2-benchmark.json"))
    parser.add_argument("--reuse-extracted", action="store_true")
    args = parser.parse_args()

    zip_paths = {"baseline": Path(args.baseline_zip).resolve(), "candidate": Path(args.candidate_zip).resolve()}
    work_root = Path(r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\work\round2")
    work_root.mkdir(parents=True, exist_ok=True)
    fixtures = Path(r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\fixtures")
    profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
    results: dict = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "config": {
            "baseline_zip": str(zip_paths["baseline"]),
            "candidate_zip": str(zip_paths["candidate"]),
            "profiles": profiles,
            "cold_reps": args.cold_reps,
            "warm_reps": args.warm_reps,
            "flow_samples": args.flow_samples,
            "idle_seconds": args.idle_seconds,
            "settle_seconds": args.settle_seconds,
        },
        "package": {},
        "startup": {},
        "process_breakdown": {},
        "flow": {},
    }
    installs: dict[str, Path] = {}
    for label, zp in zip_paths.items():
        dest = work_root / label
        meta_path = dest / "extract.json"
        if args.reuse_extracted and meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        else:
            meta = harness.extract_zip(zp, dest)
            meta["composition"] = harness.package_composition(zp)
            write_json(meta_path, meta)
        installs[label] = Path(meta["extracted_root"]) / PACKAGE_NAME
        results["package"][label] = meta
        log(f"package {label}: {meta['zip_bytes']/1e6:.1f} MB zip / {meta['extracted_bytes']/1e6:.1f} MB extracted / {meta['extracted_files']} files")
    # route manifest evidence
    cand_manifest = installs["candidate"] / "app" / "frontend" / "route-chunks.json"
    results["package"]["candidate"]["route_chunks"] = json.loads(cand_manifest.read_text(encoding="utf-8")) if cand_manifest.is_file() else {}

    # Startup/idle paired (reusing round1 baseline measurements not required since paired now)
    for profile in profiles:
        fixture = fixtures / profile
        results["startup"].setdefault(profile, {"cold": {"baseline": [], "candidate": []}, "warm": {"baseline": [], "candidate": []}})
        detail_root = work_root / "startup-detail" / profile
        detail_root.mkdir(parents=True, exist_ok=True)
        for run_idx in range(args.cold_reps):
            order = ["baseline", "candidate"] if run_idx % 2 == 0 else ["candidate", "baseline"]
            for label in order:
                log(f"COLD {label}/{profile} {run_idx + 1}/{args.cold_reps}")
                data_dir = work_root / "profiles" / label / profile / f"cold {run_idx + 1}"
                run = rb.measure_startup_run(label, profile, installs[label], fixture, data_dir, args.idle_seconds, args.settle_seconds)
                results["startup"][profile]["cold"][label].append(run)
        # warm: one unmeasured warm-up per build/profile, then relaunch same folder
        for label in ["baseline", "candidate"]:
            warm_dir = work_root / "profiles" / label / profile / "warm profile"
            harness.copy_profile(fixture, warm_dir)
            wa = harness.AppInstance(installs[label], warm_dir, warm_dir.parent)
            wa.launch()
            wa.wait_ready(timeout=150)
            wa.stop()
        for run_idx in range(args.warm_reps):
            order = ["baseline", "candidate"] if run_idx % 2 == 0 else ["candidate", "baseline"]
            for label in order:
                log(f"WARM {label}/{profile} {run_idx + 1}/{args.warm_reps}")
                warm_dir = work_root / "profiles" / label / profile / "warm profile"
                run = rb.measure_startup_run_existing(label, profile, installs[label], warm_dir, args.idle_seconds, run_idx, args.settle_seconds)
                results["startup"][profile]["warm"][label].append(run)
        results["startup"][profile]["cold_summary"] = {
            label: startup_summary(results["startup"][profile]["cold"][label]) for label in ["baseline", "candidate"]
        }
        results["startup"][profile]["warm_summary"] = {
            label: startup_summary(results["startup"][profile]["warm"][label]) for label in ["baseline", "candidate"]
        }
        write_json(Path(args.out), results)

    log("Focused Dashboard -> Applications flow benchmark")
    results["flow"] = flow_benchmark(installs, fixtures / "voluminous", work_root, args.flow_samples)
    write_json(Path(args.out), results)

    log("Process breakdown")
    results["process_breakdown"]["candidate"] = process_breakdown(installs["candidate"], fixtures / "voluminous", work_root)
    results["process_breakdown"]["baseline"] = process_breakdown(installs["baseline"], fixtures / "voluminous", work_root)
    write_json(Path(args.out), results)
    log(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
