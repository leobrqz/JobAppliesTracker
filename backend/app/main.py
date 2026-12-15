import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.security import enforce_trusted_origin
from app.exception_handlers import register_exception_handlers
from app.routes.action import router as action_router
from app.routes.assistant import router as assistant_router
from app.routes.application import router as application_router
from app.routes.application_document import router as application_document_router
from app.routes.application_history import router as application_history_router
from app.routes.appointment import router as appointment_router
from app.routes.company import router as company_router
from app.routes.contact import router as contact_router
from app.routes.dashboard import router as dashboard_router
from app.routes.data_transfer import router as data_transfer_router
from app.routes.extension import router as extension_router
from app.routes.insights import router as insights_router
from app.routes.interviews import router as interviews_router
from app.routes.job_capture import router as job_capture_router
from app.routes.job_platform import router as job_platform_router
from app.routes.memory import router as memory_router
from app.routes.meta import router as meta_router
from app.routes.platform_template import router as platform_template_router
from app.routes.profile_about_me import router as profile_about_me_router
from app.routes.profile_certification import router as profile_certification_router
from app.routes.profile_course import router as profile_course_router
from app.routes.profile_data import router as profile_data_router
from app.routes.profile_education import router as profile_education_router
from app.routes.profile_experience import router as profile_experience_router
from app.routes.profile_project import router as profile_project_router
from app.routes.profile_skill import router as profile_skill_router
from app.routes.resume import router as resume_router
from app.routes.resume_studio import router as studio_router
from app.routes.stage import router as stage_router
from app.routes.update import router as update_router

@asynccontextmanager
async def lifespan(_app):
    from pathlib import Path

    from app.core.config import settings

    storage = settings.storage_path
    # Finish or undo a restore/resume deletion only when a crash left a marker.
    if (storage / ".restore-backups" / "pending.json").is_file():
        from app.services.data_transfer import recover_pending_restore

        recover_pending_restore()
    deletions = storage / ".resume-deletions"
    if deletions.is_dir() and any(deletions.glob("*.json")):
        from app.services.resume import reconcile_pending_resume_deletions

        reconcile_pending_resume_deletions()
    # Portable builds check GitHub in the background; startup never waits on it.
    # The import is cheap now (HTTP/crypto load lazily inside the checker).
    from app.services.updater import updater_manager

    updater_manager.start_background()
    yield


app = FastAPI(title="JobAppliesTracker API", lifespan=lifespan)


@app.middleware("http")
async def csrf_host_guard(request, call_next):
    try:
        enforce_trusted_origin(request)
    except HTTPException as error:
        return JSONResponse(status_code=error.status_code, content={"detail": error.detail})
    return await call_next(request)


register_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Optional AI tracing. The module decides whether instrumentation is enabled;
# when it is not installed the API runs unchanged.
try:
    from app.ai.observability import instrument
except ImportError:
    instrument = None

if instrument is not None:
    instrument(app)

app.include_router(resume_router)
app.include_router(studio_router)
app.include_router(assistant_router)
app.include_router(profile_data_router)
app.include_router(profile_experience_router)
app.include_router(profile_education_router)
app.include_router(profile_project_router)
app.include_router(profile_skill_router)
app.include_router(profile_certification_router)
app.include_router(profile_course_router)
app.include_router(profile_about_me_router)
app.include_router(platform_template_router)
app.include_router(job_platform_router)
app.include_router(company_router)
app.include_router(application_router)
app.include_router(application_document_router)
app.include_router(job_capture_router)
app.include_router(application_history_router)
app.include_router(action_router)
app.include_router(contact_router)
app.include_router(appointment_router)
app.include_router(dashboard_router)
app.include_router(data_transfer_router)
app.include_router(extension_router)
app.include_router(insights_router)
app.include_router(interviews_router)
app.include_router(memory_router)
app.include_router(meta_router)
app.include_router(stage_router)
app.include_router(update_router)

# Portable Windows builds serve the static Next.js export from this same
# loopback origin. Development/source runs leave JOBAPPLIES_FRONTEND_DIR unset
# and keep using the Next dev/preview server.
_frontend_dir = os.environ.get("JOBAPPLIES_FRONTEND_DIR", "").strip()
if _frontend_dir:
    from pathlib import Path

    from app.core.frontend import register_frontend

    register_frontend(app, Path(_frontend_dir))
