"""Download/restore backups and export the application list as CSV."""

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.core.database import get_db
from app.core.security import require_trusted_origin
from app.services import data_transfer

router = APIRouter(prefix="/api/data", tags=["data"])


def _remove_file(path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


@router.get("/export.csv")
def export_applications_csv(archived: bool = False, db: Session = Depends(get_db)) -> Response:
    content = data_transfer.applications_csv(db, archived=archived)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="applications.csv"'},
    )


@router.get("/backup")
def download_backup(db: Session = Depends(get_db)) -> FileResponse:
    path, _manifest = data_transfer.create_backup_file(db)
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/zip",
        background=BackgroundTask(_remove_file, path),
    )


@router.post("/restore", dependencies=[Depends(require_trusted_origin)])
async def restore_backup(
    backup: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    if backup.filename and not backup.filename.lower().endswith(".zip"):
        # The extension is a hint, not a guarantee; the ZIP parser is the real check.
        raise HTTPException(status_code=400, detail="Upload a .zip backup created by this app")
    return data_transfer.restore_backup(db, backup)
