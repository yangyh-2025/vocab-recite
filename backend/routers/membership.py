"""Membership router — exposes membership status, reward tasks, daily check-in,
activation-code redemption, and public plan pricing."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from database import get_db
from deps import get_current_user
from models import (
    CheckinResponse,
    MembershipStatus,
    PlanInfo,
    RedeemCodeRequest,
    RedeemCodeResponse,
    TaskItem,
    TaskListOut,
)
from services import checkin as checkin_service
from services import codes as codes_service
from services import membership as membership_service
from services import tasks as tasks_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/membership", tags=["membership"])


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

@router.get("/status", response_model=MembershipStatus)
async def get_status(current_user: dict = Depends(get_current_user)) -> MembershipStatus:
    try:
        status = await membership_service.get_membership_status(current_user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return MembershipStatus(
        is_member=status["is_member"],
        member_until=status["member_until"],
        days_left=status["days_left"],
        has_used_trial=int(current_user.get("has_used_trial") or 0) == 1,
    )


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

@router.get("/tasks", response_model=TaskListOut)
async def get_tasks(current_user: dict = Depends(get_current_user)) -> TaskListOut:
    data = await tasks_service.list_user_tasks(current_user["id"])
    return TaskListOut(
        tasks=[TaskItem(**t) for t in data["tasks"]],
        total_granted_days=int(data["total_granted_days"]),
        cap_reached=bool(data["cap_reached"]),
    )


@router.post("/tasks/check")
async def auto_check_tasks(current_user: dict = Depends(get_current_user)) -> dict:
    granted = await tasks_service.auto_check_and_grant(current_user["id"])
    return {"granted": granted}


@router.post("/tasks/{slug}/complete")
async def complete_task(
    slug: str,
    current_user: dict = Depends(get_current_user),
) -> dict:
    if slug not in {t["slug"] for t in tasks_service.TASK_DEFS}:
        raise HTTPException(status_code=400, detail=f"未知任务: {slug}")
    try:
        return await tasks_service.try_complete_task(current_user["id"], slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# Daily check-in
# ---------------------------------------------------------------------------

@router.get("/checkin")
async def get_checkin(current_user: dict = Depends(get_current_user)) -> dict:
    return await checkin_service.get_checkin_status(current_user["id"])


@router.post("/checkin", response_model=CheckinResponse)
async def post_checkin(current_user: dict = Depends(get_current_user)) -> CheckinResponse:
    try:
        result = await checkin_service.perform_checkin(current_user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return CheckinResponse(
        success=True,
        streak_day=int(result["streak_day"]),
        days_granted=int(result["days_granted"]),
        message=result["message"],
        next_milestone=result.get("next_milestone"),
    )


# ---------------------------------------------------------------------------
# Activation-code redemption
# ---------------------------------------------------------------------------

@router.post("/redeem", response_model=RedeemCodeResponse)
async def redeem(
    payload: RedeemCodeRequest,
    current_user: dict = Depends(get_current_user),
) -> RedeemCodeResponse:
    try:
        result = await codes_service.redeem_code(current_user["id"], payload.code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return RedeemCodeResponse(
        success=True,
        days_granted=int(result["days_granted"]),
        new_member_until=result["new_member_until"],
        message=result.get("message", "兑换成功"),
    )


# ---------------------------------------------------------------------------
# Public plan info
# ---------------------------------------------------------------------------

_PLAN_KEYS = {
    "monthly_price": ("admin.plan_monthly_price", 9.9),
    "yearly_price": ("admin.plan_yearly_price", 59.9),
    "lifetime_price": ("admin.plan_lifetime_price", 99.9),
}


def _coerce_price(raw: object, default: float) -> float:
    if raw is None:
        return default
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        logger.warning("Invalid plan price value %r, falling back to %s", raw, default)
        return default


@router.get("/plans", response_model=PlanInfo)
async def get_plans() -> PlanInfo:
    keys = [meta[0] for meta in _PLAN_KEYS.values()]
    placeholders = ",".join(["?"] * len(keys))
    async with get_db() as db:
        async with db.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
            tuple(keys),
        ) as cursor:
            rows = await cursor.fetchall()
    raw = {row["key"]: row["value"] for row in rows}
    prices = {
        field: _coerce_price(raw.get(meta[0]), meta[1])
        for field, meta in _PLAN_KEYS.items()
    }
    return PlanInfo(**prices)
