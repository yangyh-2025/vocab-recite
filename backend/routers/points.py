"""Points center router — balance, ledger, PRO cards.

All endpoints require an authenticated user. PRO cards are redeemed via
``services.cards``; the ledger is read from ``services.points``.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from deps import get_current_user
from models import CardInfo, CardRedeemResult, PointLedgerItem
from services import cards as cards_service
from services import points as points_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/points", tags=["points"])


@router.get("/balance")
async def get_balance(current_user: dict = Depends(get_current_user)) -> dict:
    balance = await points_service.get_balance(int(current_user["id"]))
    return {"balance": int(balance)}


@router.get("/ledger")
async def get_ledger(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
) -> dict:
    user_id = int(current_user["id"])
    items_raw = await points_service.list_ledger(user_id, limit=limit, offset=offset)
    total = await points_service.count_ledger(user_id)
    items = [PointLedgerItem(**item) for item in items_raw]
    return {
        "items": items,
        "total": int(total),
        "limit": int(limit),
        "offset": int(offset),
    }


@router.get("/cards")
async def get_cards(current_user: dict = Depends(get_current_user)) -> dict:
    user_id = int(current_user["id"])
    items_raw = await cards_service.list_cards(user_id)
    balance = await points_service.get_balance(user_id)
    items = [CardInfo(**item) for item in items_raw]
    return {"items": items, "balance": int(balance)}


@router.post("/cards/{slug}/redeem", response_model=CardRedeemResult)
async def redeem_card(
    slug: str,
    current_user: dict = Depends(get_current_user),
) -> CardRedeemResult:
    if slug not in cards_service.CARDS:
        raise HTTPException(status_code=404, detail="未知卡片")
    try:
        result = await cards_service.redeem_card(int(current_user["id"]), slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return CardRedeemResult(**result)
