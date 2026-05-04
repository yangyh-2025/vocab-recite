"""Orchestrator — drives a single AgentJob through the sub-agent pipeline.

Spec §5 pipeline order:

    BudgetGuard.preflight
        → if blocked: degraded=3, status='failed', broadcast 'blocked', return
    EventAggregator.aggregate          → ProfileSnapshot
    PickerReview.pick                  → list[ReviewPick]
    NewWordPromoter.promote            → list[NewWordPick]
    INSERT agent_daily_words rows
    broadcast 'words_ready'
    PersonalityProfiler.maybe_run      → optional weekly LLM summary
    ArticleAuthor.write                → ArticleDraft
    LintGuard.check                    → LintReport (rewrite once if fails)
    INSERT daily_agent_articles row
    broadcast 'article_ready'
    TTSWarmer.warm                     → audio_path written into article row
    broadcast 'audio_ready'
    BudgetGuard.commit
    status='complete'
    broadcast 'complete'

Sub-agent imports are LAZY. ``run()`` may execute even if worker-3 hasn't
landed all sub-agent modules yet — missing imports degrade gracefully (one
TODO log line per missing import) and the job ends in status='failed' rather
than crashing the dispatcher.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional, TYPE_CHECKING

import aiosqlite

from database import get_db
from services.agent.types import (
    AgentJob,
    ArticleDraft,
    BudgetVerdict,
    LintReport,
    NewWordPick,
    ProfileSnapshot,
    ReviewPick,
)

if TYPE_CHECKING:  # pragma: no cover
    from services.agent.registry import AgentJobRegistry

logger = logging.getLogger(__name__)


# Bumped whenever the prompt templates / picker rules / lint thresholds change
# in a user-visible way. Persisted to ``agent_daily_runs.generator_version`` at
# run start so future A/B comparisons or rollback decisions have a stable
# anchor.
GENERATOR_VERSION = "v3.1"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

async def run(registry: "AgentJobRegistry", job: AgentJob) -> None:
    """Drive ``job`` through the sub-agent pipeline.

    The function never raises — every stage is wrapped so a single sub-agent
    failure marks the job ``failed`` and broadcasts an event, but the
    dispatcher keeps running.
    """
    logger.info(
        "agent orchestrator start user=%s date=%s priority=%s job=%s",
        job.user_id,
        job.plan_date,
        job.priority,
        job.job_id,
    )
    job.status = "preparing"
    await _update_run(job, status="preparing")
    await _persist_run_metadata(job)
    _broadcast_progress(registry, job, "preparing")

    # 1. Budget preflight ----------------------------------------------------
    if _cancelled(job):
        return
    verdict = await _safe(job, _stage_budget_preflight, job)
    if verdict is None:
        # Preflight crashed — record_failure already called inside _safe.
        await _finalize_failed(registry, job, "budget_preflight_error")
        return
    if not verdict.allow:
        job.degraded = 3
        job.degrade_reason = verdict.block_reason or "budget_blocked"
        job.status = "failed"
        await _update_run(
            job,
            status="failed",
            degraded=3,
            degrade_reason=job.degrade_reason,
            error=job.degrade_reason,
        )
        registry.broadcast(
            job.user_id,
            _evt(
                job,
                "blocked",
                {
                    "reason": verdict.block_reason,
                    "blocked_until": verdict.blocked_until,
                },
            ),
        )
        logger.warning(
            "agent job blocked by budget: user=%s reason=%s",
            job.user_id,
            verdict.block_reason,
        )
        return

    # 2. Event aggregator → ProfileSnapshot ---------------------------------
    if _cancelled(job):
        return
    profile = await _safe(job, _stage_aggregate_events, job)
    if profile is None:
        await _finalize_failed(registry, job, "events_aggregator_error")
        return

    # 3. Review picks --------------------------------------------------------
    if _cancelled(job):
        return
    target_words_per_day = await _resolve_words_target(job.user_id)
    review_target, new_target = _split_targets(target_words_per_day)

    review_picks = await _safe(
        job, _stage_pick_review, job, profile, review_target
    )
    if review_picks is None:
        review_picks = []  # downgrade to empty rather than fail outright

    # 4. New-word promotions -------------------------------------------------
    if _cancelled(job):
        return
    new_picks = await _safe(
        job, _stage_promote_new, job, profile, new_target
    )
    if new_picks is None:
        new_picks = []

    # 4b. Forced old-word coverage: every pack should include ≥1 review pick
    # when the user has any SRS-due card. Cold-start (no due cards) skips.
    if not review_picks:
        try:
            from services.agent import picker_review  # lazy

            if await picker_review.has_due_cards(job.user_id):
                forced = await _safe(
                    job, _stage_pick_review, job, profile, max(1, review_target or 1)
                )
                if forced:
                    review_picks = forced[:1] if review_target == 0 else forced
                else:
                    job.degrade_reason = job.degrade_reason or "no_review_due"
            else:
                job.degrade_reason = job.degrade_reason or "no_review_due"
        except Exception as exc:  # pragma: no cover - defence
            logger.warning(
                "forced old-word coverage check failed user=%s: %s",
                job.user_id,
                exc,
            )

    # 5. Persist words + broadcast 'words_ready' ----------------------------
    if not review_picks and not new_picks:
        # Truly nothing to learn — degrade=2 (no words) but keep going so the
        # user at least gets a fallback article. record but don't fail.
        logger.warning(
            "agent: zero words selected user=%s date=%s",
            job.user_id,
            job.plan_date,
        )
    try:
        await _persist_words(job, review_picks, new_picks)
    except Exception as exc:  # pragma: no cover - DB defence
        logger.exception("persist words failed for job=%s: %s", job.job_id, exc)
        await _record_failure(job, f"persist_words: {exc}")
        await _finalize_failed(registry, job, "persist_words_error")
        return
    job.flags["words_ready"] = True
    job.status = "words_ready"
    await _update_run(
        job, status="words_ready", words_ready_at_now=True
    )
    registry.broadcast(
        job.user_id,
        _evt(
            job,
            "words_ready",
            {
                "review_count": len(review_picks),
                "new_count": len(new_picks),
            },
        ),
    )

    # 6. Personality profiler (best-effort, optional) ----------------------
    if _cancelled(job):
        return
    summary = await _safe_optional(job, _stage_personality, job, profile)
    if summary:
        profile.personality_summary = summary

    # 7. Article author + lint loop ----------------------------------------
    if _cancelled(job):
        return
    target_words: list[str] = [p.word for p in review_picks] + [
        p.word for p in new_picks
    ]

    _broadcast_progress(registry, job, "authoring")
    draft, lint_report, used_fallback = await _author_and_lint(
        job, profile, target_words, registry
    )

    # Generate title separately after the body is ready.
    if draft is not None and not draft.title:
        try:
            from services.llm import generate_title

            draft.title = await generate_title(draft.content, draft.words)
        except Exception:  # pragma: no cover
            draft.title = "Today's Reading"

    if draft is None:
        # Author totally failed AND fallback failed too → degrade=3 article.
        job.degraded = max(job.degraded, 3)
        job.degrade_reason = job.degrade_reason or "article_author_failed"
        job.status = "failed"
        await _update_run(
            job,
            status="failed",
            degraded=job.degraded,
            degrade_reason=job.degrade_reason,
            error=job.degrade_reason,
        )
        registry.broadcast(
            job.user_id,
            _evt(job, "failed", {"reason": job.degrade_reason}),
        )
        await _record_failure(job, job.degrade_reason)
        return

    # 8. Persist article row + broadcast 'article_ready' -------------------
    _broadcast_progress(registry, job, "persisting")
    try:
        article_id = await _persist_article(job, draft, used_fallback)
    except Exception as exc:  # pragma: no cover
        logger.exception("persist article failed: %s", exc)
        await _record_failure(job, f"persist_article: {exc}")
        await _finalize_failed(registry, job, "persist_article_error")
        return

    job.article_id = article_id
    job.flags["article_ready"] = True
    job.status = "article_ready"
    job.llm_tokens += int(getattr(draft, "llm_tokens", 0) or 0)
    await _update_run(
        job,
        status="article_ready",
        article_ready_at_now=True,
        article_id=article_id,
        llm_tokens=job.llm_tokens,
        degraded=job.degraded,
        degrade_reason=job.degrade_reason,
    )
    # Persist a 1-2 sentence rationale describing today's pack (best-effort).
    try:
        rationale = _make_rationale(profile, review_picks, new_picks, draft)
        await _persist_rationale(job, rationale)
    except Exception as exc:  # pragma: no cover - defence
        logger.warning("rationale generation failed job=%s: %s", job.job_id, exc)
    registry.broadcast(
        job.user_id,
        _evt(
            job,
            "article_ready",
            {
                "article_id": article_id,
                "title": draft.title,
                "lint_ok": (lint_report.ok if lint_report else None),
                "degraded": job.degraded,
            },
        ),
    )

    # 9. TTS warmer (best-effort) ------------------------------------------
    if _cancelled(job):
        return
    _broadcast_progress(registry, job, "tts")
    tts_chars = await _safe_optional(job, _stage_warm_tts, job, draft, article_id)
    if tts_chars is None:
        # TTS failed — degrade=2 (text-only). We still finish the job.
        job.degraded = max(job.degraded, 2)
        job.degrade_reason = job.degrade_reason or "tts_warmer_failed"
    else:
        job.tts_chars += int(tts_chars)
        job.flags["audio_ready"] = True

    await _update_run(
        job,
        audio_ready_at_now=job.flags["audio_ready"],
        tts_chars=job.tts_chars,
        degraded=job.degraded,
        degrade_reason=job.degrade_reason,
    )
    if job.flags["audio_ready"]:
        registry.broadcast(
            job.user_id,
            _evt(job, "audio_ready", {"article_id": article_id}),
        )

    # 10. Budget commit ----------------------------------------------------
    await _safe_optional(
        job,
        _stage_budget_commit,
        job,
        job.llm_tokens,
        job.tts_chars,
    )

    # 11. Done -------------------------------------------------------------
    job.status = "complete"
    job.finished_at = time.time()
    await _update_run(
        job,
        status="complete",
        complete_at_now=True,
        degraded=job.degraded,
        degrade_reason=job.degrade_reason,
        llm_tokens=job.llm_tokens,
        tts_chars=job.tts_chars,
    )
    registry.broadcast(
        job.user_id,
        _evt(
            job,
            "complete",
            {
                "article_id": article_id,
                "degraded": job.degraded,
                "review_count": len(review_picks),
                "new_count": len(new_picks),
            },
        ),
    )
    logger.info(
        "agent orchestrator done user=%s date=%s job=%s degraded=%d",
        job.user_id,
        job.plan_date,
        job.job_id,
        job.degraded,
    )


# ---------------------------------------------------------------------------
# Stage functions — each one wraps a single sub-agent call.
# ---------------------------------------------------------------------------

async def _stage_budget_preflight(job: AgentJob) -> BudgetVerdict:
    from services.agent.guards import budget  # lazy

    return await budget.preflight(job.user_id, job.plan_date)


async def _stage_aggregate_events(job: AgentJob) -> ProfileSnapshot:
    from services.agent import events_aggregator  # lazy

    # Instant / plan-change runs must skip the per-user 5-minute snapshot
    # cache — otherwise the trigger that prompted the rerun would observe a
    # stale profile. Cron / regular runs benefit from the cache to collapse
    # back-to-back aggregates into a single SQL batch.
    bypass = job.priority in ("instant", "plan_change")
    return await events_aggregator.aggregate(job.user_id, bypass_cache=bypass)


async def _stage_pick_review(
    job: AgentJob, profile: ProfileSnapshot, target: int
) -> list[ReviewPick]:
    from services.agent import picker_review  # lazy

    return await picker_review.pick(job.user_id, profile, target)


async def _stage_promote_new(
    job: AgentJob, profile: ProfileSnapshot, target: int
) -> list[NewWordPick]:
    from services.agent import promoter_newword  # lazy

    return await promoter_newword.promote(job.user_id, profile, target)


async def _stage_personality(
    job: AgentJob, profile: ProfileSnapshot
) -> Optional[str]:
    from services.agent import profiler_personality  # lazy

    return await profiler_personality.maybe_run(job.user_id, profile)


async def _stage_author(
    job: AgentJob,
    profile: ProfileSnapshot,
    words: list[str],
    stream_cb=None,
) -> ArticleDraft:
    from services.agent import author_article  # lazy

    return await author_article.write(
        job.user_id,
        words,
        profile,
        topic_blacklist=list(profile.topic_blacklist or []),
        prefer_level=(profile.prefer_level or "B1"),
        stream_cb=stream_cb,
    )


async def _stage_rewrite(
    job: AgentJob, draft: ArticleDraft, issues: list[str]
) -> ArticleDraft:
    from services.agent import author_article  # lazy

    return await author_article.rewrite(draft, issues)


async def _stage_lint(
    job: AgentJob, draft: ArticleDraft, target_words: list[str]
) -> LintReport:
    from services.agent.guards import lint  # lazy

    return await lint.check(draft, target_words)


async def _stage_warm_tts(
    job: AgentJob, draft: ArticleDraft, article_id: int
) -> int:
    from services.agent import warmer_tts  # lazy

    ok = await warmer_tts.warm(article_id, draft.content)
    if not ok:
        # Surface the failure so _safe_optional turns it into None — the
        # orchestrator then bumps degraded=2 without billing tts_chars.
        raise RuntimeError("warmer_tts.warm returned False")
    return len(draft.content or "")


async def _stage_budget_commit(
    job: AgentJob, llm_tokens: int, tts_chars: int
) -> None:
    from services.agent.guards import budget  # lazy

    await budget.commit(job.user_id, job.plan_date, llm_tokens, tts_chars)


# ---------------------------------------------------------------------------
# Article author + lint + fallback
# ---------------------------------------------------------------------------

async def _author_and_lint(
    job: AgentJob,
    profile: ProfileSnapshot,
    target_words: list[str],
    registry: Optional["AgentJobRegistry"] = None,
) -> tuple[Optional[ArticleDraft], Optional[LintReport], bool]:
    """Return (draft, lint, used_fallback). Either draft or fallback must work.

    Sequence:
      1. ArticleAuthor.write → draft
      2. LintGuard.check     → if ok, return (draft, ok, False)
      3. ArticleAuthor.rewrite(draft, issues) → second draft
      4. LintGuard.check     → if ok, return (draft, ok, False)
      5. else degrade=1 fallback to yesterday's article
    """
    if registry is not None:
        async def _on_chunk(text: str) -> None:
            try:
                registry.broadcast(
                    job.user_id,
                    _evt(job, "article_chunk", {"chunk": text}),
                )
            except Exception as cb_exc:
                logger.warning("article_chunk broadcast failed: %s", cb_exc)
    else:
        _on_chunk = None

    draft = await _safe(job, _stage_author, job, profile, target_words, _on_chunk)
    lint_report: Optional[LintReport] = None

    if draft is not None:
        _broadcast_progress(registry, job, "linting")
        lint_report = await _safe(job, _stage_lint, job, draft, target_words)
        if lint_report is not None and lint_report.ok:
            return draft, lint_report, False

        # First lint failed → rewrite once.
        if lint_report is not None and not lint_report.ok:
            issue_msgs = [i.message for i in lint_report.issues]
            _broadcast_progress(registry, job, "rewriting")
            try:
                draft2 = await _safe(job, _stage_rewrite, job, draft, issue_msgs)
            except Exception:  # pragma: no cover
                draft2 = None
            if draft2 is not None:
                draft = draft2
                _broadcast_progress(registry, job, "linting")
                lint2 = await _safe(job, _stage_lint, job, draft, target_words)
                if lint2 is not None and lint2.ok:
                    return draft, lint2, False
                lint_report = lint2

    # Either author crashed or lint refused twice — degrade=1 fallback.
    fallback = await _yesterday_fallback(job)
    if fallback is not None:
        job.degraded = max(job.degraded, 1)
        job.degrade_reason = job.degrade_reason or "fallback_yesterday"
        return fallback, lint_report, True

    # No fallback either.
    return None, lint_report, False


async def _yesterday_fallback(job: AgentJob) -> Optional[ArticleDraft]:
    """Pull yesterday's daily_agent_articles row and clone its body.

    Returns a fresh ArticleDraft whose title carries the ``' · 复读'`` suffix.
    The orchestrator persists it to a NEW row (NOT shared IDs) so today's
    feedback / regenerated_count stays separate.
    """
    yesterday = _yesterday_iso(job.plan_date)
    async with get_db() as db:
        async with db.execute(
            "SELECT title, content, translation, words, genre, theme, "
            "       word_level, tts_voice "
            "FROM daily_agent_articles "
            "WHERE user_id = ? AND plan_date = ?",
            (job.user_id, yesterday),
        ) as cur:
            row = await cur.fetchone()
    if not row:
        return None
    title = (row["title"] or "").rstrip()
    if not title.endswith("· 复读"):
        title = f"{title} · 复读"
    try:
        words = json.loads(row["words"]) if row["words"] else []
        if not isinstance(words, list):
            words = []
    except (json.JSONDecodeError, TypeError):
        words = []
    return ArticleDraft(
        title=title,
        content=row["content"] or "",
        translation=row["translation"] or "",
        words=words,
        genre=row["genre"] or "",
        theme=row["theme"] or "",
        word_level=row["word_level"] or "",
        tts_voice=row["tts_voice"],
        llm_tokens=0,
    )


# ---------------------------------------------------------------------------
# DB persistence helpers
# ---------------------------------------------------------------------------

async def _persist_words(
    job: AgentJob, review_picks: list[ReviewPick], new_picks: list[NewWordPick]
) -> None:
    """Insert agent_daily_words rows + flip the run row to 'words_ready'.

    Transactionalised: the DELETE/INSERTs into ``agent_daily_words`` and the
    ``UPDATE agent_daily_runs SET status='words_ready', words_ready_at=...``
    happen inside a single ``BEGIN ... COMMIT`` so a crash mid-write cannot
    leave the run row pointing at a half-populated word list. Idempotent
    under unique key absence — we manually delete first so a regenerate
    cleanly replaces.
    """
    async with get_db() as db:
        await db.execute("BEGIN")
        try:
            await db.execute(
                "DELETE FROM agent_daily_words WHERE user_id = ? AND plan_date = ?",
                (job.user_id, job.plan_date),
            )
            rows: list[tuple] = []
            for p in review_picks:
                rows.append(
                    (
                        job.user_id,
                        job.plan_date,
                        p.word,
                        "review",
                        float(p.score or 0.0),
                        p.picked_reason or "",
                    )
                )
            for p in new_picks:
                rows.append(
                    (
                        job.user_id,
                        job.plan_date,
                        p.word,
                        "new",
                        float(p.score or 0.0),
                        p.picked_reason or "",
                    )
                )
            if rows:
                await db.executemany(
                    "INSERT INTO agent_daily_words "
                    "(user_id, plan_date, word, source, priority, picked_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    rows,
                )
            if job.run_id is not None:
                await db.execute(
                    "UPDATE agent_daily_runs "
                    "SET status='words_ready', "
                    "    words_ready_at=CURRENT_TIMESTAMP "
                    "WHERE id=?",
                    (job.run_id,),
                )
            await db.commit()
        except Exception:
            await db.rollback()
            raise


async def _persist_article(
    job: AgentJob, draft: ArticleDraft, used_fallback: bool
) -> int:
    """Insert into ``daily_agent_articles`` with UNIQUE(user_id, plan_date).

    If a row already exists (re-run) we UPDATE it in place to keep
    feedback/thumb_up data stable. Returns the row id. The article-row write
    AND the matching ``agent_daily_runs`` status flip share a single
    transaction so a crash between the two cannot publish an orphan run row
    pointing at a non-existent article.
    """
    words_json = json.dumps(draft.words or [], ensure_ascii=False)
    async with get_db() as db:
        await db.execute("BEGIN")
        try:
            try:
                cursor = await db.execute(
                    "INSERT INTO daily_agent_articles "
                    "(user_id, plan_date, title, content, translation, words, "
                    " genre, theme, word_level, tts_voice, audio_pending) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                    (
                        job.user_id,
                        job.plan_date,
                        draft.title,
                        draft.content,
                        draft.translation,
                        words_json,
                        draft.genre,
                        draft.theme,
                        draft.word_level,
                        draft.tts_voice,
                    ),
                )
                article_id = int(cursor.lastrowid)
            except aiosqlite.IntegrityError:
                # Existing row — update body but bump regenerated_count.
                async with db.execute(
                    "SELECT id FROM daily_agent_articles "
                    "WHERE user_id = ? AND plan_date = ?",
                    (job.user_id, job.plan_date),
                ) as cur:
                    row = await cur.fetchone()
                if not row:
                    raise
                article_id = int(row["id"])
                await db.execute(
                    "UPDATE daily_agent_articles SET "
                    "  title=?, content=?, translation=?, words=?, "
                    "  genre=?, theme=?, word_level=?, tts_voice=?, "
                    "  audio_pending=1 "
                    "WHERE id=?",
                    (
                        draft.title,
                        draft.content,
                        draft.translation,
                        words_json,
                        draft.genre,
                        draft.theme,
                        draft.word_level,
                        draft.tts_voice,
                        article_id,
                    ),
                )
            if job.run_id is not None:
                await db.execute(
                    "UPDATE agent_daily_runs "
                    "SET status='article_ready', "
                    "    article_ready_at=CURRENT_TIMESTAMP, "
                    "    article_id=? "
                    "WHERE id=?",
                    (article_id, job.run_id),
                )
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    return article_id


async def _update_run(
    job: AgentJob,
    *,
    status: Optional[str] = None,
    words_ready_at_now: bool = False,
    article_ready_at_now: bool = False,
    audio_ready_at_now: bool = False,
    complete_at_now: bool = False,
    article_id: Optional[int] = None,
    llm_tokens: Optional[int] = None,
    tts_chars: Optional[int] = None,
    degraded: Optional[int] = None,
    degrade_reason: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    """Update the agent_daily_runs row for this job. Best-effort."""
    if job.run_id is None:
        return
    sets: list[str] = []
    params: list = []
    if status is not None:
        sets.append("status=?")
        params.append(status)
    if words_ready_at_now:
        sets.append("words_ready_at=CURRENT_TIMESTAMP")
    if article_ready_at_now:
        sets.append("article_ready_at=CURRENT_TIMESTAMP")
    if audio_ready_at_now:
        sets.append("audio_ready_at=CURRENT_TIMESTAMP")
    if complete_at_now:
        sets.append("complete_at=CURRENT_TIMESTAMP")
    if article_id is not None:
        sets.append("article_id=?")
        params.append(article_id)
    if llm_tokens is not None:
        sets.append("llm_tokens=?")
        params.append(int(llm_tokens))
    if tts_chars is not None:
        sets.append("tts_chars=?")
        params.append(int(tts_chars))
    if degraded is not None:
        sets.append("degraded=?")
        params.append(int(degraded))
    if degrade_reason is not None:
        sets.append("degrade_reason=?")
        params.append(degrade_reason)
    if error is not None:
        sets.append("error=?")
        params.append(error[:500])

    if not sets:
        return

    params.append(job.run_id)
    sql = f"UPDATE agent_daily_runs SET {', '.join(sets)} WHERE id=?"
    try:
        async with get_db() as db:
            await db.execute(sql, params)
            await db.commit()
    except Exception as exc:  # pragma: no cover - defence
        logger.exception("agent_daily_runs update failed: %s", exc)


# ---------------------------------------------------------------------------
# Failure plumbing
# ---------------------------------------------------------------------------

async def _persist_run_metadata(job: AgentJob) -> None:
    """Stamp ``user_tier`` + ``generator_version`` onto agent_daily_runs.

    Best-effort — silent on any failure (columns may not exist on older DBs,
    ``is_member_active`` may raise on bad timestamps, etc.). Both fields are
    captured at run start so the row reflects the membership state and prompt
    revision in effect when the pack was generated.
    """
    if job.run_id is None:
        return
    try:
        from deps import is_member_active

        async with get_db() as db:
            async with db.execute(
                "SELECT member_until FROM users WHERE id = ?",
                (job.user_id,),
            ) as cur:
                row = await cur.fetchone()
        member_until = row["member_until"] if row else None
        tier = "pro" if is_member_active(member_until) else "free"
        async with get_db() as db:
            await db.execute(
                "UPDATE agent_daily_runs SET user_tier = ?, "
                "generator_version = ? WHERE id = ?",
                (tier, GENERATOR_VERSION, job.run_id),
            )
            await db.commit()
    except Exception as exc:  # pragma: no cover - defence
        logger.warning(
            "persist run metadata failed job=%s: %s", job.job_id, exc
        )


def _make_rationale(
    snapshot: ProfileSnapshot,
    review_picks: list,
    new_picks: list,
    draft: ArticleDraft,
) -> str:
    """Build a 1-2 sentence Chinese rationale describing today's pack."""
    review_count = len(review_picks)
    new_count = len(new_picks)
    theme = (getattr(draft, "theme", None) or "今日话题").strip() or "今日话题"
    parts: list[str] = []
    if review_count > 0:
        parts.append(f"复习 {review_count} 个老词")
    if new_count > 0:
        parts.append(f"补充 {new_count} 个新词")
    if not parts:
        parts.append("基础词巩固")
    why = "、".join(parts)
    rationale = f"今天为你准备了 {why}，主题《{theme}》。"
    lapses = list(getattr(snapshot, "lapses_top_words", None) or [])
    if lapses:
        rationale += f" 你最近常错 {', '.join(lapses[:3])}，特意安排了相关复习。"
    return rationale


async def _persist_rationale(job: AgentJob, rationale: str) -> None:
    """Best-effort write of the rationale string onto agent_daily_runs."""
    if job.run_id is None or not rationale:
        return
    try:
        async with get_db() as db:
            await db.execute(
                "UPDATE agent_daily_runs SET rationale = ? WHERE id = ?",
                (rationale[:1000], job.run_id),
            )
            await db.commit()
    except Exception as exc:  # pragma: no cover - defence
        logger.warning("persist rationale failed job=%s: %s", job.job_id, exc)


async def _record_failure(job: AgentJob, error: str) -> None:
    """Funnel into BudgetGuard.record_failure if available; never raises."""
    try:
        from services.agent.guards import budget  # lazy

        await budget.record_failure(job.user_id, error)
    except Exception:
        # TODO: BudgetGuard.record_failure not available yet — worker-3 owns this.
        logger.warning(
            "agent: BudgetGuard.record_failure unavailable (job=%s err=%s)",
            job.job_id,
            error,
        )


async def _finalize_failed(
    registry: "AgentJobRegistry", job: AgentJob, reason: str
) -> None:
    job.status = "failed"
    job.error = job.error or reason
    job.finished_at = time.time()
    await _update_run(
        job,
        status="failed",
        error=job.error,
        degraded=job.degraded,
        degrade_reason=job.degrade_reason,
    )
    registry.broadcast(
        job.user_id,
        _evt(job, "failed", {"reason": reason, "error": job.error}),
    )


async def _safe(job: AgentJob, fn, *args, **kwargs):
    """Call ``fn(*args, **kwargs)`` and return its value or ``None`` on failure.

    ``None`` is the sentinel for "stage failed". The caller decides whether
    to fail the whole job or continue with a degraded path.
    """
    try:
        return await fn(*args, **kwargs)
    except asyncio.CancelledError:
        raise
    except ImportError as exc:
        # Sub-agent module not available — log a single TODO line per missing
        # import (worker-3 owns the implementations).
        logger.warning(
            "TODO worker-3: missing sub-agent for stage=%s err=%s",
            getattr(fn, "__name__", "?"),
            exc,
        )
        await _record_failure(job, f"missing_module:{exc}")
        return None
    except AttributeError as exc:
        logger.warning(
            "TODO worker-3: sub-agent attribute missing stage=%s err=%s",
            getattr(fn, "__name__", "?"),
            exc,
        )
        await _record_failure(job, f"missing_attribute:{exc}")
        return None
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "agent stage failed user=%s job=%s stage=%s: %s",
            job.user_id,
            job.job_id,
            getattr(fn, "__name__", "?"),
            exc,
        )
        await _record_failure(job, f"{getattr(fn, '__name__', '?')}:{exc}")
        return None


async def _safe_optional(job: AgentJob, fn, *args, **kwargs):
    """Like :func:`_safe` but never records a circuit failure.

    Used for stages where ImportError / NotImplementedError is acceptable —
    e.g. weekly personality summary, TTS warmer, budget commit.
    """
    try:
        return await fn(*args, **kwargs)
    except asyncio.CancelledError:
        raise
    except ImportError as exc:
        logger.warning(
            "TODO worker-3: missing optional sub-agent stage=%s err=%s",
            getattr(fn, "__name__", "?"),
            exc,
        )
        return None
    except AttributeError as exc:
        logger.warning(
            "TODO worker-3: optional sub-agent attr missing stage=%s err=%s",
            getattr(fn, "__name__", "?"),
            exc,
        )
        return None
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "agent optional stage failed job=%s stage=%s: %s",
            job.job_id,
            getattr(fn, "__name__", "?"),
            exc,
        )
        return None


# ---------------------------------------------------------------------------
# Tiny helpers
# ---------------------------------------------------------------------------

def _cancelled(job: AgentJob) -> bool:
    return job.cancel_event.is_set()


def _evt(job: AgentJob, ev_type: str, data: dict) -> dict:
    return {
        "type": ev_type,
        "run_id": job.run_id,
        "user_id": job.user_id,
        "plan_date": job.plan_date,
        "data": data,
    }


def _broadcast_progress(
    registry: Optional["AgentJobRegistry"], job: AgentJob, stage: str
) -> None:
    """Fire a single ``progress`` event for ``stage``. Best-effort.

    Centralises the previously-scattered progress-broadcast pattern so the
    pipeline only carries one shape of "stage X is starting" message and a
    single guard against missing ``registry`` / broadcast crashes.
    """
    if registry is None:
        return
    try:
        registry.broadcast(
            job.user_id,
            _evt(job, "progress", {"job_id": job.job_id, "stage": stage}),
        )
    except Exception as exc:  # pragma: no cover - defence
        logger.warning("progress broadcast failed stage=%s: %s", stage, exc)


@asynccontextmanager
async def _stage_progress(
    registry: Optional["AgentJobRegistry"], job: AgentJob, stage: str
) -> AsyncIterator[None]:
    """Async ``with`` wrapper that emits one progress event on entry.

    The body runs inside the ``with`` block; exceptions propagate normally so
    the existing ``_safe`` / ``_safe_optional`` plumbing handles them. Future
    additions (e.g. stage timing telemetry) plug in here without touching
    every call site.
    """
    _broadcast_progress(registry, job, stage)
    yield


def _split_targets(words_per_day: int) -> tuple[int, int]:
    """Split ``words_per_day`` into (review_target, new_target).

    Heuristic: 70% review, 30% new. Bounded so we always promote at least 1
    new word when ``words_per_day >= 2``.
    """
    if words_per_day <= 0:
        return 0, 0
    new_t = max(1, int(round(words_per_day * 0.3)))
    new_t = min(new_t, words_per_day)
    review_t = max(0, words_per_day - new_t)
    return review_t, new_t


async def _resolve_words_target(user_id: int) -> int:
    """Read the user's words_per_day from their active study plan, fallback 10."""
    try:
        async with get_db() as db:
            async with db.execute(
                "SELECT words_per_day FROM user_study_plans "
                "WHERE user_id = ? AND is_active = 1 "
                "ORDER BY id DESC LIMIT 1",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
        if row and row["words_per_day"]:
            return max(1, int(row["words_per_day"]))
    except Exception:
        logger.exception("resolve_words_target failed for user=%s", user_id)
    return 10


def _yesterday_iso(plan_date: str) -> str:
    from datetime import date, timedelta

    try:
        d = date.fromisoformat(plan_date)
    except ValueError:
        return plan_date
    return (d - timedelta(days=1)).isoformat()


__all__ = ["run"]
