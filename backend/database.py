"""SQLite schema + lightweight migration runner.

Layer 0 of the 文中背单词 rebuild:
- Adds the 13 new tables required by the user/membership system.
- Keeps the existing ``words`` / ``articles`` tables so the current public API
  remains functional until Layer 2 replaces those routers.
- Migrates ``settings`` rows from ``llm_*`` / ``tts_*`` to ``admin.*`` so the
  admin namespace becomes canonical.
- Bootstraps a default admin (``admin`` / ``admin123``) with
  ``must_change_password = 1``.
"""

from __future__ import annotations

import os
import aiosqlite
from contextlib import asynccontextmanager

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "vocab.db")
AUDIO_DIR = os.path.join(BASE_DIR, "data", "audio")
AVATAR_DIR = os.path.join(BASE_DIR, "data", "avatars")

CURRENT_SCHEMA_VERSION = 13


async def init_db() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(AVATAR_DIR, exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys = ON")

        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY
            )
            """
        )
        async with db.execute("SELECT MAX(version) AS v FROM schema_version") as cur:
            row = await cur.fetchone()
            current_version = row["v"] if row and row["v"] is not None else 0

        # Always ensure base tables exist (legacy + new) — these are idempotent.
        await _create_legacy_tables(db)
        await _create_v1_tables(db)

        if current_version < 1:
            await _migrate_settings_namespace(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (1,))

        if current_version < 2:
            await _bootstrap_admin_and_defaults(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (2,))

        if current_version < 3:
            await _migrate_v3_user_fields(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (3,))

        if current_version < 4:
            await _migrate_v4_referral_and_tts_cache(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (4,))

        if current_version < 5:
            await _migrate_v5_study_tables(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (5,))

        if current_version < 6:
            await _migrate_v6_points_tasks_stats(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (6,))

        if current_version < 7:
            await _migrate_v7_cards_and_tasks(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (7,))

        if current_version < 8:
            await _migrate_v8_value_type_referral_planner(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (8,))

        if current_version < 9:
            await _migrate_v9_checkin_points(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (9,))

        if current_version < 10:
            await _migrate_v10_theme_preference(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (10,))

        if current_version < 11:
            await _migrate_v11_agent(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (11,))

        if current_version < 12:
            await _migrate_v12_agent_v3(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (12,))

        if current_version < 13:
            await _migrate_v13_agent_v3_optim(db)
            await db.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (13,))

        await db.commit()


async def _ensure_column(
    db: aiosqlite.Connection,
    table: str,
    column: str,
    decl: str,
) -> None:
    """Idempotent ALTER TABLE ADD COLUMN — silently ignores existing columns."""
    try:
        await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------

async def _create_legacy_tables(db: aiosqlite.Connection) -> None:
    """Tables that already existed before the rebuild — keep idempotent.

    We intentionally retain ``words`` and ``articles`` so the current
    routers keep working until Layer 2 swaps them for the user-scoped
    versions.  ``lookup_cache`` and ``settings`` are also reused as-is.
    """
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT NOT NULL UNIQUE,
            gen_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            content TEXT NOT NULL,
            translation TEXT,
            word_ids TEXT,
            word_level TEXT,
            genre TEXT,
            theme TEXT,
            word_count INTEGER,
            tts_prompt TEXT,
            tts_voice TEXT,
            audio_data BLOB,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS lookup_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phrase TEXT NOT NULL UNIQUE,
            result TEXT NOT NULL,
            audio_data BLOB,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    # Backfill audio_data column if a pre-rebuild DB lacked it.
    try:
        await db.execute("ALTER TABLE lookup_cache ADD COLUMN audio_data BLOB")
    except Exception:
        pass


async def _create_v1_tables(db: aiosqlite.Connection) -> None:
    # 1. users
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            phone TEXT,
            password_hash TEXT NOT NULL,
            avatar TEXT DEFAULT '🐱',
            school TEXT,
            grade TEXT,
            learning_level TEXT,
            member_until TIMESTAMP,
            token_version INTEGER DEFAULT 0,
            must_change_password INTEGER DEFAULT 0,
            has_used_trial INTEGER DEFAULT 0,
            has_easter_egg_used INTEGER DEFAULT 0,
            lookup_count INTEGER DEFAULT 0,
            generation_count INTEGER DEFAULT 0,
            deleted_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_users_phone ON users(phone)")

    # 2. verification_codes
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS verification_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            identifier TEXT NOT NULL,
            code TEXT NOT NULL,
            purpose TEXT NOT NULL,
            expires_at TIMESTAMP NOT NULL,
            used INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_verif_lookup ON verification_codes(identifier, purpose, used)"
    )

    # 3. email_send_log
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS email_send_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip TEXT,
            identifier TEXT,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_email_log_ip ON email_send_log(ip, sent_at)")
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_email_log_identifier ON email_send_log(identifier, sent_at)"
    )

    # 4. captcha_sessions
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS captcha_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL UNIQUE,
            code TEXT NOT NULL,
            ip TEXT,
            expires_at TIMESTAMP NOT NULL,
            used INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_captcha_ip ON captcha_sessions(ip, created_at)")

    # 5. admin_users
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS admin_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            must_change_password INTEGER DEFAULT 1,
            token_version INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # 6. activation_codes
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS activation_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            type TEXT NOT NULL CHECK(type IN ('reusable', 'onetime')),
            days INTEGER NOT NULL,
            max_uses INTEGER,
            current_uses INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            batch_id TEXT,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_by TEXT
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_codes_batch ON activation_codes(batch_id)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_codes_active ON activation_codes(active)")

    # 7. code_redemptions
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS code_redemptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code_id INTEGER NOT NULL REFERENCES activation_codes(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            redeemed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (code_id, user_id)
        )
        """
    )

    # 8. user_task_completions
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_task_completions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            task_slug TEXT NOT NULL,
            days_granted INTEGER NOT NULL,
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, task_slug)
        )
        """
    )

    # 9. user_checkins
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_checkins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            checkin_date TEXT NOT NULL,
            streak_day INTEGER NOT NULL,
            days_granted INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, checkin_date)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_checkin_user ON user_checkins(user_id, checkin_date)"
    )

    # 10. membership_grants
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS membership_grants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            days INTEGER NOT NULL,
            source TEXT NOT NULL,
            ref_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_grants_user ON membership_grants(user_id)")

    # 11. user_words
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            word TEXT NOT NULL,
            gen_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, word)
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_user_words_user ON user_words(user_id)")

    # 12. user_articles
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            title TEXT,
            content TEXT NOT NULL,
            translation TEXT,
            word_ids TEXT,
            word_level TEXT,
            genre TEXT,
            theme TEXT,
            word_count INTEGER,
            tts_prompt TEXT,
            tts_voice TEXT,
            audio_path TEXT,
            audio_pending INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_articles_user ON user_articles(user_id, created_at DESC)"
    )

    # 13. guest_lookup_log — IP-scoped lookup limit
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS guest_lookup_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip TEXT NOT NULL,
            lookup_date TEXT NOT NULL,
            count INTEGER DEFAULT 1,
            UNIQUE (ip, lookup_date)
        )
        """
    )

    # 14. user_actions — generic action audit (lookups, generations, …)
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            action TEXT NOT NULL,
            ref TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_actions ON user_actions(user_id, action, created_at)"
    )


async def _migrate_v3_user_fields(db: aiosqlite.Connection) -> None:
    """Add target_level column and migrate learning_level semantics.

    learning_level used to store English study levels (e.g. 四级, 雅思).
    It now stores education stage (小学/初中/高中/本科/研究生).
    Incompatible old values are cleared; a new target_level column
    stores the English study goal.
    """
    try:
        await db.execute("ALTER TABLE users ADD COLUMN target_level TEXT")
    except Exception:
        pass  # Column may already exist

    # Clean up learning_level values that are not valid education stages.
    valid_stages = {"小学", "初中", "高中", "本科", "研究生"}
    async with db.execute("SELECT id, learning_level FROM users WHERE learning_level IS NOT NULL") as cur:
        rows = await cur.fetchall()
    for row in rows:
        val = (row["learning_level"] or "").strip()
        if val and val not in valid_stages:
            await db.execute(
                "UPDATE users SET learning_level = NULL WHERE id = ?",
                (row["id"],),
            )
    await db.commit()


async def _migrate_v4_referral_and_tts_cache(db: aiosqlite.Connection) -> None:
    """Add invite_code / referred_by columns to users and create tts_audio_cache.

    invite_code is 8-char uppercase alphanumeric; referred_by points to the
    inviter's users.id. Both nullable. tts_audio_cache stores generic TTS
    output keyed by lowercased text (used for example sentences and base
    forms in the dictionary view).
    """
    try:
        await db.execute("ALTER TABLE users ADD COLUMN invite_code TEXT")
    except Exception:
        pass
    try:
        await db.execute("ALTER TABLE users ADD COLUMN referred_by INTEGER REFERENCES users(id)")
    except Exception:
        pass
    await db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_invite_code "
        "ON users(invite_code) WHERE invite_code IS NOT NULL"
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_users_referred_by ON users(referred_by)"
    )

    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS tts_audio_cache (
            text TEXT PRIMARY KEY,
            audio_data BLOB NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.commit()


async def _migrate_v5_study_tables(db: aiosqlite.Connection) -> None:
    """Layer 5: 背单词功能 (vocabulary memorization with SRS).

    Adds 5 tables:
      - word_books             : admin-managed word books (e.g. 中考, 高考, 四级)
      - word_book_entries      : individual words inside a book (with order)
      - user_study_plans       : a user's plan over a chosen book (days + per-day count)
      - user_study_cards       : per-user SRS state for each word in their plan
      - user_study_sessions    : per-day completion / stats records
    """
    # 1. word_books — global, admin-managed
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS word_books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT,
            cover_emoji TEXT DEFAULT '📘',
            word_count INTEGER DEFAULT 0,
            is_active INTEGER DEFAULT 1,
            sort_order INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_word_books_active ON word_books(is_active, sort_order)")

    # 2. word_book_entries — words inside each book
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS word_book_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id INTEGER NOT NULL REFERENCES word_books(id) ON DELETE CASCADE,
            word TEXT NOT NULL,
            order_index INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (book_id, word)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_word_book_entries_book "
        "ON word_book_entries(book_id, order_index)"
    )

    # 3. user_study_plans — one active plan per user (per book)
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_study_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            book_id INTEGER NOT NULL REFERENCES word_books(id),
            total_days INTEGER NOT NULL,
            words_per_day INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            completed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, book_id)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_plans_user "
        "ON user_study_plans(user_id, is_active)"
    )

    # 4. user_study_cards — per-user, per-word SRS state
    # status:  0=new (not yet learned), 1=learning, 2=review, 3=mastered
    # last_rating: 0=不会, 1=模糊, 2=认识 (most recent)
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_study_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            plan_id INTEGER NOT NULL REFERENCES user_study_plans(id) ON DELETE CASCADE,
            book_id INTEGER NOT NULL REFERENCES word_books(id),
            word TEXT NOT NULL,
            status INTEGER DEFAULT 0,
            ease_factor REAL DEFAULT 2.5,
            interval_days INTEGER DEFAULT 0,
            repetitions INTEGER DEFAULT 0,
            lapses INTEGER DEFAULT 0,
            last_rating INTEGER,
            next_due_date TEXT,
            last_reviewed_at TIMESTAMP,
            scheduled_day INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, plan_id, word)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_cards_due "
        "ON user_study_cards(user_id, next_due_date, status)"
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_cards_plan "
        "ON user_study_cards(plan_id, scheduled_day)"
    )

    # 5. user_study_sessions — daily roll-up of work done
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_study_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            plan_id INTEGER REFERENCES user_study_plans(id) ON DELETE SET NULL,
            session_date TEXT NOT NULL,
            new_count INTEGER DEFAULT 0,
            review_count INTEGER DEFAULT 0,
            known_count INTEGER DEFAULT 0,
            fuzzy_count INTEGER DEFAULT 0,
            unknown_count INTEGER DEFAULT 0,
            duration_seconds INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, session_date)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_sessions_user "
        "ON user_study_sessions(user_id, session_date DESC)"
    )

    await db.commit()


async def _migrate_v6_points_tasks_stats(db: aiosqlite.Connection) -> None:
    """Layer 6: points economy + structured task progress + daily stats.

    Adds:
      - users.points column (idempotent ALTER)
      - point_ledger          : append-only ledger of points changes
      - user_task_progress    : structured per-period task progress
      - user_daily_stats      : per-day aggregated stats per user
    """
    try:
        await db.execute("ALTER TABLE users ADD COLUMN points INTEGER DEFAULT 0")
    except Exception:
        pass

    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS point_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            points INTEGER NOT NULL,
            source TEXT NOT NULL CHECK(source IN ('task','checkin','redeem','admin','referral','easter_egg')),
            ref_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_point_ledger_user "
        "ON point_ledger(user_id, created_at DESC)"
    )

    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_task_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            task_slug TEXT NOT NULL,
            period TEXT NOT NULL DEFAULT 'once',
            progress INTEGER DEFAULT 0,
            target INTEGER NOT NULL,
            claimed INTEGER DEFAULT 0,
            points_granted INTEGER DEFAULT 0,
            completed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, task_slug, period)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_task_progress_user "
        "ON user_task_progress(user_id, period)"
    )

    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_daily_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            stat_date TEXT NOT NULL,
            study_completed INTEGER DEFAULT 0,
            lookup_count INTEGER DEFAULT 0,
            article_generated INTEGER DEFAULT 0,
            article_read INTEGER DEFAULT 0,
            master_count INTEGER DEFAULT 0,
            UNIQUE (user_id, stat_date)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_stats_user "
        "ON user_daily_stats(user_id, stat_date DESC)"
    )

    await db.commit()


async def _migrate_v7_cards_and_tasks(db: aiosqlite.Connection) -> None:
    """Layer 7: PRO card redemptions + per-user task pool assignments.

    Adds:
      - point_ledger.source CHECK constraint extended to include 'card'
        (rebuilt via rename-and-copy idiom since SQLite cannot ALTER CHECK).
      - user_card_redemptions  : per-user, per-period card redemption ledger
      - task_pool_assignments  : 3 chosen slugs per user/pool/period (JSON)
    """
    # 1. Rebuild point_ledger to extend the source CHECK constraint with 'card'.
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='point_ledger'"
    ) as cur:
        exists = await cur.fetchone()
    if exists:
        # Detect whether the current CHECK already mentions 'card'.
        async with db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='point_ledger'"
        ) as cur:
            schema_row = await cur.fetchone()
        schema_sql = (schema_row["sql"] or "") if schema_row else ""
        if "'card'" not in schema_sql:
            await db.execute("ALTER TABLE point_ledger RENAME TO point_ledger_old_v6")
            await db.execute(
                """
                CREATE TABLE point_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    points INTEGER NOT NULL,
                    source TEXT NOT NULL CHECK(source IN ('task','checkin','redeem','admin','referral','easter_egg','card')),
                    ref_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await db.execute(
                "INSERT INTO point_ledger (id, user_id, points, source, ref_id, created_at) "
                "SELECT id, user_id, points, source, ref_id, created_at FROM point_ledger_old_v6"
            )
            await db.execute("DROP TABLE point_ledger_old_v6")
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_point_ledger_user "
                "ON point_ledger(user_id, created_at DESC)"
            )

    # 2. user_card_redemptions
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_card_redemptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            card_slug TEXT NOT NULL,
            period_key TEXT NOT NULL,
            points_spent INTEGER NOT NULL,
            days_granted INTEGER NOT NULL,
            redeemed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, card_slug, period_key),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_card_redemptions_user "
        "ON user_card_redemptions(user_id)"
    )

    # 3. task_pool_assignments
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS task_pool_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            pool TEXT NOT NULL,
            period TEXT NOT NULL,
            slugs TEXT NOT NULL,
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, pool, period)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_task_pool_user "
        "ON task_pool_assignments(user_id, pool, period)"
    )

    await db.commit()


async def _migrate_settings_namespace(db: aiosqlite.Connection) -> None:
    """Move legacy ``llm_*`` / ``tts_*`` keys under the ``admin.`` namespace.

    Idempotent: rows already prefixed with ``admin.`` are skipped, and we only
    move rows when no admin-prefixed twin already exists.
    """
    async with db.execute(
        """
        SELECT key, value FROM settings
        WHERE (key LIKE 'llm_%' OR key LIKE 'tts_%')
          AND key NOT LIKE 'admin.%'
        """
    ) as cur:
        legacy = await cur.fetchall()

    for row in legacy:
        new_key = f"admin.{row['key']}"
        await db.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (new_key, row["value"]),
        )
        # Once safely copied, drop the legacy key so future writes go through
        # the canonical admin namespace only.
        await db.execute("DELETE FROM settings WHERE key = ?", (row["key"],))


async def _bootstrap_admin_and_defaults(db: aiosqlite.Connection) -> None:
    """Seed the default admin and admin.* configuration entries."""
    # Lazy import to avoid circular dependency: services.auth uses passlib.
    from services.auth import hash_password

    admin_username = os.environ.get("DEFAULT_ADMIN_USERNAME", "admin")
    admin_password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "admin123")
    hashed = hash_password(admin_password)
    await db.execute(
        """
        INSERT OR IGNORE INTO admin_users (username, password_hash, must_change_password)
        VALUES (?, ?, 1)
        """,
        (admin_username, hashed),
    )

    defaults = {
        # LLM / TTS
        "admin.llm_api_key": "",
        "admin.llm_base_url": "",
        "admin.llm_model": "",
        "admin.tts_api_key": "",
        "admin.tts_base_url": "",
        "admin.tts_model": "",
        "admin.tts_voice": "Chloe",
        # SMTP / email
        "admin.smtp_host": "",
        "admin.smtp_port": "465",
        "admin.smtp_user": "",
        "admin.smtp_password_enc": "",
        "admin.smtp_from": "",
        "admin.smtp_from_name": "文中背单词",
        "admin.smtp_use_tls": "1",
        # Captcha switch (1 = required, 0 = disabled)
        "admin.captcha_enabled": "1",
        # PRO plan display only — no payment plumbing
        "admin.plan_monthly_price": "9.9",
        "admin.plan_yearly_price": "59.9",
        "admin.plan_lifetime_price": "99.9",
        # Site-wide
        "admin.site_name": "文中背单词",
        "admin.guest_lookup_daily_limit": "30",
    }
    for key, value in defaults.items():
        await db.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )


async def _migrate_v8_value_type_referral_planner(db: aiosqlite.Connection) -> None:
    """Layer 8: activation-code value_type, referral_log, study planner index, daily_quota.

    - activation_codes gains value_type / points columns (default 'days' / 0).
    - referral_log table records 7-day membership referral grants.
    - user_study_plans gains a unique (user_id, plan_date, card_id) index for
      idempotent daily plan auto-fill (note: plan_date / card_id columns are
      added below; pre-existing rows have plan_date=NULL so the unique index
      tolerates them).
    - users.daily_quota controls the per-user new-word target for the planner.
    """
    # 1. activation_codes: value_type + points columns.
    await _ensure_column(db, "activation_codes", "value_type", "VARCHAR(16) NOT NULL DEFAULT 'days'")
    await _ensure_column(db, "activation_codes", "points", "INTEGER NOT NULL DEFAULT 0")

    # 2. referral_log table.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS referral_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inviter_id INTEGER NOT NULL,
            invitee_id INTEGER NOT NULL,
            days_granted INTEGER NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_referral_log_inviter ON referral_log(inviter_id)"
    )

    # 3. users.daily_quota for the auto-fill planner.
    await _ensure_column(db, "users", "daily_quota", "INTEGER DEFAULT 20")

    # 4. user_study_cards.mastered_manual flag — 1 when the user "deleted" the
    # card and we've forced it to status=3 (interval=9999) instead.
    await _ensure_column(db, "user_study_cards", "mastered_manual", "INTEGER NOT NULL DEFAULT 0")

    # 5. user_articles.audio_pending flag — 1 when TTS failed/skipped so the
    # article was saved without audio; clients can surface "audio pending".
    await _ensure_column(db, "user_articles", "audio_pending", "INTEGER DEFAULT 0")

    await db.commit()


async def _migrate_v9_checkin_points(db: aiosqlite.Connection) -> None:
    """Add points_granted column to user_checkins for the new points-based check-in system."""
    await _ensure_column(db, "user_checkins", "points_granted", "INTEGER DEFAULT 0")
    await db.commit()


async def _migrate_v10_theme_preference(db: aiosqlite.Connection) -> None:
    """Add theme_preference column to users for cross-device UI theme persistence.

    Allowed values are 'light' | 'dark' | 'system' (validated at the API layer).
    """
    await _ensure_column(
        db, "users", "theme_preference", "TEXT NOT NULL DEFAULT 'system'"
    )
    await db.commit()


async def _migrate_v11_agent(db: aiosqlite.Connection) -> None:
    """Layer 11: Agent V3 ("文中背单词") schema additions.

    Adds:
      - 7 new tables backing the daily-plan agent pipeline:
          agent_daily_runs, daily_agent_articles, agent_daily_words,
          agent_daily_budget, agent_user_budget, agent_user_circuit,
          user_study_events
      - 3 columns on existing tables:
          users.agent_topic_blacklist (TEXT)
          users.agent_prefer_level    (TEXT)
          user_daily_stats.agent_article_read (INTEGER NOT NULL DEFAULT 0)
      - point_ledger.source CHECK extended to include 'agent' (rebuilt via
        rename-and-copy idiom; SQLite cannot ALTER a CHECK in place).
    """
    # 1. agent_daily_runs — one row per (user, plan_date).
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_daily_runs (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL REFERENCES users(id),
            plan_date       TEXT    NOT NULL,
            status          TEXT    NOT NULL DEFAULT 'queued',
            priority        TEXT    NOT NULL DEFAULT 'cron',
            words_ready_at  TIMESTAMP,
            article_ready_at TIMESTAMP,
            audio_ready_at  TIMESTAMP,
            complete_at     TIMESTAMP,
            article_id      INTEGER,
            llm_model       TEXT,
            llm_tokens      INTEGER NOT NULL DEFAULT 0,
            tts_chars       INTEGER NOT NULL DEFAULT 0,
            degraded        INTEGER NOT NULL DEFAULT 0,
            degrade_reason  TEXT,
            error           TEXT,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, plan_date)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_agent_daily_runs_status "
        "ON agent_daily_runs(status, plan_date)"
    )

    # 2. daily_agent_articles — agent-authored article body, separate from
    # user_articles so /history stays clean.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_agent_articles (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL REFERENCES users(id),
            plan_date       TEXT    NOT NULL,
            title           TEXT    NOT NULL,
            content         TEXT    NOT NULL,
            translation     TEXT    NOT NULL,
            words           TEXT    NOT NULL,
            genre           TEXT    NOT NULL,
            theme           TEXT    NOT NULL,
            word_level      TEXT    NOT NULL,
            tts_voice       TEXT,
            audio_path      TEXT,
            audio_pending   INTEGER NOT NULL DEFAULT 1,
            thumb_up        INTEGER,
            feedback_text   TEXT,
            regenerated_count INTEGER NOT NULL DEFAULT 0,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, plan_date)
        )
        """
    )

    # 3. agent_daily_words — word queue for today.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_daily_words (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL REFERENCES users(id),
            plan_date       TEXT    NOT NULL,
            word            TEXT    NOT NULL,
            source          TEXT    NOT NULL,
            priority        REAL    NOT NULL DEFAULT 0.0,
            picked_reason   TEXT,
            completed_at    TIMESTAMP,
            skipped_at      TIMESTAMP,
            deleted_at      TIMESTAMP,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_agent_daily_words_user_date "
        "ON agent_daily_words(user_id, plan_date)"
    )

    # 4. agent_daily_budget — platform-wide daily gauge.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_daily_budget (
            stat_date    TEXT PRIMARY KEY,
            llm_tokens   INTEGER NOT NULL DEFAULT 0,
            tts_chars    INTEGER NOT NULL DEFAULT 0,
            llm_limit    INTEGER NOT NULL DEFAULT 5000000,
            tts_limit    INTEGER NOT NULL DEFAULT 2000000,
            run_count    INTEGER NOT NULL DEFAULT 0,
            fail_count   INTEGER NOT NULL DEFAULT 0,
            updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # 5. agent_user_budget — per-user daily cap.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_user_budget (
            user_id      INTEGER NOT NULL REFERENCES users(id),
            stat_date    TEXT    NOT NULL,
            llm_tokens   INTEGER NOT NULL DEFAULT 0,
            tts_chars    INTEGER NOT NULL DEFAULT 0,
            run_count    INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id, stat_date)
        )
        """
    )

    # 6. agent_user_circuit — 7-day failure circuit breaker.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_user_circuit (
            user_id          INTEGER PRIMARY KEY REFERENCES users(id),
            fail_count       INTEGER NOT NULL DEFAULT 0,
            last_fail_at     TIMESTAMP,
            last_success_at  TIMESTAMP,
            blocked_until    TIMESTAMP
        )
        """
    )

    # 7. user_study_events — behavior event log feeding EventAggregator,
    # PersonalityProfiler, and ReviewPicker.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_study_events (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL REFERENCES users(id),
            plan_date    TEXT,
            word         TEXT,
            event_type   TEXT    NOT NULL,
            response_ms  INTEGER,
            payload      TEXT,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_study_events_user_date "
        "ON user_study_events(user_id, plan_date)"
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_study_events_user_word "
        "ON user_study_events(user_id, word)"
    )

    # 8. Column additions (idempotent).
    await _ensure_column(db, "users", "agent_topic_blacklist", "TEXT")
    await _ensure_column(db, "users", "agent_prefer_level", "TEXT")
    await _ensure_column(
        db,
        "user_daily_stats",
        "agent_article_read",
        "INTEGER NOT NULL DEFAULT 0",
    )

    # 9. Extend point_ledger.source CHECK to include 'agent' via rename-and-copy.
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='point_ledger'"
    ) as cur:
        exists = await cur.fetchone()
    if exists:
        async with db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='point_ledger'"
        ) as cur:
            schema_row = await cur.fetchone()
        schema_sql = (schema_row["sql"] or "") if schema_row else ""
        if "'agent'" not in schema_sql:
            await db.execute("ALTER TABLE point_ledger RENAME TO point_ledger_old_v10")
            await db.execute(
                """
                CREATE TABLE point_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    points INTEGER NOT NULL,
                    source TEXT NOT NULL CHECK(source IN ('task','checkin','redeem','admin','referral','easter_egg','card','agent')),
                    ref_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await db.execute(
                "INSERT INTO point_ledger (id, user_id, points, source, ref_id, created_at) "
                "SELECT id, user_id, points, source, ref_id, created_at FROM point_ledger_old_v10"
            )
            await db.execute("DROP TABLE point_ledger_old_v10")
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_point_ledger_user "
                "ON point_ledger(user_id, created_at DESC)"
            )

    await db.commit()


async def _migrate_v12_agent_v3(db: aiosqlite.Connection) -> None:
    """Layer 12: Agent V3 gap-fix schema additions.

    Adds:
      - 4 columns on ``agent_daily_runs``:
          cost_credits (INTEGER NOT NULL DEFAULT 0),
          rationale (TEXT), generator_version (TEXT), user_tier (TEXT)
      - 3 columns on ``users``:
          agent_topic_whitelist (TEXT, JSON list),
          agent_topic_temp_blacklist (TEXT, JSON dict {topic: ISO-expires-at}),
          agent_pause_until (TEXT, ISO datetime)
      - 2 new tables:
          lookup_history (per-user phrase lookup roll-up, UNIQUE(user_id, phrase))
          user_study_events_archive (cold storage mirror of user_study_events)
    """
    # 1. agent_daily_runs column additions (idempotent).
    await _ensure_column(
        db, "agent_daily_runs", "cost_credits", "INTEGER NOT NULL DEFAULT 0"
    )
    await _ensure_column(db, "agent_daily_runs", "rationale", "TEXT")
    await _ensure_column(db, "agent_daily_runs", "generator_version", "TEXT")
    await _ensure_column(db, "agent_daily_runs", "user_tier", "TEXT")

    # 2. users column additions (idempotent).
    await _ensure_column(db, "users", "agent_topic_whitelist", "TEXT")
    await _ensure_column(db, "users", "agent_topic_temp_blacklist", "TEXT")
    await _ensure_column(db, "users", "agent_pause_until", "TEXT")

    # 3. lookup_history — per-user phrase lookup roll-up.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS lookup_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            phrase TEXT NOT NULL,
            lookup_count INTEGER NOT NULL DEFAULT 1,
            first_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            source TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            UNIQUE(user_id, phrase)
        )
        """
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lookup_history_user_last "
        "ON lookup_history(user_id, last_at DESC)"
    )

    # 4. user_study_events_archive — cold storage mirror of user_study_events.
    # No foreign keys (cold storage); no indexes initially.
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS user_study_events_archive (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            plan_date TEXT NOT NULL,
            word TEXT,
            event_type TEXT NOT NULL,
            response_ms INTEGER,
            payload TEXT,
            created_at TIMESTAMP NOT NULL,
            archived_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    await db.commit()


async def _migrate_v13_agent_v3_optim(db: aiosqlite.Connection) -> None:
    """Layer 13: Agent V3 optimization additions.

    Adds:
      - 2 columns on ``users`` for cached personality summaries (previously
        added at runtime by ``profiler_personality._ensure_personality_columns``).
      - 4 ``admin.*`` settings rows seeding Phase-3 review-picker weights so
        ops can tune the scoring blend without a deploy.
    """
    # 1. users personality cache columns (idempotent).
    await _ensure_column(db, "users", "agent_personality_summary", "TEXT")
    await _ensure_column(db, "users", "agent_personality_summary_at", "TIMESTAMP")

    # 2. Seed Phase-3 picker weight settings (admin namespace).
    weight_defaults = {
        "admin.agent_phase3_w_lapses": "0.40",
        "admin.agent_phase3_w_overdue": "0.30",
        "admin.agent_phase3_w_rms": "0.20",
        "admin.agent_phase3_w_rating": "0.10",
    }
    for key, value in weight_defaults.items():
        await db.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )

    await db.commit()


@asynccontextmanager
async def get_db():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys = ON")
        yield db
