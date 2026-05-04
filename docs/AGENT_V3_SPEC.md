# Agent V3 Implementation Spec — 文中背单词

**Status**: contract for the 6-worker rollout. Workers MUST treat this file as the single source of truth.
**Scope**: all three phases (MVP + Guards/Cron + 真懂用户), implemented in one rollout.
**Schema target**: `CURRENT_SCHEMA_VERSION = 11`.

> If anything in this spec conflicts with existing code, raise it back to the lead before changing the contract. Do not silently diverge.

---

## 1. Goals (one line each)

1. Every signed-in user gets a daily "今日学习包" (复习词 + 新词 + 文章) without manual effort.
2. Brand-new users see their first plan within ~1s of finishing signup, never "wait until tomorrow".
3. The agent reads every behavior signal (rating, response_ms, lapses, skip, delete, lookup) and adapts.
4. Platform + per-user budgets cap LLM/TTS spend; circuit breaker stops runaway costs.
5. Agent articles never pollute the user-facing `/history` page; they live in a separate table.
6. Two tiers only: 普通 (read-only article, gray button) vs PRO (read article inline + 换一篇).

---

## 2. Schema migration v10 → v11

Add to `database.py`: `CURRENT_SCHEMA_VERSION = 11`, register `_migrate_v11_agent(db)` after the v10 step.

### 2.1 New tables

```sql
-- One row per (user, date). Tracks the lifecycle of today's plan.
CREATE TABLE IF NOT EXISTS agent_daily_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    plan_date       TEXT    NOT NULL,                    -- 'YYYY-MM-DD' Asia/Shanghai
    status          TEXT    NOT NULL DEFAULT 'queued',   -- queued|preparing|words_ready|article_ready|complete|failed|expired
    priority        TEXT    NOT NULL DEFAULT 'cron',     -- instant|plan_change|cron
    words_ready_at  TIMESTAMP,
    article_ready_at TIMESTAMP,
    audio_ready_at  TIMESTAMP,
    complete_at     TIMESTAMP,
    article_id      INTEGER,                              -- FK -> daily_agent_articles.id (nullable)
    llm_model       TEXT,
    llm_tokens      INTEGER NOT NULL DEFAULT 0,
    tts_chars       INTEGER NOT NULL DEFAULT 0,
    degraded        INTEGER NOT NULL DEFAULT 0,           -- 0=normal,1=fallback_yesterday,2=text_only,3=skip
    degrade_reason  TEXT,
    error           TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, plan_date)
);
CREATE INDEX IF NOT EXISTS idx_agent_daily_runs_status ON agent_daily_runs(status, plan_date);

-- Article body lives here, NOT in user_articles (so /history stays clean).
CREATE TABLE IF NOT EXISTS daily_agent_articles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    plan_date       TEXT    NOT NULL,
    title           TEXT    NOT NULL,
    content         TEXT    NOT NULL,
    translation     TEXT    NOT NULL,
    words           TEXT    NOT NULL,                     -- JSON array of words covered
    genre           TEXT    NOT NULL,
    theme           TEXT    NOT NULL,
    word_level      TEXT    NOT NULL,
    tts_voice       TEXT,
    audio_path      TEXT,
    audio_pending   INTEGER NOT NULL DEFAULT 1,           -- 0=ready,1=still warming
    thumb_up        INTEGER,                              -- NULL|0|1 (用户反馈)
    feedback_text   TEXT,
    regenerated_count INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, plan_date)
);

-- Word queue for today.
CREATE TABLE IF NOT EXISTS agent_daily_words (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    plan_date       TEXT    NOT NULL,
    word            TEXT    NOT NULL,
    source          TEXT    NOT NULL,                     -- 'review'|'new'
    priority        REAL    NOT NULL DEFAULT 0.0,
    picked_reason   TEXT,                                 -- e.g. 'lapses=3,due_today'
    completed_at    TIMESTAMP,
    skipped_at      TIMESTAMP,
    deleted_at      TIMESTAMP,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_agent_daily_words_user_date ON agent_daily_words(user_id, plan_date);

-- Platform-wide daily budget gauge.
CREATE TABLE IF NOT EXISTS agent_daily_budget (
    stat_date    TEXT PRIMARY KEY,                        -- 'YYYY-MM-DD' Asia/Shanghai
    llm_tokens   INTEGER NOT NULL DEFAULT 0,
    tts_chars    INTEGER NOT NULL DEFAULT 0,
    llm_limit    INTEGER NOT NULL DEFAULT 5000000,        -- ~5M tokens/day, override via settings
    tts_limit    INTEGER NOT NULL DEFAULT 2000000,        -- ~2M chars/day
    run_count    INTEGER NOT NULL DEFAULT 0,
    fail_count   INTEGER NOT NULL DEFAULT 0,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Per-user daily cap.
CREATE TABLE IF NOT EXISTS agent_user_budget (
    user_id      INTEGER NOT NULL REFERENCES users(id),
    stat_date    TEXT    NOT NULL,
    llm_tokens   INTEGER NOT NULL DEFAULT 0,
    tts_chars    INTEGER NOT NULL DEFAULT 0,
    run_count    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, stat_date)
);

-- 7-day failure circuit breaker.
CREATE TABLE IF NOT EXISTS agent_user_circuit (
    user_id          INTEGER PRIMARY KEY REFERENCES users(id),
    fail_count       INTEGER NOT NULL DEFAULT 0,
    last_fail_at     TIMESTAMP,
    last_success_at  TIMESTAMP,
    blocked_until    TIMESTAMP                            -- NULL = not blocked
);

-- Behavior event log. Used by EventAggregator + PersonalityProfiler + ReviewPicker.
CREATE TABLE IF NOT EXISTS user_study_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id),
    plan_date    TEXT,                                    -- nullable for events outside a plan
    word         TEXT,                                    -- denormalized for fast filtering
    event_type   TEXT    NOT NULL,                        -- flip|skip|delete|lookup|rate_0|rate_1|rate_2|article_open|article_finish|article_thumb_up|article_thumb_down
    response_ms  INTEGER,
    payload      TEXT,                                    -- JSON for extra context
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_study_events_user_date ON user_study_events(user_id, plan_date);
CREATE INDEX IF NOT EXISTS idx_study_events_user_word ON user_study_events(user_id, word);
```

### 2.2 Column additions to existing tables

```sql
-- users: agent personalization.
ALTER TABLE users ADD COLUMN agent_topic_blacklist TEXT;       -- JSON array, e.g. ["politics","sports"]
ALTER TABLE users ADD COLUMN agent_prefer_level    TEXT;       -- e.g. 'A2'|'B1'|'B2'|'C1'

-- user_daily_stats: separate counter so agent reads don't double-count.
ALTER TABLE user_daily_stats ADD COLUMN agent_article_read INTEGER NOT NULL DEFAULT 0;
```

Use `_ensure_column(db, table, col, decl)` (existing helper) for the ALTERs to stay idempotent.

### 2.3 point_ledger CHECK extension

The existing CHECK is `('task','checkin','redeem','admin','referral','easter_egg','card')`. Extend to add `'agent'`. Use the **rename-and-copy idiom from `_migrate_v7_cards_and_tasks`** (line ~709 of `database.py`):

1. `ALTER TABLE point_ledger RENAME TO point_ledger_old_v10`
2. `CREATE TABLE point_ledger (..., CHECK(source IN (...,'agent')))`
3. `INSERT INTO point_ledger SELECT * FROM point_ledger_old_v10`
4. `DROP TABLE point_ledger_old_v10`
5. Recreate any indexes you find on `point_ledger_old_v10` before dropping it.

---

## 3. File layout (backend)

```
backend/
  services/
    agent/
      __init__.py
      registry.py            # AgentJobRegistry (mirrors CacheJobRegistry)
      orchestrator.py        # The job worker — runs the sub-agent pipeline
      scheduler.py           # 00:30 cron + 03:30 retry + 04:00 atomic switch
      events_aggregator.py   # Sub-agent: aggregate user_study_events into a profile
      picker_review.py       # Sub-agent: choose which review words to surface
      promoter_newword.py    # Sub-agent: choose how many new words to promote
      profiler_personality.py # Sub-agent: weekly LLM-summarized profile
      author_article.py      # Sub-agent: LLM article writer
      warmer_tts.py          # Sub-agent: TTS warm-up
      guards/
        __init__.py
        budget.py            # BudgetGuard
        lint.py              # LintGuard
      types.py               # Shared dataclasses + Pydantic models
  routers/
    study_today.py           # /api/study/today/*
    admin_agent.py           # /api/admin/agent-*
```

Existing files to touch:
- `database.py`: add `_migrate_v11_agent(db)`, bump `CURRENT_SCHEMA_VERSION`.
- `main.py`: register `app.state.agent_jobs = AgentJobRegistry()`, mount the new routers, start `agent_scheduler` task on `lifespan` startup, cancel on shutdown.
- `services/tasks.py`: register the 6 new task slugs (see §8). Add the corresponding `get_task_progress` branches.
- `routers/auth.py` (or wherever signup completes): on book selection, call `app.state.agent_jobs.start_instant(user_id, ...)` to kick off the cold-start plan.
- `routers/study.py`: on every rating submission, append to `user_study_events`.

---

## 4. AgentJobRegistry (registry.py)

Mirrors `services.cache_jobs.CacheJobRegistry` but with **three priority queues** and a **global semaphore of 5**.

```python
class AgentJobRegistry:
    GLOBAL_CONCURRENCY = 5

    def __init__(self) -> None:
        self._sem = asyncio.Semaphore(self.GLOBAL_CONCURRENCY)
        self._queues: dict[str, asyncio.PriorityQueue] = {
            "instant":     asyncio.PriorityQueue(),  # signup, manual prepare, regen
            "plan_change": asyncio.PriorityQueue(),  # user changed prefs/blacklist
            "cron":        asyncio.PriorityQueue(),  # 00:30 daily batch
        }
        self._jobs: dict[str, AgentJob] = {}    # by job_id
        self._user_inflight: dict[int, str] = {} # user_id -> job_id (one in-flight job per user)
        self._dispatcher_task: Optional[asyncio.Task] = None
        # SSE fan-out (same pattern as CacheJobRegistry):
        self._subscribers: dict[int, list[asyncio.Queue]] = {}  # by user_id

    async def start(self) -> None: ...        # spawns the dispatcher loop
    async def shutdown(self) -> None: ...

    async def enqueue(self, *, user_id: int, plan_date: str, priority: str, reason: str) -> AgentJob: ...
    async def get_or_create_for_today(self, user_id: int) -> AgentJob: ...
    def snapshot(self, job: AgentJob) -> dict: ...
    def subscribe(self, user_id: int) -> asyncio.Queue: ...
    def unsubscribe(self, user_id: int, q: asyncio.Queue) -> None: ...
    def broadcast(self, user_id: int, event: dict) -> None: ...
```

`AgentJob` dataclass (in `types.py`):

```python
@dataclass
class AgentJob:
    job_id: str
    user_id: int
    plan_date: str
    priority: str                # 'instant'|'plan_change'|'cron'
    status: str = "queued"       # see agent_daily_runs.status enum
    flags: dict = field(default_factory=lambda: {
        "words_ready": False, "article_ready": False, "audio_ready": False
    })
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: Optional[str] = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
```

**Dispatcher loop**: drain queues in order `instant > plan_change > cron`. Each job awaits the semaphore, then `await orchestrator.run(job)`.

**Per-user dedup**: if a user already has an in-flight job for `plan_date`, `enqueue` returns the existing job (don't queue a duplicate). For `instant` priority pre-empting a queued `cron` for the same user, mark the cron one as `superseded` and enqueue the instant one.

---

## 5. Orchestrator pipeline (orchestrator.py)

Strict order, each stage broadcasts an SSE event and persists progress to `agent_daily_runs`:

```
BudgetGuard.preflight(user_id, plan_date)
  → if blocked: write degrade=3, status='failed', broadcast 'blocked', return.
EventAggregator.run(user_id)
  → returns ProfileSnapshot (bins of rating_hist, response_ms_avg, lapses_top_words, recent_skip_rate).
ReviewPicker.run(user_id, profile)
  → returns ordered list of review words (target ≈ plan.words_per_day - new_words_today).
NewWordPromoter.run(user_id, profile)
  → returns ordered list of new words.
[INSERT agent_daily_words rows; mark words_ready=True; broadcast 'words_ready'.]
PersonalityProfiler.maybe_run(user_id, profile)
  → may invoke LLM for a weekly summary; cached for 7 days.
ArticleAuthor.run(user_id, words, profile)
  → LLM call; returns ArticleDraft.
LintGuard.check(draft, words)
  → if fails: ArticleAuthor.rewrite(draft, issues) once; if still fails → degrade=1 (use yesterday).
[INSERT daily_agent_articles row; mark article_ready=True; broadcast 'article_ready'.]
TTSWarmer.run(article)
  → background TTS; on completion, set audio_pending=0; broadcast 'audio_ready'.
BudgetGuard.commit(usage)
  → write to agent_daily_budget + agent_user_budget; reset circuit.fail_count on success.
status='complete'; broadcast 'complete'.
```

Every stage that fails calls `BudgetGuard.record_failure(user_id, exc)` which increments circuit fail_count and may set `blocked_until`.

### 5.1 Sub-agent interfaces (single file each, all in `services/agent/`)

```python
# events_aggregator.py
async def aggregate(user_id: int, days: int = 14) -> ProfileSnapshot:
    """Read user_study_events, user_study_cards, user_daily_stats; return derived profile."""

# picker_review.py
async def pick(user_id: int, profile: ProfileSnapshot, target: int) -> list[ReviewPick]:
    """Return prioritized due cards. Phase-3 ranking weights: lapses (40%), days_overdue (30%),
       last_response_ms (20%), recent_rating_avg (10%). Phase-1 fallback: SM-2 next_due_date order."""

# promoter_newword.py
async def promote(user_id: int, profile: ProfileSnapshot, target: int) -> list[NewWordPick]:
    """Return new (status=0) words. Caps target at user_study_plans.words_per_day - already-active."""

# profiler_personality.py
async def maybe_run(user_id: int, profile: ProfileSnapshot) -> Optional[str]:
    """Run weekly LLM summary if last_run > 7 days; returns short text or None.
       Caches into users.agent_personality_summary (add column if it doesn't already exist)."""

# author_article.py
async def write(user_id: int, words: list[str], profile: ProfileSnapshot,
                topic_blacklist: list[str], prefer_level: str) -> ArticleDraft:
    """Calls LLM; ≥80% target word coverage, ascii_ratio≥0.95, sent_len_stddev within bounds."""

async def rewrite(draft: ArticleDraft, issues: list[str]) -> ArticleDraft: ...

# warmer_tts.py
async def warm(article_id: int, content: str) -> None:
    """Background TTS warm. Updates daily_agent_articles.audio_path + audio_pending=0."""

# guards/budget.py
async def preflight(user_id: int, plan_date: str) -> BudgetVerdict:
    """Reads agent_daily_budget + agent_user_budget + agent_user_circuit.
       Returns block_reason if any cap exceeded or circuit blocked_until > now."""
async def commit(user_id: int, plan_date: str, llm_tokens: int, tts_chars: int) -> None: ...
async def record_failure(user_id: int, error: str) -> None: ...
async def reset_circuit(user_id: int) -> None: ...

# guards/lint.py
async def check(draft: ArticleDraft, target_words: list[str]) -> LintReport:
    """Coverage ≥0.80, ascii ≥0.95, sent_len_stddev within level bounds, word_count within ±20%."""
```

Phase-1 stub policy: each sub-agent must work end-to-end (no `raise NotImplementedError`). Phase-3 upgrades the heuristics, but **the v3 rollout already has working defaults** — workers must not ship a stub that throws.

---

## 6. Routes

### 6.1 User-facing — `routers/study_today.py`

| Method | Path                              | Body / params                   | Returns |
|--------|-----------------------------------|---------------------------------|---------|
| POST   | `/api/study/today/prepare`        | `{}`                            | `{job: snapshot}` — creates instant-priority job for caller |
| GET    | `/api/study/today/state`          | -                               | `{run, words_ready, article_ready, audio_ready, status, degraded, error}` |
| GET    | `/api/study/today/stream`         | SSE                             | Live events: `words_ready`, `article_ready`, `audio_ready`, `complete`, `failed`, `blocked` |
| GET    | `/api/study/today/words`          | -                               | `{words: [{word, source, priority, picked_reason}]}` |
| GET    | `/api/study/today/article`        | -                               | full article body or 404 if not ready |
| POST   | `/api/study/today/feedback`       | `{thumb_up: 0|1, text?: str}`   | `{ok: true}` |
| POST   | `/api/study/today/regenerate`     | `{}`                            | `{job: snapshot}` — PRO only; counts toward per-user budget |
| POST   | `/api/study/event`                | `{word?, event_type, response_ms?, payload?}` | `{ok: true}` |

All routes require `get_current_user`. `regenerate` adds a `requires_member` check.

### 6.2 Admin-facing — `routers/admin_agent.py`

| Method | Path                              | Returns |
|--------|-----------------------------------|---------|
| GET    | `/api/admin/agent-runs`           | last 200 runs with status/timing/cost |
| GET    | `/api/admin/agent-budget`         | today's `agent_daily_budget` row + top 20 user spenders |
| GET    | `/api/admin/agent-jobs/current`   | dispatcher snapshot (queues lengths, in-flight) |
| GET    | `/api/admin/agent-jobs/stream`    | SSE — fan-out of every job state change (admin global) |
| POST   | `/api/admin/agent-jobs/cancel`    | `{user_id, plan_date}` → cancel a specific user's job |

All require `get_current_admin`.

---

## 7. SSE event types

User stream `/api/study/today/stream` emits JSON dicts with shape:

```json
{ "type": "words_ready" | "article_ready" | "audio_ready" | "complete" | "failed" | "blocked" | "progress",
  "run_id": int, "user_id": int, "plan_date": "YYYY-MM-DD",
  "data": { ... type-specific ... } }
```

Heartbeat: `: ping\n\n` every 15s on idle.

---

## 8. Points integration

Add to `services/tasks.py`:

```python
# Newbie tier
{"slug": "agent_first_use",     "title": "首次完成今日学习包", "description": "完成你的第一份AI每日学习包。", "category": "newbie", "target": 1,  "points": 500},
# Daily tier (added to DAILY_POOL — increases pool size; deterministic sample stays at 3)
{"slug": "daily_agent_words",   "title": "今日完成所有AI推送词", "description": "今日学习包内全部单词翻面或标记。", "category": "daily",  "target": 1,  "points": 300},
{"slug": "daily_agent_article", "title": "今日读完AI文章",       "description": "今日学习包配套文章读完。",        "category": "daily",  "target": 1,  "points": 200},
{"slug": "daily_agent_perfect", "title": "今日全部满意",          "description": "今日所有词标记『认识』+ 文章👍。", "category": "daily",  "target": 1,  "points": 500},
# Weekly tier
{"slug": "agent_streak_7",      "title": "连续 7 天完成学习包", "description": "连续 7 天完成今日学习包。", "category": "weekly", "target": 7,  "points": 1500},
# Monthly-equivalent (still weekly category, but target 30; survives because weekly window is 7-day rolling — so this auto-rolls into a Phase-3-only gate. SAFE TO DEFER if blocked.)
{"slug": "agent_streak_30",     "title": "连续 30 天完成学习包", "description": "连续 30 天完成今日学习包。", "category": "weekly", "target": 30, "points": 5000},
```

`get_task_progress` branches MUST be added for every new slug. Compute from `agent_daily_runs.status='complete'` rows.

`point_ledger` source for these is `'agent'` — covered by §2.3 CHECK extension.

---

## 9. Frontend contracts

### 9.1 Replace StudyPage's plan dashboard

`frontend/src/pages/StudyPage.tsx`: keep the no-plan book picker, but when a plan exists render the new "今日学习包" card:

- Two big buttons: **「开始背词」** + **「开始阅读」**.
- Top progress bar reads from `/api/study/today/state` (words_completed/words_total, article_read flag).
- Below: ready-flag chips (📘 词 ✅, 📰 文 ⏳, 🔊 音 ⏳).
- Subscribe to `/api/study/today/stream` to flip flags live.
- Member gating:
  - 普通: 「开始阅读」 disabled (gray) with tooltip "PRO 解锁文章阅读".
  - PRO: both enabled. PRO also sees a 「换一篇」 button when `article_ready=true`.

### 9.2 New routes

- `/study/article/today` — reuses `ArticleView.tsx`'s component pattern (DictionaryContent + selection handlers + AudioPlayer) but pulls article from `/api/study/today/article` and dictionary lookups still go through `lookupApi`. Audio source switches between local `audio_path` and `cachedPlayWordAudio` per current code.
- `/settings/study` (or extend existing settings page) — fields:
  - 学习水平偏好 (A2/B1/B2/C1/C2)
  - 不希望出现的话题 (multiselect)
  - 每日新词数 (existing words_per_day, just surface it)
  - On change: PATCH `/api/users/me` with `agent_prefer_level` + `agent_topic_blacklist` then call `/api/study/today/prepare?reason=plan_change`.

### 9.3 SSE consumption hook

Add `frontend/src/hooks/useTodayStream.ts`:

```ts
export function useTodayStream(): TodayState {
  // Returns { run, wordsReady, articleReady, audioReady, status, error }.
  // Connects to /api/study/today/stream with EventSource.
  // On error: exponential backoff (1s,2s,5s,10s,30s) up to 5 retries, then surfaces error.
  // Always pulls /api/study/today/state once on mount before opening EventSource.
}
```

---

## 10. Cold-start path (Instant-Prep)

Hot path the new-user must hit:

1. User finishes signup wizard (book selection step) → frontend calls `POST /api/users/me/onboarding-complete` (or whichever endpoint already commits the book).
2. Backend route, before returning, calls `await app.state.agent_jobs.enqueue(user_id, plan_date=today, priority='instant', reason='signup')`.
3. Frontend redirects to `/study`. StudyPage opens SSE stream immediately.
4. `words_ready` event arrives ~1s later → "开始背词" button enables.
5. `article_ready` event arrives 5–30s later → 普通 sees article exists (read-only blurb), PRO can click into it.
6. `audio_ready` event arrives 30–60s later → article TTS plays inline.

**Fallback if SSE disconnects**: poll `/api/study/today/state` every 2s for ≤ 60s.

**If user lands on /study with no run row yet** (e.g. they bypassed signup hook): StudyPage automatically POSTs `/api/study/today/prepare` once and starts the SSE stream.

---

## 11. Cron schedule

Implemented in `services/agent/scheduler.py`, started by `main.py` lifespan.

| Time (Asia/Shanghai) | What runs |
|---|---|
| 00:30 | Iterate every active user with a study plan; enqueue `priority=cron` jobs |
| 03:30 | Retry pass: requeue any rows still `failed` or `queued` from the 00:30 batch |
| 04:00 | Atomic switch: UPDATE `agent_daily_runs SET status='expired' WHERE plan_date < today`. Old article URLs return `410 Gone` after a 5-minute grace period |

Use `asyncio.sleep` against an explicit Asia/Shanghai clock (not cron expressions). Implement as a single long-running `asyncio.Task` with `while not shutdown_event.is_set(): await sleep_until_next_tick()`.

---

## 12. Degrade contract

When the article author / TTS / LLM fails or budget blocks:

| Degrade level | Meaning | User experience |
|---|---|---|
| 0 | normal | full article + audio |
| 1 | yesterday fallback | reuse yesterday's article (mark `article.title` with " · 复读" suffix) |
| 2 | text-only | article text but no audio (button disabled) |
| 3 | skip | no article; words-only; banner "今日仅推送单词，文章稍后补发" |

`agent_daily_runs.degraded` records this. Frontend renders accordingly.

---

## 13. Verification criteria (worker-6 scope)

1. `pytest backend/tests/test_migration_v11.py` — boots an empty SQLite, runs `init_db`, asserts all 7 new tables + 3 columns + extended CHECK exist.
2. `pytest backend/tests/test_agent_cold_start.py` — registers a user, completes signup wizard, asserts `agent_daily_runs` row appears within 2s, `words_ready=True` within 5s, `article_ready=True` within 60s.
3. `pytest backend/tests/test_lint_guard.py` — feeds known-bad drafts (low coverage, non-ascii, length skew) and asserts LintGuard rejects them.
4. `pytest backend/tests/test_points_agent.py` — completes a full plan + thumbs up; asserts each of the 6 new task slugs awards points exactly once.
5. Smoke test: backend running, frontend running, register → /study within 60s shows ready flags.

---

## 14. Worker assignments (Wave 1 → Wave 2)

| Worker | Wave | Subagent type | Files in scope |
|---|---|---|---|
| 1 | 1 | executor (sonnet) | `database.py` migration v11 + this spec freeze |
| 2 | 2 | executor (opus) | `services/agent/{registry,orchestrator,scheduler,types}.py` + `main.py` wire-up |
| 3 | 2 | executor (sonnet) | `services/agent/{events_aggregator,picker_review,promoter_newword,profiler_personality,author_article,warmer_tts,guards/budget,guards/lint}.py` |
| 4 | 2 | executor (sonnet) | `routers/{study_today,admin_agent}.py` + signup hook + `services/tasks.py` slug additions + `routers/study.py` event tracking |
| 5 | 2 | designer (sonnet) | `frontend/src/pages/StudyPage.tsx`, `frontend/src/pages/StudyArticleToday.tsx`, `frontend/src/hooks/useTodayStream.ts`, settings page extension |
| 6 | 2 | verifier (sonnet) | `backend/tests/*` + smoke run + spec consistency check |

Worker 1 MUST finish before Workers 2–6 start. After Worker 1, the lead reviews the migration and only then spawns Wave 2 in parallel.

---

## 15. Hard constraints

- No `mock`/`stub`-style dummy LLM responses in committed code. Use `services.llm.lookup_word`/equivalent. If LLM env not configured, BudgetGuard short-circuits with `degraded=3`, never throws.
- No `print()`-based logging — use `logger = logging.getLogger(__name__)`.
- All async DB access uses `async with get_db() as db:` (see existing pattern).
- All UNIQUE-constrained inserts use `try/except aiosqlite.IntegrityError` re-read (see `tasks.py:622`).
- Frontend strings stay in Chinese unless reading existing English (e.g. status enum keys remain English).
- No new npm or pip dependencies. Reuse existing.

---

## 16. Out of scope (do NOT implement now)

- Multi-language support beyond zh/en.
- Voice cloning.
- Article export.
- Any change to `routers/cache.py` or `routers/admin_wordbooks.py` (the cache-preheat system is the pattern reference, not a refactor target).
- Dropping or renaming any existing column.
