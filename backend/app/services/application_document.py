import logging
import os
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.storage import delete_file, get_file_path, save_file
from app.models.application import Application
from app.models.application_document import ApplicationDocument
from app.schemas.application_document import ApplicationDocumentUpdate

logger = logging.getLogger(__name__)

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
DOCUMENT_TYPES = {"resume", "cover_letter", "portfolio", "other"}


def _get_application(db: Session, application_id: int) -> Application:
    application = db.query(Application).filter(Application.id == application_id).first()
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


def get_document(db: Session, document_id: int) -> ApplicationDocument | None:
    return db.query(ApplicationDocument).filter(ApplicationDocument.id == document_id).first()


def get_documents(db: Session, application_id: int) -> list[ApplicationDocument]:
    _get_application(db, application_id)
    return (
        db.query(ApplicationDocument)
        .filter(ApplicationDocument.application_id == application_id)
        .order_by(ApplicationDocument.created_at.desc(), ApplicationDocument.id.desc())
        .all()
    )


def upload_document(
    db: Session,
    *,
    application_id: int,
    name: str | None,
    document_type: str,
    data: bytes,
    file_name: str | None,
    content_type: str | None,
    description: str | None = None,
) -> ApplicationDocument:
    _get_application(db, application_id)
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Invalid document type")
    if not data:
        raise HTTPException(status_code=422, detail="The document file is empty")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="The document is larger than 10 MB")
    clean_file_name = Path(file_name or name or "document").name.lstrip(".") or "document"
    clean_name = (name or Path(file_name or "").stem or "Document").strip()[:255]
    if not clean_name:
        raise HTTPException(status_code=422, detail="Document name is required")
    stored_path = save_file(f"applications/{application_id}/{clean_file_name}", data)
    document = ApplicationDocument(
        application_id=application_id,
        name=clean_name,
        document_type=document_type,
        file_name=clean_file_name[:255],
        content_type=(content_type or "application/octet-stream")[:100],
        size_bytes=len(data),
        file_path=stored_path,
        description=(description or "").strip() or None,
    )
    db.add(document)
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_file(stored_path)
        raise
    db.refresh(document)
    return document


def update_document(
    db: Session, document_id: int, data: ApplicationDocumentUpdate
) -> ApplicationDocument | None:
    document = get_document(db, document_id)
    if document is None:
        return None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(document, field, value)
    db.commit()
    db.refresh(document)
    return document


def delete_document(db: Session, document_id: int) -> bool:
    document = get_document(db, document_id)
    if document is None:
        return False
    stored_path = document.file_path
    db.delete(document)
    db.commit()
    try:
        delete_file(stored_path)
    except (OSError, ValueError):
        logger.warning("application document %s: file cleanup failed", document_id)
    return True


def get_document_for_download(db: Session, document_id: int) -> tuple[ApplicationDocument, str]:
    document = get_document(db, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    try:
        resolved_path = get_file_path(document.file_path)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Document file not found on disk") from error
    if not os.path.exists(resolved_path):
        raise HTTPException(status_code=404, detail="Document file not found on disk")
    return document, resolved_path


def collect_application_document_paths(db: Session, application_id: int) -> list[str]:
    return [
        document.file_path
        for document in db.query(ApplicationDocument)
        .filter(ApplicationDocument.application_id == application_id)
        .all()
    ]


def delete_document_files(stored_paths: list[str]) -> None:
    for stored_path in stored_paths:
        try:
            delete_file(stored_path)
        except (OSError, ValueError):
            logger.warning("application document file cleanup failed: %s", stored_path)
