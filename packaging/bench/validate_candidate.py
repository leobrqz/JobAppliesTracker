#!/usr/bin/env python3
"""End-to-end feature validation of the built candidate portable ZIP in a disposable profile.

Usage:
    backend/.venv/Scripts/python.exe packaging/bench/validate_candidate.py \
        --zip dist-candidate/JobTracker-Windows-x64-0.3.1.zip \
        --out reports/item102/evidence/feature-validation.json

Exercises API modules (applications, documents, resumes, profile, studio
imports/exports, assistant notes/files/stream error path, interviews offline,
insights, backup/restore), static UI routes/security and the AI import stack
with dummy keys and a closed proxy (no real network, no private data).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import harness  # noqa: E402

PACKAGE_NAME = "JobTracker-Windows-x64"


def make_files():
    from docx import Document
    from PIL import Image
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    docx_buf = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Synthetic Candidate")
    doc.add_paragraph("Senior Python Engineer with FastAPI and SQLite experience.")
    doc.save(docx_buf)

    pdf_buf = io.BytesIO()
    pdf = canvas.Canvas(pdf_buf, pagesize=A4)
    pdf.drawString(72, 750, "Synthetic Candidate - Python, FastAPI, SQLite, React")
    pdf.save()

    png_buf = io.BytesIO()
    Image.new("RGB", (160, 80), (20, 100, 160)).save(png_buf, format="PNG")
    return {
        "docx": docx_buf.getvalue(),
        "pdf": pdf_buf.getvalue(),
        "png": png_buf.getvalue(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True)
    parser.add_argument("--out", default=str(ROOT / "reports" / "item102" / "evidence" / "feature-validation.json"))
    parser.add_argument("--fixtures-dir", default=r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\fixtures")
    args = parser.parse_args()

    zip_path = Path(args.zip).resolve()
    out_path = Path(args.out).resolve()
    work = Path(r"C:\Users\Conta\AppData\Local\Temp\opencode\jat-bench\work\validate feature") / str(os.getpid())
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    install_parent = work / "install path with spaces"
    meta = harness.extract_zip(zip_path, install_parent)
    root = install_parent / PACKAGE_NAME
    data_dir = work / "profile data"
    fixture = Path(args.fixtures_dir) / "voluminous"
    if not (fixture / "jobappliestracker.db").is_file():
        raise SystemExit(f"missing fixture {fixture}")
    harness.copy_profile(fixture, data_dir)

    # Disposable dummy keys + closed proxy exercise AI imports without any real call.
    (data_dir / ".env").write_text(
        "OPENAI_API_KEY=sk-test-dummy-not-a-real-key\n"
        "OPENAI_MODEL=gpt-5.4-mini\n"
        "ANTHROPIC_API_KEY=sk-ant-test-dummy-not-a-real-key\n"
        "ANTHROPIC_MODEL=claude-sonnet-4-6\n"
        "CODEX_ENABLED=false\n",
        encoding="utf-8",
    )
    proxy_save = {}
    for key, value in {
        "HTTPS_PROXY": "http://127.0.0.1:9",
        "HTTP_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
        "NO_PROXY": "127.0.0.1,localhost",
    }.items():
        proxy_save[key] = os.environ.get(key)
        os.environ[key] = value
    os.environ["JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK"] = "1"

    results: list[dict] = []
    failures: list[str] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        results.append({"check": name, "ok": bool(ok), "detail": detail[:600]})
        if not ok:
            failures.append(f"{name}: {detail[:400]}")
        print(("PASS " if ok else "FAIL ") + name + (f" - {detail[:180]}" if detail and not ok else ""), flush=True)

    app = harness.AppInstance(root, data_dir, work)
    try:
        app.launch()
        runtime, ready_ms = app.wait_ready(timeout=120)
        base = runtime["backendUrl"]
        origin = base
        client = httpx.Client(base_url=base, timeout=40.0, trust_env=False)
        files = make_files()

        def check(name: str, response: httpx.Response, expected: int | tuple = 200):
            codes = expected if isinstance(expected, tuple) else (expected,)
            ok = response.status_code in codes
            record(name, ok, f"HTTP {response.status_code}: {response.text[:300]}")
            return response

        # Static UI + runtime config + security headers
        record("launcher single-origin static url", runtime["url"].startswith(base) and runtime["url"].endswith("/dashboard"), runtime["url"])
        r = check("runtime-config JS", client.get("/runtime-config"))
        record("runtime-config points at selected backend", base in r.text and "no-store" in r.headers.get("cache-control", ""), r.text[:200])
        for route, marker in [("/", None), ("/dashboard", "JobTracker"), ("/applications", "Applications"), ("/studio", "JobTracker"), ("/settings", "Settings")]:
            rr = client.get(route, follow_redirects=False)
            if route == "/":
                check("root redirects to dashboard", rr, (301, 302, 307, 308))
                record("root redirect target", rr.headers.get("location") == "/dashboard", str(rr.headers))
            else:
                check(f"static deep link {route}", rr)
                record(f"deep link content {route}", marker in rr.text, rr.text[:120])
        rr = client.get("/_next/static/chunks/does-not-exist.js")
        record("missing static asset returns 404", rr.status_code == 404, str(rr.status_code))
        rr = client.get("/api/does-not-exist")
        record("unknown API returns JSON 404", rr.status_code == 404 and rr.headers.get("content-type", "").startswith("application/json"), rr.text[:100])
        rr = client.get("/runtime-config")
        record("static security header nosniff", rr.headers.get("x-content-type-options") == "nosniff")
        traversal = client.get("/_next/static/..%2F..%2Fapp.config")
        record("static traversal rejected", traversal.status_code == 404)

        # Meta / dashboard
        check("meta", client.get("/api/meta"))
        check("meta stats", client.get("/api/meta/stats"))
        check("dashboard summary", client.get("/api/dashboard/summary"))
        check("dashboard heatmap", client.get("/api/dashboard/heatmap"))
        check("dashboard platform ranking", client.get("/api/dashboard/platform-ranking"))
        check("dashboard recent", client.get("/api/dashboard/recent-applications"))
        check("dashboard status distribution", client.get("/api/dashboard/status-distribution"))

        # Applications CRUD + history + archive/restore
        platforms = client.get("/api/job-platforms/").json()
        created = check("create application", client.post("/api/applications/", json={
            "platform_id": platforms[0]["id"], "job_title": "Validation Role", "company": "Validation Co",
            "work_mode": "remote", "current_stage": "application", "status": "active",
            "applied_at": "2026-12-01", "job_description": "Python FastAPI SQLite role",
        }), 201).json()
        app_id = created["id"]
        check("get application", client.get(f"/api/applications/{app_id}"))
        check("patch application", client.patch(f"/api/applications/{app_id}", json={"status": "in_progress"}))
        hist = check("advance stage history", client.post(f"/api/applications/{app_id}/history", json={"stage": "screening", "date": "2026-12-03"}), 201).json()
        check("list history", client.get(f"/api/applications/{app_id}/history"))
        check("filter applications q", client.get("/api/applications/", params={"q": "Validation"}))
        labels = check("application labels", client.get("/api/applications/labels", params={"ids": str(app_id)})).json()
        record("label payload", labels == [{"id": app_id, "job_title": "Validation Role", "company": "Validation Co"}], str(labels))
        check("archive application", client.post(f"/api/applications/{app_id}/archive"))
        check("restore application", client.post(f"/api/applications/{app_id}/restore"))

        # Companies, contacts, actions, appointments
        comp = check("create company", client.post("/api/companies/", json={"name": f"Validation Co {os.getpid()}", "website": "https://example.invalid"}), 201).json()
        check("list companies", client.get("/api/companies/"))
        contact = check("create contact", client.post("/api/contacts/", json={"application_id": app_id, "name": "Test Contact", "email": "t@example.invalid"}), 201).json()
        action = check("create action", client.post("/api/actions/", json={"application_id": app_id, "title": "Validation task", "checklist": ["one", "two"]}), 201).json()
        check("list actions", client.get("/api/actions/", params={"status": "open"}))
        reminders = check("reminder actions endpoint", client.get("/api/actions/reminders")).json()
        record("reminder payload minimal", any(x["id"] == action["id"] for x in reminders) and all("checklist" not in x for x in reminders), str(reminders[:1]))
        check("update action", client.patch(f"/api/actions/{action['id']}", json={"status": "done"}))
        check("appointment create", client.post("/api/appointments/", json={
            "application_id": app_id, "title": "Validation call", "type": "interview",
            "starts_at": "2026-12-20T10:00:00", "ends_at": "2026-12-20T11:00:00",
        }), 201)
        check("appointment list", client.get("/api/appointments/"))

        # Application documents upload/download
        doc = check("upload application document", client.post(
            f"/api/applications/{app_id}/documents",
            data={"name": "Validation PDF", "document_type": "resume"},
            files={"file": ("validation.pdf", files["pdf"], "application/pdf")},
        ), 201).json()
        check("download application document", client.get(f"/api/documents/{doc['id']}/download"))
        check("list application documents", client.get(f"/api/applications/{app_id}/documents"))

        # Resumes + studio document processing
        resume = check("upload resume PDF", client.post("/api/resumes/",
            data={"name": "Validation Resume.pdf", "description": "synthetic"},
            files={"file": ("validation-resume.pdf", files["pdf"], "application/pdf")},
        ), 201).json()
        check("download resume", client.get(f"/api/resumes/{resume['id']}/download"))
        check("resume list", client.get("/api/resumes/"))
        check("studio profile text", client.get("/api/studio/profile", params={"lang": "en"}))
        review = check("studio review", client.post("/api/studio/review", json={
            "cv": "Synthetic Candidate\nExperience\nSenior Python Engineer\nSkills\nPython, FastAPI, SQLite",
            "job": "Senior Python Engineer. Requirements: Python, FastAPI, SQLite, React.",
        })).json()
        record("studio review result", "score" in review and review.get("terms") is not None, str(review)[:150])
        check("studio review docx", client.post("/api/studio/import", files={"file": ("cv.docx", files["docx"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
        check("studio import pdf", client.post("/api/studio/import", files={"file": ("cv.pdf", files["pdf"], "application/pdf")}))
        check("studio import png", client.post("/api/studio/import", files={"file": ("cv.png", files["png"], "image/png")}))
        pdf_out = check("studio export pdf", client.post("/api/studio/export", json={
            "cv": "Synthetic Candidate\nExperience\nBuilt reliable services with Python and FastAPI.",
            "template": "modern", "format": "pdf",
        }))
        record("pdf export magic", pdf_out.content.startswith(b"%PDF"), str(pdf_out.content[:20]))
        docx_out = check("studio export docx", client.post("/api/studio/export", json={
            "cv": "Synthetic Candidate\nExperience\nBuilt reliable services with Python and FastAPI.",
            "template": "classic", "format": "docx",
        }))
        record("docx export magic", docx_out.content.startswith(b"PK"), str(docx_out.content[:20]))
        layout = check("studio canvas layout", client.post("/api/studio/canvas/layout", json={
            "cv": "Synthetic Candidate\nExperience\nBuilt reliable services with Python and FastAPI.",
            "template": "modern", "format": "pdf",
        })).json()
        record("canvas layout pages", isinstance(layout, list) and len(layout) >= 1, str(layout)[:120])
        check("studio matches", client.post("/api/studio/matches", json={"cv": "Python FastAPI SQLite React"}))
        check("studio draft", client.post("/api/studio/draft", json={"cv": "Synthetic Candidate\nSkills\nPython", "job": "Python role", "terms": [{"label": "Python", "weight": 3}]}))
        saved = check("studio save version", client.post("/api/studio/save", json={
            "name": "Validation Saved", "cv": "Synthetic Candidate\nSkills\nPython, FastAPI", "template": "modern", "format": "pdf",
        }), 201).json()
        record("studio saved resume exists", saved.get("id", 0) > 0, str(saved))

        # Profile sections
        check("profile about me", client.get("/api/profile-about-me/"))
        check("profile about me put", client.put("/api/profile-about-me/", json={"description": "Validation profile text"}))
        check("profile data create", client.post("/api/profile-data/", json={"label": "Validation Field", "value": "Value", "type": "text"}), 201)
        exp = check("profile experience create", client.post("/api/profile-experience/", json={
            "job_title": "Engineer", "company": "Validation Co", "start_date": "2020-01-01", "end_date": "2022-01-01", "is_current": False,
        }), 201).json()
        check("profile experience bullet", client.post(f"/api/profile-experience/{exp['id']}/bullets", json={"content": "Built APIs"}), 201)
        check("profile experience list", client.get("/api/profile-experience/"))
        sg = check("profile skill group", client.post("/api/profile-skills/", json={"name": "Validation Skills"}), 201).json()
        check("profile skill item", client.post(f"/api/profile-skills/{sg['id']}/items", json={"name": "Python", "level": "Advanced"}), 201)
        check("profile skill list", client.get("/api/profile-skills/"))
        check("profile certification", client.post("/api/profile-certifications/", json={"name": "Cert", "issuer": "Issuer"}), 201)
        check("profile course", client.post("/api/profile-courses/", json={"title": "Course", "provider": "Provider"}), 201)
        check("profile education", client.post("/api/profile-education/", json={"institution": "Uni", "degree": "BSc"}), 201)
        check("profile project", client.post("/api/profile-projects/", json={"name": "Project"}), 201)
        check("profile certifications list", client.get("/api/profile-certifications/"))
        check("profile courses list", client.get("/api/profile-courses/"))
        check("profile education list", client.get("/api/profile-education/"))
        check("profile projects list", client.get("/api/profile-projects/"))
        check("profile data list", client.get("/api/profile-data/"))
        check("stages list", client.get("/api/meta/stages"))
        check("platform templates list", client.get("/api/platform-templates/"))

        # Assistant / knowledge / memory
        threads = check("assistant threads", client.get("/api/assistant/threads")).json()
        record("assistant threads contract", threads.get("streaming") is True and "providers" in threads and "resumes" in threads, str(threads)[:120])
        check("assistant mentions", client.get("/api/assistant/mentions", params={"q": "Validation"}))
        check("assistant attach text file", client.post("/api/assistant/files", files={"file": ("note.txt", b"Validation attachment text", "text/plain")}))
        note = check("assistant create note", client.post("/api/assistant/notes", json={"text": "Validation note text", "kind": "achievement", "scope": "chat"}), 200).json()
        check("assistant list notes", client.get("/api/assistant/notes"))
        check("assistant edit note", client.put(f"/api/assistant/notes/{note['id']}", params={"version": note["version"]}, json={"text": "Validation note updated", "kind": "achievement", "scope": "chat"}))
        check("memory status", client.get("/api/memory/status"))
        check("memory notes", client.get("/api/memory/notes"))
        check("memory suggestions", client.get("/api/memory/suggestions"))
        check("memory duplicates", client.get("/api/memory/duplicates"))
        check("memory conflicts", client.get("/api/memory/conflicts"))

        # Interviews (offline deterministic)
        iw = check("interviews workspace default", client.get("/api/interviews/")).json()
        iwc = check("interviews workspace compact", client.get("/api/interviews/", params={"compact": "true"})).json()
        record("interviews compact payload smaller", len(iwc["jobs"]) == len(iw["jobs"]) and "description" not in iwc["jobs"][0], str(len(iw["jobs"])))
        sess = check("interviews create session", client.post("/api/interviews/", json={"application_id": app_id, "kind": "technical", "mode": "practice"}), 200).json()
        check("interviews generate offline", client.post(f"/api/interviews/{sess['id']}/questions", json={"count": 3, "provider": "offline"}))
        check("interviews prepare star", client.post("/api/interviews/prepare", json={"question": "Tell me about a project", "provider": "offline"}))
        check("interviews salary", client.post("/api/interviews/salary", json={"role": "Engineer", "company": "Validation Co", "offer": "100000", "provider": "offline"}))
        check("interviews followup", client.post("/api/interviews/followup", json={"role": "Engineer", "company": "Validation Co", "kind": "thank_you", "provider": "offline"}))
        check("interviews history", client.get("/api/interviews/history"))
        check("interviews delete session", client.delete(f"/api/interviews/{sess['id']}"))

        # Insights
        check("insights overview", client.get("/api/insights/overview"))
        ranking = check("insights ranking", client.get("/api/insights/jobs/ranking", params={"limit": 20})).json()
        if ranking.get("jobs"):
            check("insights match job", client.get(f"/api/insights/jobs/{ranking['jobs'][0]['id']}/match"))

        # Extension security endpoints (never pair/touch keyring)
        r = client.get("/api/extension/health")
        record("extension health requires pairing", r.status_code in (401, 403), str(r.status_code))
        r = client.post("/api/applications/", headers={"Origin": "https://evil.example"}, json={"platform_id": platforms[0]["id"], "job_title": "x", "current_stage": "application", "status": "active", "applied_at": "2026-12-01"})
        record("untrusted origin rejected", r.status_code == 403, str(r.status_code))
        r = client.post("/api/applications/", headers={"Sec-Fetch-Site": "cross-site", "Origin": origin}, json={"platform_id": platforms[0]["id"], "job_title": "x", "current_stage": "application", "status": "active", "applied_at": "2026-12-01"})
        record("cross-site write rejected", r.status_code == 403, str(r.status_code))

        # AI import stack with dummy key + closed proxy: expected provider failure, never ImportError/500.
        t0 = time.perf_counter()
        r = client.post("/api/studio/rewrite", json={
            "cv": "Synthetic Candidate\nSkills\nPython, FastAPI",
            "job": "Python developer role", "provider": "openai", "model": "gpt-5.4-mini", "effort": "none",
        })
        detail = r.text[:300]
        record("openai provider path imports (expected network error)", r.status_code in (502, 503, 504) and ("OpenAI" in detail or "openai" in detail.lower()), f"HTTP {r.status_code}: {detail}")
        record("openai failure fast under closed proxy", time.perf_counter() - t0 < 25, f"{time.perf_counter() - t0:.1f}s")
        r = client.post("/api/studio/rewrite", json={
            "cv": "Synthetic Candidate\nSkills\nPython, FastAPI",
            "job": "Python developer role", "provider": "anthropic", "model": "claude-sonnet-4-6", "effort": "low",
        })
        detail = r.text[:300]
        record("anthropic provider path imports (expected network error)", r.status_code in (502, 503, 504) and ("Anthropic" in detail or "anthropic" in detail.lower()), f"HTTP {r.status_code}: {detail}")
        # Streaming route imports pydantic_ai UI response types and emits an SSE error event instead of crashing.
        try:
            with client.stream("POST", "/api/assistant/stream", json={
                "question": "Validation question", "provider": "openai", "model": "gpt-5.4-mini", "effort": "none",
                "messages": [{"role": "user", "parts": [{"type": "text", "text": "Validation question"}]}],
            }, timeout=30) as resp:
                body = "".join(resp.iter_text())[:400]
                record("assistant stream imports AI stack and streams error event", resp.status_code == 200 and '"type":"error"' in body.replace(" ", ""), f"HTTP {resp.status_code}: {body[:200]}")
        except Exception as error:
            record("assistant stream imports AI stack and streams error event", False, str(error))
        # Check no unhandled server crash and still responsive.
        check("API still responsive after AI errors", client.get("/api/meta"))

        # Backup / CSV / restore (trusted origin)
        csv_resp = check("CSV export", client.get("/api/data/export.csv"))
        record("CSV contains seeded row header", "job_title" in csv_resp.text.splitlines()[0], csv_resp.text[:80])
        backup = check("backup download", client.get("/api/data/backup"))
        backup_bytes = backup.content
        record("backup ZIP valid", backup_bytes.startswith(b"PK") and len(backup_bytes) > 1000, str(len(backup_bytes)))
        restore = check("backup restore", client.post(
            "/api/data/restore", headers={"Origin": origin, "Referer": origin + "/settings"},
            files={"backup": ("validation-backup.zip", backup_bytes, "application/zip")},
        ))
        record("restore keeps application", any(a["id"] == app_id for a in client.get("/api/applications/").json()))

        record("runtime stayed single origin after flows", app.runtime_file.is_file())
        client.close()
        app.stop()
        record("launcher stopped cleanly", not runtime_file_exists(app), str(app.runtime_file))
    except Exception as error:
        import traceback
        failures.append(f"exception: {error}")
        record("unexpected exception", False, traceback.format_exc()[-1200:])
    finally:
        try:
            app.stop()
        except Exception:
            pass
        for key, value in proxy_save.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ.pop("JOBAPPLIES_DISABLE_AUTO_UPDATE_CHECK", None)

    summary = {
        "zip": str(zip_path),
        "zip_sha256": harness.hashlib.sha256(zip_path.read_bytes()).hexdigest() if hasattr(harness, "hashlib") else __import__("hashlib").sha256(zip_path.read_bytes()).hexdigest(),
        "checks": len(results),
        "failed": len(failures),
        "failures": failures,
        "results": results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"[validate] {summary['checks']} checks, {summary['failed']} failures -> {out_path}", flush=True)
    # Keep the disposable folder only on failure for debugging.
    if not failures:
        shutil.rmtree(work, ignore_errors=True)
    return 1 if failures else 0


def runtime_file_exists(app) -> bool:
    return app.runtime_file.exists()


if __name__ == "__main__":
    raise SystemExit(main())
