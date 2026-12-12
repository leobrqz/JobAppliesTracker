from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.application_document import ApplicationDocumentResponse, ApplicationDocumentUpdate
from app.services import application_document as document_service

router = APIRouter(tags=["application-documents"])


@router.get(
    "/api/applications/{application_id}/documents",
    response_model=list[ApplicationDocumentResponse],
)
def list_documents(
    application_id: int, db: Session = Depends(get_db)
) -> list[ApplicationDocumentResponse]:
    return document_service.get_documents(db, application_id)


@router.post(
    "/api/applications/{application_id}/documents",
    response_model=ApplicationDocumentResponse,
    status_code=201,
)
async def upload_document(
    application_id: int,
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    document_type: str = Form("other"),
    description: Optional[str] = Form(None),
    db: Session = Depends(get_db),
) -> ApplicationDocumentResponse:
    data = await file.read(document_service.MAX_DOCUMENT_BYTES + 1)
    return document_service.upload_document(
        db,
        application_id=application_id,
        name=name,
        document_type=document_type,
        data=data,
        file_name=file.filename,
        content_type=file.content_type,
        description=description,
    )


@router.get("/api/documents/{document_id}", response_model=ApplicationDocumentResponse)
def get_document(
    document_id: int, db: Session = Depends(get_db)
) -> ApplicationDocumentResponse:
    document = document_service.get_document(db, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.patch("/api/documents/{document_id}", response_model=ApplicationDocumentResponse)
def update_document(
    document_id: int,
    data: ApplicationDocumentUpdate,
    db: Session = Depends(get_db),
) -> ApplicationDocumentResponse:
    document = document_service.update_document(db, document_id, data)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: int, db: Session = Depends(get_db)) -> Response:
    if not document_service.delete_document(db, document_id):
        raise HTTPException(status_code=404, detail="Document not found")
    return Response(status_code=204)


@router.get("/api/documents/{document_id}/download")
def download_document(document_id: int, db: Session = Depends(get_db)) -> FileResponse:
    document, resolved_path = document_service.get_document_for_download(db, document_id)
    return FileResponse(
        path=resolved_path,
        filename=document.file_name or document.name,
        media_type="application/octet-stream",
    )
