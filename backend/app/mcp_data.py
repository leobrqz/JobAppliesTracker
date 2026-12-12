"""MCP tools for full backups, restores and CSV export."""

from __future__ import annotations

import base64
import binascii
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Annotated, Optional

from pydantic import Field


def _max_backup_base64_chars(max_bytes: int) -> int:
    return ((max_bytes + 2) // 3) * 4 + 4


def register(mcp, session_factory, expected_errors) -> None:
    @mcp.tool()
    @expected_errors
    def create_backup() -> dict:
        """Create a full ZIP backup (database plus attachments), base64 encoded.

        The response omits stored file paths. Large installations can exceed the
        transport limit; the error says so instead of truncating the archive.
        """
        from app.services.data_transfer import (
            MAX_UPLOAD_BYTES,
            _public_manifest,
            build_backup_zip_locked,
        )

        with tempfile.TemporaryDirectory(prefix="jat-mcp-backup-") as temporary:
            destination = Path(temporary) / "backup.zip"
            with session_factory() as db:
                manifest = build_backup_zip_locked(db, destination)
            size = destination.stat().st_size
            if size > MAX_UPLOAD_BYTES:
                raise ValueError("the backup is too large for the MCP transport; use the CLI backup command")
            content = base64.b64encode(destination.read_bytes()).decode("ascii")
        return {
            "filename": f"jobappliestracker-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip",
            "size_bytes": size,
            "storage_files": manifest["storage_files"],
            "counts": manifest["counts"],
            "manifest": _public_manifest(manifest),
            "content_base64": content,
        }

    @mcp.tool()
    @expected_errors
    def restore_backup(
        content_base64: Annotated[str, Field(description="Base64 ZIP created by create_backup")],
        confirm: Annotated[bool, Field(description="Must be true; replaces local data")] = False,
    ) -> dict:
        """Restore a full backup. Validation happens before any live data is replaced."""
        from starlette.datastructures import UploadFile

        from app.services.data_transfer import MAX_UPLOAD_BYTES, restore_backup as restore

        if not confirm:
            raise ValueError("set confirm=true to replace the local database and attachments")
        if len(content_base64) > _max_backup_base64_chars(MAX_UPLOAD_BYTES):
            raise ValueError("the backup upload is too large")
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("content_base64 is not valid base64") from error
        if not data:
            raise ValueError("the backup upload is empty")
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("the backup upload is too large")
        with tempfile.NamedTemporaryFile(prefix="jat-mcp-restore-", suffix=".zip", delete=False) as handle:
            handle.write(data)
            upload_path = Path(handle.name)
        try:
            with upload_path.open("rb") as source:
                upload = UploadFile(file=source, filename="backup.zip")
                with session_factory() as db:
                    result = restore(db, upload)
        finally:
            upload_path.unlink(missing_ok=True)
        from app.core.database import engine

        engine.dispose()
        return {
            "restored": True,
            "counts": result["counts"],
            "integrity": result["integrity"],
            "safety_backup": result["safety_backup"],
        }

    @mcp.tool()
    @expected_errors
    def export_applications_csv(
        archived: Annotated[bool, Field(description="Export archived applications instead")] = False,
    ) -> str:
        """Export applications as CSV text, with spreadsheet formulas neutralized."""
        from app.services.data_transfer import applications_csv

        with session_factory() as db:
            return applications_csv(db, archived=archived)
