"""Referral router — invite-code info for the current user."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from deps import get_current_user
from services import referral as referral_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/referral", tags=["referral"])


@router.get("/info")
async def get_info(current: dict = Depends(get_current_user)) -> dict:
    """Return invite code (auto-generated on first call) and referral stats."""
    try:
        code = await referral_service.get_or_create_invite_code(current["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    stats = await referral_service.get_referral_stats(current["id"])
    return {
        "invite_code": code,
        "reward_days": referral_service.REFERRAL_DAYS,
        **stats,
    }
