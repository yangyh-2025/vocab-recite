"""PRO membership cards redeemable with points.

Each card grants a fixed number of PRO membership days for a fixed point
cost. The 日卡 (pro_day) can only be redeemed ONCE in a user's lifetime;
the others are limited to one redemption per day per user. Uniqueness is
enforced by ``user_card_redemptions(user_id, card_slug, period_key)``.
"""
from __future__ import annotations

import logging
from typing import Optional

import aiosqlite

from database import get_db
from services import membership, points
from services.tasks import _today_shanghai

logger = logging.getLogger(__name__)


CARDS: dict[str, dict] = {
    "pro_day": {
        "slug": "pro_day",
        "title": "PRO 日卡",
        "days": 1,
        "points": 1500,
        "limit": "lifetime",
        "description": "解锁 PRO 24 小时",
    },
    "pro_week": {
        "slug": "pro_week",
        "title": "PRO 周卡",
        "days": 7,
        "points": 8000,
        "limit": "daily",
        "description": "解锁 PRO 7 天",
    },
    "pro_month": {
        "slug": "pro_month",
        "title": "PRO 月卡",
        "days": 30,
        "points": 25000,
        "limit": "daily",
        "description": "解锁 PRO 30 天",
    },
    "pro_year": {
        "slug": "pro_year",
        "title": "PRO 年卡",
        "days": 365,
        "points": 200000,
        "limit": "daily",
        "description": "解锁 PRO 365 天",
    },
}


def _period_key_for(card: dict) -> str:
    return "lifetime" if card["limit"] == "lifetime" else _today_shanghai()


async def list_cards(user_id: int) -> list[dict]:
    """Return every card decorated with redemption-state flags for the user."""
    today = _today_shanghai()
    async with get_db() as db:
        async with db.execute(
            "SELECT card_slug, period_key FROM user_card_redemptions WHERE user_id = ?",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
    redeemed_pairs = {(r["card_slug"], r["period_key"]) for r in rows}

    out: list[dict] = []
    for card in CARDS.values():
        redeemed_lifetime = (card["slug"], "lifetime") in redeemed_pairs
        redeemed_today = (card["slug"], today) in redeemed_pairs
        out.append({
            **card,
            "redeemed_today": redeemed_today,
            "redeemed_lifetime": redeemed_lifetime,
        })
    return out


async def redeem_card(user_id: int, slug: str) -> dict:
    """Spend points and grant membership days. Idempotent per (user, period)."""
    card = CARDS.get(slug)
    if not card:
        return {
            "success": False,
            "new_balance": await points.get_balance(user_id),
            "new_member_until": None,
            "message": "未知卡片",
        }

    period_key = _period_key_for(card)
    cost = int(card["points"])

    # Up-front balance check for a clean error message.
    current_balance = await points.get_balance(user_id)
    if current_balance < cost:
        return {
            "success": False,
            "new_balance": current_balance,
            "new_member_until": None,
            "message": "积分不足",
        }

    # Reserve the redemption row first so concurrent calls collide deterministically.
    try:
        async with get_db() as db:
            await db.execute(
                "INSERT INTO user_card_redemptions "
                "(user_id, card_slug, period_key, points_spent, days_granted) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, slug, period_key, cost, int(card["days"])),
            )
            await db.commit()
    except aiosqlite.IntegrityError:
        msg = "已兑换过该卡" if card["limit"] == "lifetime" else "今日已兑换"
        return {
            "success": False,
            "new_balance": current_balance,
            "new_member_until": None,
            "message": msg,
        }

    ref = f"{slug}:{period_key}"
    try:
        new_balance = await points.deduct_points(user_id, cost, "card", ref_id=ref)
    except ValueError as exc:
        # Roll back the reservation if the deduction failed (e.g. balance changed).
        async with get_db() as db:
            await db.execute(
                "DELETE FROM user_card_redemptions "
                "WHERE user_id = ? AND card_slug = ? AND period_key = ?",
                (user_id, slug, period_key),
            )
            await db.commit()
        return {
            "success": False,
            "new_balance": await points.get_balance(user_id),
            "new_member_until": None,
            "message": str(exc) if "积分不足" not in str(exc) else "积分不足",
        }

    new_until: Optional[str] = None
    try:
        new_until = await membership.grant_days(
            user_id, int(card["days"]), source="card", ref_id=ref
        )
    except Exception as exc:
        logger.error("grant_days failed user=%s slug=%s: %s", user_id, slug, exc)
        # Leave the redemption row + ledger trail; the user will see the deduction.
        return {
            "success": False,
            "new_balance": new_balance,
            "new_member_until": None,
            "message": "兑换失败，请联系客服",
        }

    return {
        "success": True,
        "new_balance": new_balance,
        "new_member_until": new_until,
        "message": f"成功兑换 {card['title']}，获得 {card['days']} 天 PRO",
    }


__all__ = ["CARDS", "list_cards", "redeem_card"]
