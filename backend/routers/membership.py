"""Membership router — exposes membership status, reward tasks, daily check-in,
activation-code redemption, and public plan pricing."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

try:
    from zoneinfo import ZoneInfo
    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))

from database import get_db
from deps import get_current_user
from models import (
    CheckinCalendarOut,
    CheckinResponse,
    MembershipStatus,
    PlanInfo,
    RedeemCodePreviewResponse,
    RedeemCodeRequest,
    RedeemCodeResponse,
    RedeemPointsRequest,
    RedeemPointsResponse,
    RedemptionHistoryItem,
    RedemptionHistoryOut,
    TaskListOut,
)
from services import checkin as checkin_service
from services import codes as codes_service
from services import membership as membership_service
from services import points as points_service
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
    return await tasks_service.list_user_tasks(current_user["id"])


@router.post("/tasks/check")
async def auto_check_tasks(current_user: dict = Depends(get_current_user)) -> dict:
    granted = await tasks_service.auto_check_and_claim(current_user["id"])
    return {"granted": granted}


async def _claim_handler(slug: str, current_user: dict) -> dict:
    valid_slugs = {t["slug"] for t in tasks_service.TASK_DEFS}
    if slug not in valid_slugs:
        raise HTTPException(status_code=404, detail="未知任务")
    try:
        return await tasks_service.claim_task(current_user["id"], slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/tasks/{slug}/claim")
async def claim_task(
    slug: str,
    current_user: dict = Depends(get_current_user),
) -> dict:
    return await _claim_handler(slug, current_user)


@router.post("/tasks/{slug}/complete")
async def complete_task(
    slug: str,
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Backwards-compat alias for /tasks/{slug}/claim."""
    return await _claim_handler(slug, current_user)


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
        points_granted=int(result["points_granted"]),
        message=result["message"],
        next_streak_bonus=result.get("next_streak_bonus"),
    )


@router.get("/checkin/calendar", response_model=CheckinCalendarOut)
async def get_checkin_calendar(
    month: str | None = None,
    current_user: dict = Depends(get_current_user),
) -> CheckinCalendarOut:
    if month is None:
        now = datetime.now(_SHANGHAI_TZ)
        month = f"{now.year:04d}-{now.month:02d}"
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(status_code=400, detail="月份格式必须为 YYYY-MM")
    year_str, mo_str = month.split("-")
    try:
        year_i = int(year_str)
        mo_i = int(mo_str)
    except ValueError:
        raise HTTPException(status_code=400, detail="月份格式必须为 YYYY-MM")
    if mo_i < 1 or mo_i > 12:
        raise HTTPException(status_code=400, detail="月份必须在 1-12 之间")
    return await checkin_service.get_calendar(current_user["id"], year_i, mo_i)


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
        days_granted=int(result.get("days_granted") or 0),
        new_member_until=result.get("new_member_until"),
        message=result.get("message", "兑换成功"),
        value_type=result.get("value_type", "days"),
        days=int(result.get("days") or 0),
        points=int(result.get("points") or 0),
        points_balance=result.get("points_balance"),
    )


@router.post("/redeem/preview", response_model=RedeemCodePreviewResponse)
async def preview_redeem(
    payload: RedeemCodeRequest,
    _user: dict = Depends(get_current_user),
) -> RedeemCodePreviewResponse:
    info = await codes_service.peek_code(payload.code)
    return RedeemCodePreviewResponse(**info)


@router.get("/redeem-history", response_model=RedemptionHistoryOut)
async def get_redeem_history(
    current_user: dict = Depends(get_current_user),
) -> RedemptionHistoryOut:
    async with get_db() as db:
        async with db.execute(
            """
            SELECT ac.code, ac.value_type, ac.days, ac.points, ac.description, cr.redeemed_at
            FROM code_redemptions cr
            JOIN activation_codes ac ON ac.id = cr.code_id
            WHERE cr.user_id = ?
            ORDER BY cr.redeemed_at DESC
            """,
            (current_user["id"],),
        ) as cursor:
            rows = await cursor.fetchall()

    redemptions: list[RedemptionHistoryItem] = []
    for row in rows:
        value = int(row["points"] if row["value_type"] == "points" else row["days"])
        redemptions.append(
            RedemptionHistoryItem(
                code=row["code"],
                value_type=row["value_type"],
                value=value,
                description=row["description"],
                redeemed_at=row["redeemed_at"],
            )
        )

    return RedemptionHistoryOut(redemptions=redemptions)


# ---------------------------------------------------------------------------
# Points-based membership redemption
# ---------------------------------------------------------------------------

@router.post("/redeem-points", response_model=RedeemPointsResponse)
async def redeem_points(
    payload: RedeemPointsRequest,
    current_user: dict = Depends(get_current_user),
) -> RedeemPointsResponse:
    try:
        result = await points_service.redeem_points(current_user["id"], payload.days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return RedeemPointsResponse(**result)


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
