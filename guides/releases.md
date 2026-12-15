# Portable release process

[Back to README](../README.md) · [Portable app](portable.md)

This document describes how maintainers build, test and publish a stable
Windows x64 portable release with working auto-updates.

## Prerequisites (build machine only)

- Windows x64 with .NET Framework 4 compiler (`csc.exe`), Node.js 20+, pnpm 10,
  GitHub CLI (`gh`) authenticated with push rights to
  `leobrqz/JobAppliesTracker`.
- Backend virtual environment at `backend/.venv` with `requirements.txt` and
  PyInstaller installed for building only:
  `uv pip install --python backend/.venv/Scripts/python.exe pyinstaller==6.22.3`
  (PyInstaller is a build tool and is not included in the portable package).
- The release signing key outside the repository. Default path:
  `%USERPROFILE%\.config\jobappliestracker\release-signing-key.pem`, or set
  `JOBAPPLIES_SIGNING_KEY`. It is an unencrypted Ed25519 PKCS#8 PEM key
  protected by file ACLs for the maintainer account only. Never commit,
  copy into the repo, print, or share it. Back it up offline securely.
  The public key is embedded in `backend/app/services/updater.py`
  (currently `PUBLIC_KEY_B64`). Generate a new key only for initial setup or
  deliberate rotation (which needs a transition release signed with the old key).

## Versioning

Stable versions use `MAJOR.MINOR.PATCH` and tag `vX.Y.Z`. Bump all three in
sync before building (the build fails on mismatch):

1. `package.json` → `version`
2. `backend/pyproject.toml` → `project.version`
3. `backend/app/core/version.py` → `DEFAULT_VERSION`

Do not reuse a version; never publish drafts or prereleases as stable. Test
builds stay local and are never uploaded as GitHub releases.

## Build

From the repository root with a clean `main` branch:

```powershell
backend\.venv\Scripts\python.exe packaging\build_portable.py
```

The script builds the static Next.js export (served by FastAPI, no Node runtime in the package), the PyInstaller backend
bundle, compiles `packaging/launcher/JobTracker.cs` with the app icon/version
resources, copies the portable README/config template/license notices,
audits the package for personal data/databases/keys/development files, creates
a ZIP with the `JobTracker-Windows-x64/` root folder, and writes signed release
metadata into `dist/`:

- `JobTracker-Windows-x64-<version>.zip`
- `update-manifest.json` (signed payload: version, tag, platform, asset, size, sha256, release_url)
- `update-manifest.sig` (base64 Ed25519 signature over the exact manifest bytes)
- `SHA256SUMS.txt` (hashes of the three files above)

The script refuses to sign if the private key does not match the embedded
public key or if the key file is inside the repository.

## Test before publishing

```powershell
cd backend
.venv\Scripts\python.exe -m pytest
cd ..\frontend
pnpm --filter web test
cd ..
backend\.venv\Scripts\python.exe packaging\verify_portable.py
```

`packaging/verify_portable.py` uses disposable profiles under the temp folder
(never the real desktop profile or repository database) and checks:

1. ZIP audit: no `data/`, `.env`, database or key material; extracted package
   in a path with spaces launches via `JobTracker.exe`, runtime config points
   to the selected backend port, frontend/backend answer, an application is
   saved, the launcher stops, and reopening the same profile preserves the
   record and `data/.env`.
2. Simulated previous `v0.2.9` profile stages the signed candidate with real
   Ed25519 signature + SHA-256 verification, the launcher swaps `app/` and
   `JobTracker.exe`, relaunches `vX.Y.Z`, and the saved application and `.env`
   survive; a tampered ZIP is rejected.
3. Rollback: a structurally valid but broken candidate fails startup and the
   launcher restores and relaunches the previous version with data intact and
   a recorded error.

Also run the relevant checks for the change (frontend typecheck, targeted
ESLint, backend tests) and inspect `git status` so no build artifact, database,
`.env`, log or key is staged.

## Commit, push and publish

1. Commit only source/docs/packaging files (no `dist/`, `build/`, databases,
   `.env`, storage, keys). Push normal `main` (no force push). If branch
   protection requires a PR, open it, watch checks/review until ready, and do
   not merge unapproved; release after merge on the resulting `main` SHA.
2. Confirm `git rev-parse HEAD` equals `git ls-remote origin refs/heads/main`
   and that relevant GitHub checks passed.
3. Create the stable latest release on **that exact SHA** with all four assets.
   Using `gh`:

```powershell
$tag = "v$version"
gh release create $tag dist\JobTracker-Windows-x64-$version.zip dist\update-manifest.json dist\update-manifest.sig dist\SHA256SUMS.txt `
  --repo leobrqz/JobAppliesTracker `
  --target (git rev-parse HEAD) `
  --title "JobTracker $version" `
  --latest `
  --notes-file RELEASE_NOTES.md
```

`gh release create` creates a non-prerelease, latest release by default; do not
pass `--prerelease` or `--draft`. The release must contain the exact asset
names produced by the build script because the updater looks for
`update-manifest.json`, `update-manifest.sig` and
`JobTracker-Windows-x64-<version>.zip` under the release tag.

## Verify after publishing

1. Download all assets from the public release URL into a temp folder and
   compare `SHA256SUMS.txt` (`certutil -hashfile <file> SHA256`); verify the
   release tag target equals the pushed SHA (`gh release view <tag> --json
   tagName,targetCommitish,isDraft,isPrerelease,isLatest,assets,url`).
2. Confirm `update-manifest.json` version/tag/asset/size/sha256 match the
   downloaded ZIP and that `update-manifest.sig` validates with the embedded
   public key (backend `validate_manifest`).
3. Live updater check: extract the released ZIP to a disposable temp path with
   spaces, patch its `app/version.json` to a lower version (e.g. `0.2.9`) in a
   copy, launch it with `--no-browser --data-dir <temp profile>`, and call
   `GET /api/update/status` / `POST /api/update/check` (or click **Check for
   updates** in Settings → Updates). It must report the published stable
   version as available from the GitHub release URL. Optionally click
   **Update to vX.Y.Z and restart** on that disposable copy to confirm the live
   download, swap, relaunch and data preservation against the real release, then
   stop and delete the disposable folder. Never publish a test release.

## Notes for future changes

- If the launcher or update protocol changes, keep the manifest schema and
  signature checks backward-compatible or raise `schema` and support both
  during transition; older installations can only verify manifests signed by
  the key embedded in them.
- Keep `update-manifest.json`, `.sig` and SHA256SUMS.txt under the same tag as
  the ZIP. Re-uploading an asset after publishing changes its bytes; always
  bump the version and sign a new manifest instead.
- The private key stays local and protected; CI builds without it can build an
  unsigned test package by other means, but no unsigned package should ever be
  published as stable.
