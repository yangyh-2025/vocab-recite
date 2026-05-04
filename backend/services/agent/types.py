"""Shared dataclasses for the agent pipeline.

This module is the single source of truth for types passed between
``services.agent.{registry,orchestrator,events_aggregator,picker_review,
promoter_newword,profiler_personality,author_article,warmer_tts,guards}``.

The lead seeded this file as a coordination shim so the registry/orchestrator
worker and the sub-agent worker could ship in parallel without each defining
divergent types. If you need to add a field, add it here and import it
everywhere — do not redefine these shapes elsewhere.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Job lifecycle (registry + orchestrator)
# ---------------------------------------------------------------------------

@dataclass
class AgentJob:
    """In-memory state of a single user's daily plan run.

    Mirrors the on-disk row in ``agent_daily_runs`` but adds asyncio
    primitives that live only in process memory.
    """

    job_id: str
    user_id: int
    plan_date: str  # 'YYYY-MM-DD' Asia/Shanghai
    priority: str   # 'instant' | 'plan_change' | 'cron'
    reason: str = ""
    status: str = "queued"  # see agent_daily_runs.status enum
    flags: dict = field(default_factory=lambda: {
        "words_ready": False,
        "article_ready": False,
        "audio_ready": False,
    })
    run_id: Optional[int] = None       # PK of the agent_daily_runs row, populated by orchestrator
    article_id: Optional[int] = None
    llm_tokens: int = 0
    tts_chars: int = 0
    degraded: int = 0                   # 0=normal,1=fallback_yesterday,2=text_only,3=skip
    degrade_reason: Optional[str] = None
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: Optional[str] = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: Optional[asyncio.Task] = None


# ---------------------------------------------------------------------------
# EventAggregator output → consumed by Picker / Promoter / Profiler / Author
# ---------------------------------------------------------------------------

@dataclass
class ProfileSnapshot:
    """Lightweight derived view of a user's recent learning behavior.

    Built by ``services.agent.events_aggregator.aggregate``. Fields are all
    optional / defaulted so a brand-new user with zero events still produces
    a usable snapshot.
    """

    user_id: int
    rating_hist: dict = field(default_factory=dict)         # {0: count, 1: count, 2: count}
    response_ms_avg: Optional[float] = None
    response_ms_p50: Optional[float] = None
    response_ms_p90: Optional[float] = None
    lapses_top_words: list[str] = field(default_factory=list)  # top-20 words by lapses, desc
    recent_skip_rate: float = 0.0
    recent_delete_rate: float = 0.0
    last_session_date: Optional[str] = None
    sessions_last_14d: int = 0
    prefer_level: Optional[str] = None                       # echoed from users.agent_prefer_level
    topic_blacklist: list[str] = field(default_factory=list) # echoed from users.agent_topic_blacklist
    personality_summary: Optional[str] = None                # weekly LLM summary if cached
    days_since_last_complete: int = 999                       # days since last successful agent run; 999 = never
    # Free-form payload for sub-agents to share intermediate analysis:
    extras: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Picker / Promoter output → ArticleAuthor input
# ---------------------------------------------------------------------------

@dataclass
class ReviewPick:
    word: str
    word_id: Optional[int] = None
    next_due_date: Optional[str] = None
    lapses: int = 0
    repetitions: int = 0
    days_overdue: int = 0
    last_response_ms: Optional[int] = None
    recent_rating_avg: Optional[float] = None
    score: float = 0.0
    picked_reason: str = ""


@dataclass
class NewWordPick:
    word: str
    word_id: Optional[int] = None
    score: float = 0.0
    picked_reason: str = ""


# ---------------------------------------------------------------------------
# ArticleAuthor output → LintGuard / TTSWarmer input
# ---------------------------------------------------------------------------

@dataclass
class ArticleDraft:
    title: str
    content: str          # English body
    translation: str      # Chinese translation
    words: list[str]      # Words covered (subset of target words)
    genre: str
    theme: str
    word_level: str
    tts_voice: Optional[str] = None
    llm_tokens: int = 0   # tokens billed for this draft
    raw_response: Optional[str] = None  # opaque payload for debugging
    rationale: Optional[str] = None     # 1-2 sentence Chinese rationale (LLM-authored when available)


# ---------------------------------------------------------------------------
# LintGuard output → ArticleAuthor.rewrite input + orchestrator decision
# ---------------------------------------------------------------------------

@dataclass
class LintIssue:
    rule: str       # 'coverage' | 'ascii' | 'sent_len_stddev' | 'word_count'
    severity: str   # 'error' (must rewrite) | 'warn' (allow but log)
    message: str
    actual: Optional[float] = None
    expected: Optional[float] = None


@dataclass
class LintReport:
    ok: bool
    issues: list[LintIssue] = field(default_factory=list)
    coverage_ratio: Optional[float] = None
    ascii_ratio: Optional[float] = None
    sent_len_stddev: Optional[float] = None
    word_count: Optional[int] = None


# ---------------------------------------------------------------------------
# BudgetGuard verdict → orchestrator preflight decision
# ---------------------------------------------------------------------------

@dataclass
class BudgetVerdict:
    allow: bool
    block_reason: Optional[str] = None     # 'platform_llm' | 'platform_tts' | 'user_llm' | 'user_tts' | 'circuit_open' | None
    blocked_until: Optional[str] = None    # ISO timestamp if circuit-open
    platform_llm_remaining: int = 0
    platform_tts_remaining: int = 0
    user_llm_remaining: int = 0
    user_tts_remaining: int = 0


__all__ = [
    "AgentJob",
    "ProfileSnapshot",
    "ReviewPick",
    "NewWordPick",
    "ArticleDraft",
    "LintIssue",
    "LintReport",
    "BudgetVerdict",
]
