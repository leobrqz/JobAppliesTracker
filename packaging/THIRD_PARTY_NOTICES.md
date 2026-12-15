# Third-party components bundled in the Windows portable package

JobTracker itself is licensed under GPL-3.0 (see `LICENSE`). The portable ZIP
also redistributes the following runtimes and libraries, each under its own
license; nothing here changes those licenses.

- **Python** (embedded in the backend bundle) — PSF License.
- **Next.js, React, React DOM and frontend packages** — MIT and other
  permissive licenses; the compiled static interface (HTML, CSS, JavaScript
  and fonts) is in `app/frontend`. No Node.js runtime or `node_modules` tree
  is bundled; `app/frontend/node.exe` is a tiny compatibility marker required
  by older v0.3.0 update validators and is never executed.
- **FastAPI, Starlette, Pydantic, SQLAlchemy, Alembic, Uvicorn, HTTPX,
  pydantic-ai, keyring, pypdfium2, python-docx, reportlab, Pillow and other
  backend packages** — MIT, BSD, Apache-2.0, PSF and other permissive or
  LGPL-compatible licenses as declared in their package metadata inside
  `app/backend/_internal`.

No personal data, API keys, real databases, uploaded documents or development
dependencies are included in this package. The `data\` folder is created on
first launch and is never replaced by updates.
