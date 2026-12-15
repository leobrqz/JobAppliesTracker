# Third-party components bundled in the Windows portable package

JobTracker itself is licensed under GPL-3.0 (see `LICENSE`). The portable ZIP
also redistributes the following runtimes and libraries, each under its own
license; nothing here changes those licenses.

- **Python** (embedded in the backend bundle) — PSF License.
- **Node.js** (`app/frontend/node.exe`) — MIT-style Node.js license; the
  license text from the build machine is included as `app/frontend/NODE_LICENSE.txt`
  when available.
- **Next.js, React, React DOM and frontend packages** — MIT and other
  permissive licenses; package metadata is in `app/frontend/node_modules` and
  `app/frontend/apps/web/package.json`.
- **FastAPI, Starlette, Pydantic, SQLAlchemy, Alembic, Uvicorn, HTTPX,
  pydantic-ai, keyring, pypdfium2, python-docx, reportlab, Pillow and other
  backend packages** — MIT, BSD, Apache-2.0, PSF and other permissive or
  LGPL-compatible licenses as declared in their package metadata inside
  `app/backend/_internal`.

No personal data, API keys, real databases, uploaded documents or development
dependencies are included in this package. The `data\` folder is created on
first launch and is never replaced by updates.
