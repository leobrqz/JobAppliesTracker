#!/usr/bin/env python3
"""Build the signed portable Windows x64 ZIP for JobAppliesTracker.

Usage (from the repository root, with the backend virtualenv available):
    backend/.venv/Scripts/python.exe packaging/build_portable.py

The release signing key is read from JOBAPPLIES_SIGNING_KEY or
%USERPROFILE%/.config/jobappliestracker/release-signing-key.pem. It must stay
outside the repository and is never printed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
WEB = FRONTEND / "apps" / "web"
PACKAGING = ROOT / "packaging"
BUILD = ROOT / "build" / "portable"
PACKAGE_NAME = "JobTracker-Windows-x64"
PLATFORM = "windows-x64"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
FORBIDDEN_NAMES = {".env", "jobappliestracker.db"}
FORBIDDEN_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm")
IGNORE_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".DS_Store", "Thumbs.db"}


def log(message: str) -> None:
    print(f"[portable] {message}", flush=True)


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None, timeout: int = 1800) -> None:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    log("$ " + " ".join(str(part) for part in command[:6]) + (" …" if len(command) > 6 else ""))
    result = subprocess.run(command, cwd=str(cwd) if cwd else None, env=merged, timeout=timeout)
    if result.returncode != 0:
        raise SystemExit(f"Command failed with exit code {result.returncode}: {command[0]}")


def read_versions() -> str:
    package_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    pyproject_text = (BACKEND / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, re.MULTILINE)
    if not match:
        raise SystemExit("Could not read backend version from backend/pyproject.toml")
    pyproject_version = match.group(1)
    version_module = (BACKEND / "app" / "core" / "version.py").read_text(encoding="utf-8")
    module_match = re.search(r'^DEFAULT_VERSION\s*=\s*"([^"]+)"', version_module, re.MULTILINE)
    module_version = module_match.group(1) if module_match else None
    if not (package_version == pyproject_version == module_version):
        raise SystemExit(
            "Version mismatch: package.json="
            f"{package_version}, backend/pyproject.toml={pyproject_version}, "
            f"backend/app/core/version.py={module_version}. Bump all three before building."
        )
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", package_version):
        raise SystemExit(f"Version {package_version} is not a stable MAJOR.MINOR.PATCH version")
    return package_version


def run_logged(command: list[str], log_path: Path, *, cwd: Path | None = None, env: dict[str, str] | None = None, timeout: int = 1800) -> None:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("wb") as handle:
        result = subprocess.run(command, cwd=str(cwd) if cwd else None, env=merged, stdout=handle, stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
        raise SystemExit(
            f"Command failed with exit code {result.returncode}: {command[0]}\n"
            + "\n".join(tail)
            + f"\nFull log: {log_path}"
        )


def clean_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def ignore_copy(directory: str, names: list[str]) -> set[str]:
    ignored = set()
    for name in names:
        if name in IGNORE_NAMES or name.endswith((".pyc", ".pyo", ".map")):
            ignored.add(name)
    return ignored


def copy_tree_materialized(source: Path, destination: Path) -> None:
    """Copy a tree, replacing symlinks/junctions with real files and folders."""
    destination.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        if entry.name in IGNORE_NAMES or entry.name.endswith((".pyc", ".pyo")):
            continue
        target = destination / entry.name
        if entry.is_dir():
            copy_tree_materialized(entry, target)
        elif entry.is_file():
            shutil.copy2(entry, target)


def build_frontend(package: Path) -> None:
    log("Building static Next.js export served by FastAPI")
    env = {
        "NEXT_STATIC_EXPORT": "1",
        "NEXT_TELEMETRY_DISABLED": "1",
        "NEXT_PUBLIC_API_URL": "http://127.0.0.1:43822",
    }
    pnpm = shutil.which("pnpm.cmd") or shutil.which("pnpm")
    if not pnpm:
        raise SystemExit("pnpm was not found on PATH")
    run(["cmd", "/c", "pnpm", "--filter", "web", "build"], cwd=FRONTEND, env=env, timeout=1200)
    export_dir = WEB / "out"
    if not (export_dir / "dashboard.html").is_file() or not (export_dir / "_next" / "static").is_dir():
        raise SystemExit(f"Next static export not found at {export_dir}")

    frontend_target = package / "app" / "frontend"
    clean_dir(frontend_target)
    copy_tree_materialized(export_dir, frontend_target)

    # Small route -> route-specific JS chunk map embedded in /runtime-config by
    # the backend. Used only for one-shot idle/intent prefetch in the UI.
    route_manifests: dict[str, set[str]] = {}
    for txt_file in sorted(export_dir.glob("*.txt")):
        route = "/" + txt_file.stem
        if txt_file.stem.startswith("_") or txt_file.stem == "index":
            continue
        route_manifests[route] = set(re.findall(r"/_next/static/chunks/[A-Za-z0-9_.-]+\.js", txt_file.read_text(encoding="utf-8")))
    html_scripts: list[set[str]] = []
    for html_file in sorted(export_dir.glob("*.html")):
        if html_file.stem.startswith("_") or html_file.stem == "index":
            continue
        html_scripts.append(set(re.findall(r"/_next/static/chunks/[A-Za-z0-9_.-]+\.js", html_file.read_text(encoding="utf-8"))))
    base_scripts = set.intersection(*html_scripts) if html_scripts else set()
    route_chunks = {
        route: sorted(chunk for chunk in chunks - base_scripts if (export_dir / chunk.lstrip("/")).is_file())
        for route, chunks in route_manifests.items()
    }
    route_chunks = {route: chunks for route, chunks in route_chunks.items() if chunks}
    (frontend_target / "route-chunks.json").write_text(json.dumps(route_chunks, separators=(",", ":")) + "\n", encoding="utf-8")
    log("Route chunk preload map: " + json.dumps({k: len(v) for k, v in route_chunks.items()}))

    # Compatibility markers required only by the immutable v0.3.0 updater and
    # launcher when validating a payload. New versions never execute node.exe
    # and serve the interface directly from the backend process.
    if not CSC.is_file():
        raise SystemExit(f".NET Framework compiler not found: {CSC}")
    stub_work = BUILD / "frontend-compat"
    clean_dir(stub_work)
    stub_exe = stub_work / "node.exe"
    result = subprocess.run(
        [
            str(CSC), "-nologo", "-target:exe", "-optimize+",
            f"-out:{stub_exe}",
            str(PACKAGING / "launcher" / "FrontendCompatStub.cs"),
        ],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not stub_exe.is_file():
        raise SystemExit("Frontend compatibility marker compilation failed:\n" + result.stdout + result.stderr)
    data = stub_exe.read_bytes()
    if len(data) < 10_240:
        data += b"\0" * (10_240 - len(data))
    (frontend_target / "node.exe").write_bytes(data)
    (frontend_target / "server.js").write_text(
        "// Compatibility marker for v0.3.0 layout validation. The interface is served by FastAPI.\n",
        encoding="utf-8",
    )
    build_id = frontend_target / "apps" / "web" / ".next" / "BUILD_ID"
    build_id.parent.mkdir(parents=True, exist_ok=True)
    build_id.write_text("static-export\n", encoding="utf-8")
    log("Frontend packaged (static export, no Node runtime)")


def build_backend(package: Path) -> None:
    log("Building PyInstaller backend bundle")
    dist = BUILD / "backend" / "dist"
    work = BUILD / "backend" / "work"
    spec = BUILD / "backend" / "spec"
    clean_dir(dist)
    clean_dir(work)
    clean_dir(spec)
    python = BACKEND / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise SystemExit(f"Backend virtualenv Python not found: {python}")
    sep = os.pathsep
    metadata_args: list[str] = []
    site_packages = BACKEND / ".venv" / "Lib" / "site-packages"
    skip_metadata = {
        "numpy", "psycopg2-binary", "tiktoken", "onnxruntime", "opencv-python",
        "rapidocr-onnxruntime", "shapely", "pyclipper", "pytest", "pydantic-evals",
        "pyinstaller", "pyinstaller-hooks-contrib", "mcp", "mcp-types", "setuptools",
        "pefile", "altgraph", "pywin32", "pywin32-ctypes", "iniconfig", "pluggy",
        "packaging", "colorama", "tqdm", "protobuf", "flatbuffers", "requests", "urllib3",
        "sse-starlette", "opentelemetry-api",
        "logfire-api", "markdown-it-py", "mdurl", "griffelib", "httpx2", "httpcore2",
        "flatbuffers", "protobuf",
    }
    for dist_info in sorted(site_packages.glob("*.dist-info")):
        metadata_file = dist_info / "METADATA"
        if not metadata_file.is_file():
            continue
        for line in metadata_file.read_text(encoding="utf-8", errors="replace").splitlines()[:20]:
            if line.startswith("Name:"):
                name = line.split(":", 1)[1].strip()
                if name.lower() not in skip_metadata:
                    metadata_args += ["--copy-metadata", name]
                break
    command = [
        str(python),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "jat-backend",
        "--distpath",
        str(dist),
        "--workpath",
        str(work),
        "--specpath",
        str(spec),
        "--paths",
        str(BACKEND),
        "--hidden-import",
        "app.services.resume_files",
        "--hidden-import",
        "app.services.resume_library",
        "--hidden-import",
        "app.services.resume_ai",
        "--hidden-import",
        "app.ai.streaming.chat",
        "--hidden-import",
        "app.ai.providers.registry",
        "--hidden-import",
        "app.ai.agents.career",
        "--hidden-import",
        "app.ai.memory.embeddings",
        "--hidden-import",
        "app.services.updater",
        "--collect-submodules",
        "pydantic_ai",
        "--collect-submodules",
        "uvicorn",
        "--collect-all",
        "pypdfium2",
        "--collect-all",
        "docx",
        "--collect-all",
        "keyring",
        "--add-data",
        f"{site_packages / 'reportlab' / 'fonts' / 'Vera.ttf'}{sep}reportlab/fonts",
        "--add-data",
        f"{site_packages / 'reportlab' / 'fonts' / 'VeraBd.ttf'}{sep}reportlab/fonts",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--add-data",
        f"{BACKEND / 'alembic'}{sep}alembic",
        "--add-data",
        f"{BACKEND / 'alembic.ini'}{sep}.",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "_pytest",
        "--exclude-module",
        "pydantic_evals",
        "--exclude-module",
        "app.cli",
        "--exclude-module",
        "app.cli_actions",
        "--exclude-module",
        "app.cli_assistant",
        "--exclude-module",
        "app.cli_capture",
        "--exclude-module",
        "app.cli_career",
        "--exclude-module",
        "app.cli_resources",
        "--exclude-module",
        "app.cli_support",
        "--exclude-module",
        "app.mcp_server",
        "--exclude-module",
        "app.mcp_actions",
        "--exclude-module",
        "app.mcp_capture",
        "--exclude-module",
        "app.mcp_career",
        "--exclude-module",
        "app.mcp_data",
        "--exclude-module",
        "mcp",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "psycopg2",
        "--exclude-module",
        "tiktoken",
        "--exclude-module",
        "onnxruntime",
        "--exclude-module",
        "cv2",
        "--exclude-module",
        "rapidocr_onnxruntime",
        "--exclude-module",
        "shapely",
        "--exclude-module",
        "pyclipper",
        "--exclude-module",
        "PIL.AvifImagePlugin",
        "--exclude-module",
        "PIL._avif",
        "--exclude-module",
        "PIL.ImageFont",
        "--exclude-module",
        "PIL._imagingft",
        "--exclude-module",
        "PIL._imagingtk",
        "--exclude-module",
        "PIL.ImageTk",
        "--exclude-module",
        "PIL.WebPImagePlugin",
        "--exclude-module",
        "PIL._webp",
        "--exclude-module",
        "PIL.ImageCms",
        "--exclude-module",
        "PIL._imagingcms",
        "--exclude-module",
        "reportlab.graphics",
        *metadata_args,
        str(BACKEND / "app" / "desktop_entry.py"),
    ]
    run_logged(command, ROOT / "build" / "backend-build.log", timeout=1800)
    output = dist / "jat-backend"
    if not (output / "jat-backend.exe").is_file():
        raise SystemExit("PyInstaller did not produce jat-backend.exe")
    backend_target = package / "app" / "backend"
    clean_dir(backend_target)
    copy_tree_materialized(output, backend_target)
    # importlib.metadata only needs METADATA (version) and entry_points.txt
    # (keyring backend discovery); other dist-info files are pure bloat.
    for dist_info in (backend_target / "_internal").glob("*.dist-info"):
        for child in dist_info.iterdir():
            if child.is_file() and child.name not in {"METADATA", "entry_points.txt"}:
                child.unlink()
    log("Backend packaged")


def build_launcher(package: Path, version: str) -> None:
    log("Compiling Windows launcher")
    if not CSC.is_file():
        raise SystemExit(f".NET Framework compiler not found: {CSC}")
    work = BUILD / "launcher"
    clean_dir(work)
    assembly = work / "AssemblyInfo.cs"
    parts = version.split(".")
    numeric = ".".join(parts + ["0"])
    assembly.write_text(
        "using System.Reflection;\n"
        '[assembly: AssemblyTitle("JobTracker")]\n'
        '[assembly: AssemblyProduct("JobTracker")]\n'
        '[assembly: AssemblyCompany("JobAppliesTracker")]\n'
        '[assembly: AssemblyDescription("Portable job application tracker")]\n'
        f'[assembly: AssemblyVersion("{numeric}")]\n'
        f'[assembly: AssemblyFileVersion("{numeric}")]\n'
        f'[assembly: AssemblyInformationalVersion("{version}")]\n',
        encoding="utf-8",
    )
    exe = package / "JobTracker.exe"
    command = [
        str(CSC),
        "-nologo",
        "-target:winexe",
        "-optimize+",
        f"-out:{exe}",
        f"-win32icon:{PACKAGING / 'launcher' / 'JobTracker.ico'}",
        f"-resource:{PACKAGING / 'launcher' / 'icon.png'},JobTracker.icon.png",
        "-r:System.Windows.Forms.dll",
        "-r:System.Drawing.dll",
        "-r:System.Web.Extensions.dll",
        "-r:System.Core.dll",
        str(assembly),
        str(PACKAGING / "launcher" / "JobTracker.cs"),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit("Launcher compilation failed:\n" + result.stdout + result.stderr)
    if not exe.is_file():
        raise SystemExit("Launcher exe was not created")
    log("Launcher compiled")


def assemble_support_files(package: Path, version: str) -> None:
    app_dir = package / "app"
    app_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PACKAGING / "config.example.env", app_dir / "config.example.env")
    readme = (PACKAGING / "README-portable.md").read_text(encoding="utf-8").replace("{{VERSION}}", version)
    (package / "README.md").write_text(readme, encoding="utf-8")
    shutil.copy2(ROOT / "LICENSE", package / "LICENSE")
    shutil.copy2(PACKAGING / "THIRD_PARTY_NOTICES.md", package / "THIRD_PARTY_NOTICES.md")
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True).strip()
    except Exception:
        commit = ""
    payload = {
        "version": version,
        "platform": PLATFORM,
        "tag": f"v{version}",
        "channel": "stable",
        "built_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "commit": commit,
    }
    (app_dir / "version.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def audit_package(package: Path) -> None:
    log("Auditing package contents")
    problems: list[str] = []
    file_count = 0
    for path in package.rglob("*"):
        relative = path.relative_to(package)
        parts = relative.parts
        name = path.name
        file_count += 1 if path.is_file() else 0
        if any(part in IGNORE_NAMES for part in parts):
            problems.append(f"development folder present: {relative}")
        if name in FORBIDDEN_NAMES and name != "config.example.env":
            problems.append(f"forbidden file present: {relative}")
        if name.lower().endswith(FORBIDDEN_SUFFIXES):
            problems.append(f"database file present: {relative}")
        if "data" in [part.lower() for part in parts]:
            problems.append(f"data folder present: {relative}")
        if name.lower().endswith((".pem", ".key", ".p12")):
            # certifi ships the public CA bundle as cacert.pem; that is not a secret.
            if not (name.lower() == "cacert.pem" and "certifi" in [part.lower() for part in parts]):
                problems.append(f"key material present: {relative}")
    for required in [
        package / "JobTracker.exe",
        package / "README.md",
        package / "LICENSE",
        package / "app" / "version.json",
        package / "app" / "config.example.env",
        package / "app" / "backend" / "jat-backend.exe",
        package / "app" / "frontend" / "dashboard.html",
        package / "app" / "frontend" / "applications.html",
        package / "app" / "frontend" / "404.html",
        package / "app" / "frontend" / "route-chunks.json",
    ]:
        if not required.is_file():
            problems.append(f"missing required file: {required.relative_to(package)}")
    if not (package / "app" / "frontend" / "_next" / "static").is_dir():
        problems.append("missing static interface assets under app/frontend/_next/static")
    for required in [
        package / "app" / "frontend" / "node.exe",
    ]:
        if not required.is_file():
            problems.append(f"missing required file: {required.relative_to(package)}")
    if (package / "JobTracker.exe").stat().st_size < 10_000:
        problems.append("launcher exe is unexpectedly small")
    if problems:
        raise SystemExit("Package audit failed:\n" + "\n".join(sorted(set(problems))[:50]))
    log(f"Package audit clean ({file_count} files)")


def create_zip(package: Path, destination: Path) -> tuple[int, str]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".zip.tmp")
    if temporary.exists():
        temporary.unlink()
    files = sorted(path for path in package.rglob("*") if path.is_file())
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as archive:
        for path in files:
            relative = path.relative_to(package.parent).as_posix()
            archive.write(path, relative)
    temporary.replace(destination)
    digest = hashlib.sha256()
    with destination.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return destination.stat().st_size, digest.hexdigest()


def sign_and_write_metadata(out_dir: Path, version: str, asset: str, size: int, sha256: str, key_path: Path) -> dict:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key_path = key_path.resolve()
    try:
        key_path.relative_to(ROOT.resolve())
    except ValueError:
        pass
    else:
        raise SystemExit("Refusing to use a signing key stored inside the repository; keep it outside the repo.")
    if not key_path.is_file():
        raise SystemExit(f"Release signing key not found at {key_path} (set JOBAPPLIES_SIGNING_KEY).")
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("The release signing key must be an Ed25519 private key in PKCS#8 PEM format.")
    public_raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    public_b64 = base64.b64encode(public_raw).decode("ascii")
    updater_source = (BACKEND / "app" / "services" / "updater.py").read_text(encoding="utf-8")
    match = re.search(r'^PUBLIC_KEY_B64\s*=\s*"([^"]+)"', updater_source, re.MULTILINE)
    if not match or match.group(1) != public_b64:
        raise SystemExit("The signing key does not match PUBLIC_KEY_B64 embedded in backend/app/services/updater.py.")

    manifest = {
        "schema": 1,
        "product": "jobappliestracker",
        "channel": "stable",
        "version": version,
        "tag": f"v{version}",
        "platform": PLATFORM,
        "asset": asset,
        "sha256": sha256,
        "size": size,
        "published_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "release_url": f"https://github.com/leobrqz/JobAppliesTracker/releases/tag/v{version}",
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    signature = base64.b64encode(key.sign(manifest_bytes)) + b"\n"
    (out_dir / "update-manifest.json").write_bytes(manifest_bytes)
    (out_dir / "update-manifest.sig").write_bytes(signature)
    lines = [
        f"{sha256}  {asset}",
        f"{hashlib.sha256(manifest_bytes).hexdigest()}  update-manifest.json",
        f"{hashlib.sha256(signature).hexdigest()}  update-manifest.sig",
    ]
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-frontend", action="store_true")
    parser.add_argument("--skip-backend", action="store_true")
    parser.add_argument("--skip-launcher", action="store_true")
    parser.add_argument("--reuse-package", action="store_true", help="reuse already assembled app/, only rebuild launcher/docs and package")
    parser.add_argument("--out-dir", default=str(ROOT / "dist"))
    args = parser.parse_args()

    start = time.time()
    version = read_versions()
    log(f"Building JobTracker portable v{version}")
    package_parent = BUILD / "package"
    package = package_parent / PACKAGE_NAME
    if not args.reuse_package:
        clean_dir(package)
        (package / "app").mkdir(parents=True, exist_ok=True)
        if not args.skip_backend:
            build_backend(package)
        elif not (package / "app" / "backend" / "jat-backend.exe").is_file():
            raise SystemExit("--skip-backend requested but no backend bundle exists in build/portable/package")
        if not args.skip_frontend:
            build_frontend(package)
        elif not (package / "app" / "frontend" / "server.js").is_file():
            raise SystemExit("--skip-frontend requested but no frontend bundle exists in build/portable/package")
    if not args.skip_launcher:
        build_launcher(package, version)
    elif not (package / "JobTracker.exe").is_file():
        raise SystemExit("--skip-launcher requested but no launcher exists in package")
    assemble_support_files(package, version)
    audit_package(package)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    asset = f"{PACKAGE_NAME}-{version}.zip"
    zip_path = out_dir / asset
    log("Creating ZIP archive")
    size, sha256 = create_zip(package, zip_path)
    key_path = Path(os.environ.get("JOBAPPLIES_SIGNING_KEY") or (Path.home() / ".config" / "jobappliestracker" / "release-signing-key.pem"))
    manifest = sign_and_write_metadata(out_dir, version, asset, size, sha256, key_path)
    log(f"ZIP: {zip_path}")
    log(f"Size: {size} bytes ({size / (1024 * 1024):.1f} MiB)")
    log(f"SHA-256: {sha256}")
    log(f"Manifest: {out_dir / 'update-manifest.json'} (signed; public key embedded)")
    log(f"Done in {time.time() - start:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
