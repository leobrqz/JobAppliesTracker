"""MCP tools for URL capture and application documents."""

from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Annotated, Optional

from pydantic import Field


def register(mcp) -> None:
    from app.mcp_server import _expected_errors, _session

    def _document_dict(document) -> dict:
        return {
            "id": document.id,
            "application_id": document.application_id,
            "name": document.name,
            "document_type": document.document_type,
            "file_name": document.file_name,
            "content_type": document.content_type,
            "size_bytes": document.size_bytes,
            "description": document.description,
            "created_at": document.created_at.isoformat() if document.created_at else None,
        }

    @mcp.tool()
    @_expected_errors
    def preview_job_url(
        url: Annotated[str, Field(description="Public http/https job posting URL")],
        company: Annotated[Optional[str], Field(description="Override the detected company")] = None,
        job_title: Annotated[Optional[str], Field(description="Override the detected job title")] = None,
        exclude_application_id: Annotated[
            Optional[int], Field(description="Ignore this application id in duplicate checks")
        ] = None,
    ) -> dict:
        """Fetch a public job page and return editable fields, description and duplicates.

        Nothing is saved. Local/private addresses are rejected and the page is
        treated as untrusted data.
        """
        from app.services.job_capture import preview_job

        with _session() as db:
            page, parsed, fields, duplicates = preview_job(
                db,
                url,
                company=company,
                job_title=job_title,
                exclude_application_id=exclude_application_id,
            )
            serialized_fields = {
                key: (str(value) if key == "salary" and value is not None else value)
                for key, value in fields.items()
            }
            return {
                "url": page.url,
                "source": parsed.source,
                "fields": serialized_fields,
                "description": parsed.description,
                "warnings": parsed.warnings,
                "duplicates": [item.model_dump() for item in duplicates],
            }

    @mcp.tool()
    @_expected_errors
    def check_job_duplicates(
        url: Annotated[Optional[str], Field(description="Job URL to compare")] = None,
        company: Annotated[Optional[str], Field(description="Company name")] = None,
        job_title: Annotated[Optional[str], Field(description="Job title")] = None,
        exclude_application_id: Annotated[
            Optional[int], Field(description="Ignore this application id")
        ] = None,
    ) -> list[dict]:
        """Find applications with the same URL or the same company and role."""
        from app.services.job_capture import find_duplicates

        if not url and not (company and job_title):
            return []
        with _session() as db:
            return [
                item.model_dump()
                for item in find_duplicates(
                    db,
                    url=url,
                    company=company,
                    job_title=job_title,
                    exclude_application_id=exclude_application_id,
                )
            ]

    @mcp.tool()
    @_expected_errors
    def list_application_documents(
        application_id: Annotated[int, Field(description="Application id", ge=1)],
    ) -> list[dict]:
        """List the documents attached to one application (metadata only)."""
        from app.services.application_document import get_documents

        with _session() as db:
            return [_document_dict(document) for document in get_documents(db, application_id)]

    @mcp.tool()
    @_expected_errors
    def create_application_document(
        application_id: Annotated[int, Field(description="Application id", ge=1)],
        name: Annotated[str, Field(description="Document name", min_length=1, max_length=255)],
        document_type: Annotated[
            str, Field(description="resume, cover_letter, portfolio or other")
        ] = "other",
        content_base64: Annotated[str, Field(description="Base64 file content, max 10 MB")] = "",
        file_name: Annotated[Optional[str], Field(description="Original file name")] = None,
        content_type: Annotated[Optional[str], Field(description="MIME type")] = None,
        description: Annotated[Optional[str], Field(description="Optional note")] = None,
    ) -> dict:
        """Attach a file to an application. Binary content is sent as base64."""
        from app.services.application_document import MAX_DOCUMENT_BYTES, upload_document

        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("content_base64 is not valid base64") from error
        if len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError("the document is larger than 10 MB")
        with _session() as db:
            document = upload_document(
                db,
                application_id=application_id,
                name=name,
                document_type=document_type,
                data=data,
                file_name=file_name or name,
                content_type=content_type,
                description=description,
            )
            return _document_dict(document)

    @mcp.tool()
    @_expected_errors
    def update_application_document(
        document_id: Annotated[int, Field(description="Document id", ge=1)],
        name: Annotated[Optional[str], Field(description="New display name")] = None,
        document_type: Annotated[
            Optional[str], Field(description="resume, cover_letter, portfolio or other")
        ] = None,
        description: Annotated[Optional[str], Field(description="New note")] = None,
    ) -> dict:
        """Rename or reclassify an application document's metadata."""
        from app.schemas.application_document import ApplicationDocumentUpdate
        from app.services.application_document import update_document

        updates: dict = {}
        if name is not None:
            updates["name"] = name
        if document_type is not None:
            updates["document_type"] = document_type
        if description is not None:
            updates["description"] = description
        if not updates:
            raise ValueError("nothing to update")
        with _session() as db:
            document = update_document(db, document_id, ApplicationDocumentUpdate(**updates))
            if document is None:
                raise ValueError(f"document {document_id} not found")
            return _document_dict(document)

    @mcp.tool()
    @_expected_errors
    def download_application_document(
        document_id: Annotated[int, Field(description="Document id", ge=1)],
        max_bytes: Annotated[
            int,
            Field(description="Refuse files larger than this (max 10 MB)", ge=1, le=10 * 1024 * 1024),
        ] = 10 * 1024 * 1024,
    ) -> dict:
        """Return document metadata plus base64 content. Stored paths are never exposed."""
        from app.services.application_document import (
            MAX_DOCUMENT_BYTES,
            get_document_for_download,
        )

        if max_bytes < 1 or max_bytes > MAX_DOCUMENT_BYTES:
            raise ValueError("max_bytes must be between 1 and 10485760")
        with _session() as db:
            document, resolved_path = get_document_for_download(db, document_id)
            with Path(resolved_path).open("rb") as handle:
                data = handle.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError(
                    f"document {document_id} is larger than the requested limit of {max_bytes} bytes"
                )
        return {
            "id": document.id,
            "application_id": document.application_id,
            "name": document.name,
            "file_name": document.file_name,
            "content_type": document.content_type,
            "size_bytes": len(data),
            "description": document.description,
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    @mcp.tool()
    @_expected_errors
    def delete_application_document(
        document_id: Annotated[int, Field(description="Document id", ge=1)],
        confirm: Annotated[bool, Field(description="Must be true to delete")] = False,
    ) -> dict:
        """Delete an application document and its stored file. Requires confirm=true."""
        from app.services.application_document import delete_document

        if not confirm:
            raise ValueError("set confirm=true to delete this document")
        with _session() as db:
            if not delete_document(db, document_id):
                raise ValueError(f"document {document_id} not found")
        return {"id": document_id, "deleted": True}
