"""Update status and actions for the portable Windows app."""

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_trusted_origin
from app.services.updater import UpdateError, updater_manager

router = APIRouter(prefix="/api/update", tags=["update"])


@router.get("/status")
def get_status() -> dict:
    return updater_manager.status()


@router.post("/check", dependencies=[Depends(require_trusted_origin)])
def check_for_update() -> dict:
    return updater_manager.check()


@router.post("/install", dependencies=[Depends(require_trusted_origin)])
def install_update() -> dict:
    try:
        return updater_manager.install_async()
    except UpdateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
