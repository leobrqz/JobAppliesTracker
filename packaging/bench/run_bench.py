#!/usr/bin/env python3
"""Alternating A/B benchmark for JobAppliesTracker portable ZIPs.

Example:
    backend/.venv/Scripts/python.exe packaging/bench/run_bench.py \
        --baseline-zip dist/JobTracker-Windows-x64-0.3.0.zip \
        --candidate-zip dist-candidate/JobTracker-Windows-x64-0.3.1.zip \
        --out reports/item102/evidence

Runs in disposable temp folders with paths containing spaces, never touches the
real user data folder, the repository database or a personal Chrome/desktop
browser. The headless Chromium used for UI flows is a separate process tree.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import harness  # noqa: E402
import winmetrics  # noqa: E402

PACKAGE_NAME = harness.PACKAGE_NAME

API_ENDPOINTS = [
    "/api/meta",
    "/api/meta/stats",
    "/api/dashboard/summary",
    "/api/dashboard/status-distribution",
    "/api/dashboard/recent-applications",
    "/api/dashboard/platform-ranking",
    "/api/dashboard/heatmap",
    "/api/applications/",
    "/api/applications/?status=active",
    "/api/applications/?q=Senior",
    "/api/applications/summary",
    "/api/applications/summary?q=Senior",
    "/api/companies/",
    "/api/job-platforms/",
    "/api/profile-experience/",
    "/api/profile-skills/",
    "/api/actions/?status=open",
    "/api/appointments/",
    "/api/insights/overview",
    "/api/insights/jobs/ranking?limit=50",
    "/api/interviews/",
]

FLOW_SCREENS = [
    ("Dashboard", "/dashboard", "Dashboard", "dashboard"),
    ("Applications", "/applications", "Applications", "applications"),
    ("Insights", "/insights", "Insights", None),
    ("Calendar", "/calendar", "Calendar", None),
    ("Settings", "/settings", "Settings", None),
    ("Companies", "/companies", "Companies", None),
    ("Platforms", "/platforms", "Platforms", None),
    ("Profile", "/profile", "My profile", None),
    ("Knowledge", "/knowledge", "Knowledge", None),
    ("Interviews", "/interviews", "Interview practice", None),
    ("Resume studio", "/studio", "Resume studio", None),
    ("Assistant", "/assistant", None, None),
]

MAIN_SCREENS = [
    ("dashboard", "/dashboard", "Dashboard", "dashboard"),
    ("applications", "/applications", "Applications", "applications"),
    ("insights", "/insights", "Insights", None),
    ("settings", "/settings", "Settings", None),
    ("profile", "/profile", "My profile", None),
    ("assistant", "/assistant", None, None),
]
EXTRA_SCREENS = [
    ("studio", "/studio", "Resume studio", None),
    ("calendar", "/calendar", "Calendar", None),
    ("companies", "/companies", "Companies", None),
    ("platforms", "/platforms", "Platforms", None),
    ("knowledge", "/knowledge", "Knowledge", None),
    ("interviews", "/interviews", "Interview practice", None),
]


def write_json(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def prepare_install(label: str, zip_path: Path, work: Path, reuse: bool) -> dict:
    target_parent = work / "install root with spaces" / label
    root = target_parent / PACKAGE_NAME
    meta_path = target_parent / "extract.json"
    if reuse and root.is_dir() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("zip_bytes") == zip_path.stat().st_size:
            harness.log(f"{label}: reusing extracted install at {root}")
            return meta
    meta = harness.extract_zip(zip_path, target_parent)
    meta["composition"] = harness.package_composition(zip_path)
    meta["label"] = label
    write_json(meta_path, meta)
    harness.log(
        f"{label}: extracted {meta['zip_bytes'] / 1e6:.1f} MB ZIP -> "
        f"{meta['extracted_files']} files / {meta['extracted_bytes'] / 1e6:.1f} MB in {meta['extract_seconds']}s"
    )
    return meta


def measure_startup_run(
    label: str,
    profile: str,
    install_root: Path,
    fixture: Path,
    data_dir: Path,
    idle_seconds: float,
    settle_seconds: float = 2.0,
) -> dict:
    harness.copy_profile(fixture, data_dir)
    work = data_dir.parent
    ui = harness.UIPlayer(work)
    result: dict = {"kind": "startup", "label": label, "profile": profile, "data_dir": str(data_dir)}
    try:
        ui.start()
        app = harness.AppInstance(install_root, data_dir, work)
        app.launch()
        pid = app.proc.pid
        sampler = winmetrics.Sampler(pid, browser_node_pid=ui.pid, interval=0.1).start()
        runtime, ready_ms = app.wait_ready()
        ready_snapshot = winmetrics.sample_tree(pid)
        result["runtime"] = {
            "url": runtime.get("url"),
            "backendUrl": runtime.get("backendUrl"),
            "frontendPort": runtime.get("frontendPort"),
            "backendPort": runtime.get("backendPort"),
            "version": runtime.get("version"),
        }
        result["ready_ms"] = round(ready_ms, 2)
        result["at_ready_tree"] = ready_snapshot.as_dict()
        open_started = time.perf_counter()
        open_response = ui.command(
            {"cmd": "open", "url": runtime["url"], "route": "/dashboard", "heading": "Dashboard", "extra": "dashboard"},
            timeout=60,
        )
        spawn_to_usable_ms = (time.perf_counter() - app._launch_time) * 1000
        result["ui_open"] = {
            "ok": open_response.get("ok"),
            "status": open_response.get("status"),
            "ui_load_ms": open_response.get("duration_ms"),
            "spawn_to_usable_ms": round(spawn_to_usable_ms, 2),
            "api_requests": open_response.get("api_requests"),
            "api_counts": open_response.get("api_counts"),
            "nav": open_response.get("nav"),
            "failed": open_response.get("failed"),
            "console_errors": open_response.get("console_errors"),
            "page_errors": open_response.get("page_errors"),
        }
        if settle_seconds > 0:
            time.sleep(settle_seconds)
        result["idle_open"] = harness.IdleMeasurement(pid, ui.pid, idle_seconds).run()
        ui.close()
        time.sleep(0.2)
        result["idle_closed"] = harness.IdleMeasurement(pid, None, idle_seconds).run()
        peaks = sampler.stop()
        result["peaks"] = peaks
        result["tree_after_run"] = winmetrics.sample_tree(pid).as_dict()
        app.stop()
    finally:
        if "app" in locals():
            app.stop()
        ui.close()
    return result


def measure_workload_run(
    label: str,
    profile: str,
    install_root: Path,
    fixture: Path,
    data_dir: Path,
    api_reps: int,
) -> dict:
    harness.copy_profile(fixture, data_dir)
    work = data_dir.parent
    result: dict = {"kind": "workload", "label": label, "profile": profile}
    ui = None
    try:
        # Phase 1: fresh process for API latencies (first call cold, repetitions warm).
        api_app = harness.AppInstance(install_root, data_dir, work)
        api_app.launch()
        runtime, ready_ms = api_app.wait_ready()
        result["ready_ms"] = round(ready_ms, 2)
        base = runtime["backendUrl"]
        result["api"] = harness.api_benchmark(base, API_ENDPOINTS, api_reps)
        api_app.stop()

        # Phase 2: fresh process for cold UI flows (no backend caches pre-warmed by API phase).
        ui = harness.UIPlayer(work)
        ui.start()
        app = harness.AppInstance(install_root, data_dir, work)
        app.launch()
        sampler = winmetrics.Sampler(app.proc.pid, browser_node_pid=ui.pid, interval=0.1).start()
        runtime, ui_ready_ms = app.wait_ready()
        result["ui_ready_ms"] = round(ui_ready_ms, 2)

        open_started = time.perf_counter()
        open_response = ui.command(
            {"cmd": "open", "url": runtime["url"], "route": "/dashboard", "heading": "Dashboard", "extra": "dashboard"},
            timeout=60,
        )
        result["open_dashboard"] = {
            "ok": open_response.get("ok"),
            "duration_ms": open_response.get("duration_ms"),
            "status": open_response.get("status"),
            "api_requests": open_response.get("api_requests"),
            "api_counts": open_response.get("api_counts"),
            "nav": open_response.get("nav"),
            "failed": open_response.get("failed"),
            "console_errors": open_response.get("console_errors"),
            "page_errors": open_response.get("page_errors"),
        }

        flows: dict = {"open_dashboard": result["open_dashboard"]}
        nav_apps = ui.command(
            {"cmd": "navigate", "link": "Applications", "route": "/applications", "heading": "Applications", "extra": "applications"},
            timeout=60,
        )
        flows["client_nav_applications"] = {
            "ok": nav_apps.get("ok"),
            "duration_ms": nav_apps.get("duration_ms"),
            "api_requests": nav_apps.get("api_requests"),
            "api_counts": nav_apps.get("api_counts"),
            "failed": nav_apps.get("failed"),
            "console_errors": nav_apps.get("console_errors"),
            "page_errors": nav_apps.get("page_errors"),
        }
        for query in ("Senior", "zzzz-no-match"):
            filt = ui.command({"cmd": "filter", "selector": "#applications-search", "text": query}, timeout=60)
            flows[f"filter_{query}"] = {
                "ok": filt.get("ok"),
                "duration_ms": filt.get("duration_ms"),
                "api_requests": filt.get("api_requests"),
                "api_counts": filt.get("api_counts"),
                "failed": filt.get("failed"),
                "console_errors": filt.get("console_errors"),
                "page_errors": filt.get("page_errors"),
            }
        # Clear the filter before saving.
        ui.command({"cmd": "filter", "selector": "#applications-search", "text": ""}, timeout=60)
        saved = ui.command(
            {"cmd": "saveApplication", "title": "Benchmark Saved Role", "company": "Benchmark Co"},
            timeout=60,
        )
        flows["save_application"] = {
            "ok": saved.get("ok"),
            "duration_ms": saved.get("duration_ms"),
            "api_requests": saved.get("api_requests"),
            "api_counts": saved.get("api_counts"),
            "created_visible": saved.get("created_visible"),
            "error": saved.get("error"),
            "failed": saved.get("failed"),
            "console_errors": saved.get("console_errors"),
            "page_errors": saved.get("page_errors"),
        }
        # Switch screens through the sidebar (client-side navigation).
        screens = {}
        for link, route, heading, extra in FLOW_SCREENS:
            if route == "/applications":
                continue  # already measured entering applications
            response = ui.command(
                {"cmd": "navigate", "link": link, "route": route, "heading": heading, "extra": extra},
                timeout=60,
            )
            screens[link] = {
                "ok": response.get("ok"),
                "duration_ms": response.get("duration_ms"),
                "api_requests": response.get("api_requests"),
                "api_counts": response.get("api_counts"),
                "error": response.get("error"),
                "failed": response.get("failed"),
                "console_errors": response.get("console_errors"),
                "page_errors": response.get("page_errors"),
            }
        flows["screen_switches"] = screens
        stats = ui.command({"cmd": "stats"}, timeout=15)
        flows["cumulative_api_counts"] = stats.get("api_counts")
        flows["final_tracker_state"] = stats.get("tracker_state")
        result["flows"] = flows
        result["peaks"] = sampler.stop()
        app.stop()
    finally:
        if "api_app" in locals():
            api_app.stop()
        if "app" in locals():
            app.stop()
        if ui is not None:
            ui.close()
    return result


def capture_screenshots(
    label: str,
    profile: str,
    install_root: Path,
    fixture: Path,
    data_dir: Path,
    output_dir: Path,
) -> list[dict]:
    harness.copy_profile(fixture, data_dir)
    work = data_dir.parent
    ui = harness.UIPlayer(work)
    captured: list[dict] = []
    previous_update_flag = os.environ.get("JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK")
    os.environ["JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK"] = "1"
    try:
        ui.start()
        app = harness.AppInstance(install_root, data_dir, work)
        app.launch()
        runtime, _ready = app.wait_ready()
        base_url = runtime["url"].replace("/dashboard", "")
        screens = MAIN_SCREENS if profile == "empty" else MAIN_SCREENS + EXTRA_SCREENS
        for name, route, heading, extra in screens:
            for theme in ("light", "dark"):
                path = output_dir / label / profile / f"{name}-{theme}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                response = ui.command(
                    {
                        "cmd": "screenshot",
                        "url": base_url + route,
                        "path": str(path),
                        "theme": theme,
                        "colorScheme": theme,
                        "route": route,
                        "heading": heading,
                        "extra": extra,
                        "fullPage": True,
                    },
                    timeout=60,
                )
                captured.append({
                    "label": label,
                    "profile": profile,
                    "screen": name,
                    "theme": theme,
                    "path": str(path),
                    "ok": response.get("ok"),
                    "console_errors": response.get("console_errors"),
                    "page_errors": response.get("page_errors"),
                    "failed": response.get("failed"),
                    "error": response.get("error"),
                })
                if not response.get("ok"):
                    harness.log(f"screenshot failed {label}/{profile}/{name}-{theme}: {response.get('error')}")
        app.stop()
    finally:
        if "app" in locals():
            app.stop()
        ui.close()
        if previous_update_flag is None:
            os.environ.pop("JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK", None)
        else:
            os.environ["JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK"] = previous_update_flag
    return captured


def aggregate(raw: dict) -> dict:
    summary = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "labels": {},
    }
    for label, data in raw.get("builds", {}).items():
        entry: dict = {"package": data["package"], "profiles": {}}
        for profile, pdata in data.get("profiles", {}).items():
            prof: dict = {"startup": {}, "workload": {}, "screenshots": pdata.get("screenshots", [])}
            for kind in ("cold", "warm"):
                runs = pdata.get(kind, [])
                if runs:
                    prof["startup"][kind] = {
                        "runs": len(runs),
                        "ready_ms": harness.summarize_numbers([r["ready_ms"] for r in runs]),
                        "ready_cpu_seconds": harness.summarize_numbers([r["at_ready_tree"].get("cpu_seconds", 0) for r in runs]),
                        "ready_read_bytes": harness.summarize_numbers([r["at_ready_tree"].get("read_bytes", 0) for r in runs]),
                        "ready_private_bytes": harness.summarize_numbers([r["at_ready_tree"].get("private_bytes", 0) for r in runs]),
                        "ui_load_ms": harness.summarize_numbers([r["ui_open"]["ui_load_ms"] for r in runs if r["ui_open"].get("ui_load_ms") is not None]),
                        "spawn_to_usable_ms": harness.summarize_numbers([r["ui_open"]["spawn_to_usable_ms"] for r in runs if r["ui_open"].get("spawn_to_usable_ms") is not None]),
                        "idle_closed_app_cpu_pct": harness.summarize_numbers([r["idle_closed"]["app"]["cpu_percent_one_core"] for r in runs]),
                        "idle_closed_app_rss": harness.summarize_numbers([r["idle_closed"]["app"]["rss_peak_bytes"] for r in runs]),
                        "idle_closed_app_private": harness.summarize_numbers([r["idle_closed"]["app"]["private_peak_bytes"] for r in runs]),
                        "idle_closed_browser_rss": harness.summarize_numbers([r["idle_closed"]["browser"]["rss_peak_bytes"] for r in runs if r["idle_closed"].get("browser")]),
                        "idle_open_app_rss": harness.summarize_numbers([r["idle_open"]["app"]["rss_peak_bytes"] for r in runs]),
                        "idle_open_app_private": harness.summarize_numbers([r["idle_open"]["app"]["private_peak_bytes"] for r in runs]),
                        "idle_open_app_cpu_pct": harness.summarize_numbers([r["idle_open"]["app"]["cpu_percent_one_core"] for r in runs]),
                        "idle_open_browser_rss": harness.summarize_numbers([r["idle_open"]["browser"]["rss_peak_bytes"] for r in runs if r["idle_open"].get("browser")]),
                        "idle_open_browser_private": harness.summarize_numbers([r["idle_open"]["browser"]["private_peak_bytes"] for r in runs if r["idle_open"].get("browser")]),
                        "idle_open_browser_cpu_pct": harness.summarize_numbers([r["idle_open"]["browser"]["cpu_percent_one_core"] for r in runs if r["idle_open"].get("browser")]),
                        "idle_closed_app_cpu_seconds": harness.summarize_numbers([r["idle_closed"]["app"]["cpu_seconds"] for r in runs]),
                        "ui_open_api_requests": harness.summarize_numbers([r["ui_open"].get("api_requests", 0) for r in runs]),
                    }
            runs = pdata.get("workload", [])
            if runs:
                ep_summary = {}
                endpoints = runs[0]["api"].keys()
                for ep in endpoints:
                    ep_summary[ep] = {
                        "first_ms": harness.summarize_numbers([r["api"][ep]["first_ms"] for r in runs if r["api"][ep].get("first_ms") is not None]),
                        "p50_ms": harness.summarize_numbers([r["api"][ep]["p50_ms"] for r in runs if r["api"][ep]["p50_ms"] is not None]),
                        "p95_ms": harness.summarize_numbers([r["api"][ep]["p95_ms"] for r in runs if r["api"][ep]["p95_ms"] is not None]),
                        "avg_bytes": int(sum(r["api"][ep]["avg_bytes"] for r in runs) / len(runs)),
                    }
                flows = {
                    "open_dashboard_ms": harness.summarize_numbers([r["flows"]["open_dashboard"]["duration_ms"] for r in runs]),
                    "client_nav_applications_ms": harness.summarize_numbers([r["flows"]["client_nav_applications"]["duration_ms"] for r in runs]),
                    "filter_Senior_ms": harness.summarize_numbers([r["flows"]["filter_Senior"]["duration_ms"] for r in runs]),
                    "save_application_ms": harness.summarize_numbers([r["flows"]["save_application"]["duration_ms"] for r in runs]),
                    "screen_switches": {},
                }
                for link, _route, _heading, _extra in FLOW_SCREENS:
                    if link in runs[0]["flows"].get("screen_switches", {}):
                        values = [r["flows"]["screen_switches"][link]["duration_ms"] for r in runs if link in r["flows"].get("screen_switches", {})]
                        flows["screen_switches"][link] = harness.summarize_numbers(values)
                prof["workload"] = {
                    "runs": len(runs),
                    "api": ep_summary,
                    "flows": flows,
                    "open_dashboard_api_counts": runs[0]["flows"]["open_dashboard"].get("api_counts"),
                    "cumulative_api_counts": runs[0]["flows"].get("cumulative_api_counts"),
                    "console_errors": runs[0]["flows"]["open_dashboard"].get("console_errors"),
                    "http_errors": runs[0]["flows"]["open_dashboard"].get("http_errors"),
                    "page_errors": runs[0]["flows"]["open_dashboard"].get("page_errors"),
                }
            entry["profiles"][profile] = prof
        summary["labels"][label] = entry
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-zip", default=str(ROOT / "dist" / "JobTracker-Windows-x64-0.3.0.zip"))
    parser.add_argument("--candidate-zip", default=None)
    parser.add_argument("--labels", default="baseline,candidate")
    parser.add_argument("--profiles", default="empty,voluminous")
    parser.add_argument("--out", default=str(ROOT / "reports" / "item102" / "evidence"))
    parser.add_argument("--work-dir", default=r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\work")
    parser.add_argument("--fixtures-dir", default=r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\fixtures")
    parser.add_argument("--cold-reps", type=int, default=3)
    parser.add_argument("--warm-reps", type=int, default=3)
    parser.add_argument("--workload-reps", type=int, default=3)
    parser.add_argument("--idle-seconds", type=float, default=5.0)
    parser.add_argument("--settle-seconds", type=float, default=2.0)
    parser.add_argument("--api-reps", type=int, default=15)
    parser.add_argument("--reuse-extracted", action="store_true")
    parser.add_argument("--skip-startup", action="store_true")
    parser.add_argument("--skip-workload", action="store_true")
    parser.add_argument("--screens", action="store_true")
    parser.add_argument("--skip-screens", action="store_true")
    parser.add_argument("--only-label", default=None)
    args = parser.parse_args()

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    fixtures_root = Path(args.fixtures_dir)
    zips = {
        "baseline": Path(args.baseline_zip),
        "candidate": Path(args.candidate_zip) if args.candidate_zip else None,
    }
    labels = [label.strip() for label in args.labels.split(",") if label.strip()]
    if args.only_label:
        labels = [args.only_label]
    profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]

    for profile in profiles:
        fixture = fixtures_root / profile
        if not (fixture / "jobappliestracker.db").is_file():
            raise SystemExit(f"Missing fixture {fixture}; run packaging/bench/fixture.py --profile {profile} --out ...")
    for label in labels:
        if zips.get(label) is None or not zips[label].is_file():
            raise SystemExit(f"Missing ZIP for {label}: {zips.get(label)}")

    raw_path = out / "benchmark-raw.json"
    raw: dict = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.is_file() else {}
    raw.setdefault("config", {})
    raw["config"] = {
        "baseline_zip": str(zips["baseline"]),
        "candidate_zip": str(zips.get("candidate")) if zips.get("candidate") else None,
        "profiles": profiles,
        "cold_reps": args.cold_reps,
        "warm_reps": args.warm_reps,
        "workload_reps": args.workload_reps,
        "idle_seconds": args.idle_seconds,
        "settle_seconds": args.settle_seconds,
        "api_reps": args.api_reps,
        "started_at": raw.get("config", {}).get("started_at") or dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    raw.setdefault("builds", {})

    installs: dict[str, Path] = {}
    for label in labels:
        meta = prepare_install(label, zips[label], work, args.reuse_extracted)
        install_root = Path(meta["extracted_root"]) / PACKAGE_NAME
        installs[label] = install_root
        raw["builds"].setdefault(label, {"package": meta, "profiles": {}})
        raw["builds"][label]["package"] = meta

    def ordered_labels(run_idx: int) -> list[str]:
        return list(labels if run_idx % 2 == 0 else list(reversed(labels)))

    for profile in profiles:
        fixture = fixtures_root / profile
        for label in labels:
            raw["builds"][label]["profiles"].setdefault(profile, {"cold": [], "warm": [], "workload": [], "screenshots": []})

        if not args.skip_startup:
            for run_idx in range(args.cold_reps):
                for label in ordered_labels(run_idx):
                    data_dir = work / "profiles" / label / profile / f"cold profile {run_idx + 1}"
                    harness.log(f"COLD {label}/{profile} run {run_idx + 1}/{args.cold_reps}")
                    result = measure_startup_run(label, profile, installs[label], fixture, data_dir, args.idle_seconds, args.settle_seconds)
                    raw["builds"][label]["profiles"][profile]["cold"].append(result)
                    write_json(out / label / profile / f"cold-{run_idx + 1}.json", result)
                    harness.log(
                        f"  ready={result['ready_ms']:.0f}ms usable={result['ui_open']['spawn_to_usable_ms']:.0f}ms "
                        f"idle_app_rss={result['idle_closed']['app']['rss_peak_bytes'] / 1e6:.1f}MB"
                    )

            # Warm: one unmeasured warm-up launch creates .env/logs; measured runs relaunch the same profile.
            for label in labels:
                warm_dir = work / "profiles" / label / profile / "warm profile"
                harness.copy_profile(fixture, warm_dir)
                warm_app = harness.AppInstance(installs[label], warm_dir, warm_dir.parent)
                warm_app.launch()
                warm_app.wait_ready(timeout=120)
                warm_app.stop()
            for run_idx in range(args.warm_reps):
                for label in ordered_labels(run_idx + 1):
                    warm_dir = work / "profiles" / label / profile / "warm profile"
                    harness.log(f"WARM {label}/{profile} run {run_idx + 1}/{args.warm_reps}")
                    # measure_startup_run copies fixture; use dedicated function for existing data dir.
                    result = measure_startup_run_existing(label, profile, installs[label], warm_dir, args.idle_seconds, run_idx, args.settle_seconds)
                    raw["builds"][label]["profiles"][profile]["warm"].append(result)
                    write_json(out / label / profile / f"warm-{run_idx + 1}.json", result)
                    harness.log(
                        f"  ready={result['ready_ms']:.0f}ms usable={result['ui_open']['spawn_to_usable_ms']:.0f}ms "
                        f"idle_app_rss={result['idle_closed']['app']['rss_peak_bytes'] / 1e6:.1f}MB"
                    )

        if not args.skip_workload:
            for run_idx in range(args.workload_reps):
                for label in ordered_labels(run_idx + 2):
                    data_dir = work / "profiles" / label / profile / f"workload profile {run_idx + 1}"
                    harness.log(f"WORKLOAD {label}/{profile} run {run_idx + 1}/{args.workload_reps}")
                    result = measure_workload_run(label, profile, installs[label], fixture, data_dir, args.api_reps)
                    raw["builds"][label]["profiles"][profile]["workload"].append(result)
                    write_json(out / label / profile / f"workload-{run_idx + 1}.json", result)
                    harness.log(
                        f"  open_dashboard={result['flows']['open_dashboard']['duration_ms']}ms "
                        f"save={result['flows']['save_application']['duration_ms']}ms "
                        f"api_apps_p50={result['api']['/api/applications/']['p50_ms']}ms"
                    )

        if args.screens and not args.skip_screens:
            shots_dir = out / "screenshots"
            for label in labels:
                data_dir = work / "profiles" / label / profile / "screenshots profile"
                harness.log(f"SCREENSHOTS {label}/{profile}")
                shots = capture_screenshots(label, profile, installs[label], fixture, data_dir, shots_dir)
                raw["builds"][label]["profiles"][profile]["screenshots"] = shots

        # Persist progress after every profile.
        raw["summary"] = aggregate(raw)
        write_json(raw_path, raw)
        write_json(out / "benchmark-summary.json", raw["summary"])

    raw.pop("summary", None)
    raw["summary"] = aggregate(raw)
    write_json(raw_path, raw)
    write_json(out / "benchmark-summary.json", raw["summary"])
    harness.log(f"Benchmark artifacts written to {out}")
    return 0


def measure_startup_run_existing(label: str, profile: str, install_root: Path, data_dir: Path, idle_seconds: float, run_idx: int, settle_seconds: float = 2.0) -> dict:
    """Warm launch using an existing initialized profile folder (no fixture overwrite)."""
    work = data_dir.parent
    ui = harness.UIPlayer(work)
    result: dict = {"kind": "warm", "label": label, "profile": profile, "data_dir": str(data_dir), "run": run_idx + 1}
    try:
        ui.start()
        app = harness.AppInstance(install_root, data_dir, work)
        app.launch()
        pid = app.proc.pid
        sampler = winmetrics.Sampler(pid, browser_node_pid=ui.pid, interval=0.1).start()
        runtime, ready_ms = app.wait_ready()
        ready_snapshot = winmetrics.sample_tree(pid)
        result["runtime"] = {
            "url": runtime.get("url"),
            "backendUrl": runtime.get("backendUrl"),
            "frontendPort": runtime.get("frontendPort"),
            "backendPort": runtime.get("backendPort"),
            "version": runtime.get("version"),
        }
        result["ready_ms"] = round(ready_ms, 2)
        result["at_ready_tree"] = ready_snapshot.as_dict()
        open_response = ui.command(
            {"cmd": "open", "url": runtime["url"], "route": "/dashboard", "heading": "Dashboard", "extra": "dashboard"},
            timeout=60,
        )
        spawn_to_usable_ms = (time.perf_counter() - app._launch_time) * 1000
        result["ui_open"] = {
            "ok": open_response.get("ok"),
            "status": open_response.get("status"),
            "ui_load_ms": open_response.get("duration_ms"),
            "spawn_to_usable_ms": round(spawn_to_usable_ms, 2),
            "api_requests": open_response.get("api_requests"),
            "api_counts": open_response.get("api_counts"),
            "nav": open_response.get("nav"),
            "failed": open_response.get("failed"),
            "console_errors": open_response.get("console_errors"),
            "page_errors": open_response.get("page_errors"),
        }
        if settle_seconds > 0:
            time.sleep(settle_seconds)
        result["idle_open"] = harness.IdleMeasurement(pid, ui.pid, idle_seconds).run()
        ui.close()
        time.sleep(0.2)
        result["idle_closed"] = harness.IdleMeasurement(pid, None, idle_seconds).run()
        result["peaks"] = sampler.stop()
        result["tree_after_run"] = winmetrics.sample_tree(pid).as_dict()
        app.stop()
    finally:
        if "app" in locals():
            app.stop()
        ui.close()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
