"""Pydantic schemas for the 文中背单词 backend.

Grouped by domain:
    Words / Articles (legacy + user-scoped)
    Lookup / TTS
    Settings (admin namespace)
    Auth & registration / verification / captcha
    Profile
    Membership / tasks / checkin / activation codes
    Admin (login, dashboard, configs, code management, user management)
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------

class WordCreate(BaseModel):
    words: List[str]


class WordOut(BaseModel):
    id: int
    word: str
    gen_count: int
    created_at: str


class WordImportResponse(BaseModel):
    added: int
    skipped: int
    words: List[str]


class WordBatchDelete(BaseModel):
    word_ids: List[int]


# ---------------------------------------------------------------------------
# Articles
# ---------------------------------------------------------------------------

class ArticleConfig(BaseModel):
    word_ids: List[int]
    word_count: Optional[int] = None
    genre: str
    theme: str
    word_level: str


class ArticleOut(BaseModel):
    id: int
    title: str
    content: str
    translation: str
    word_ids: str
    word_level: str
    genre: str
    theme: str
    word_count: int
    tts_voice: Optional[str]
    audio_pending: bool = False
    created_at: str


# ---------------------------------------------------------------------------
# Lookup / cache preload
# ---------------------------------------------------------------------------

class LookupRequest(BaseModel):
    phrase: str


class CachePreloadRequest(BaseModel):
    words: list[str]


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

class SettingsUpdate(BaseModel):
    key: str
    value: str


class SettingsOut(BaseModel):
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    tts_api_key: str = ""
    tts_base_url: str = ""
    tts_model: str = ""
    tts_voice: str = "Chloe"


# ---------------------------------------------------------------------------
# Auth & registration
# ---------------------------------------------------------------------------

class CaptchaResponse(BaseModel):
    session_id: str
    image_base64: str  # data URI ready to be put in <img src=...>


class SendCodeRequest(BaseModel):
    email: EmailStr
    purpose: Literal["register", "reset", "delete_account", "rebind", "change_password"]
    captcha_session: str
    captcha_code: str


class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str
    purpose: Literal["register", "reset", "delete_account", "rebind", "change_password"]


class RegisterRequest(BaseModel):
    username: Optional[str] = Field(default=None, min_length=3, max_length=20)
    email: EmailStr
    phone: str = Field(min_length=11, max_length=20)
    password: str = Field(min_length=6, max_length=128)
    code: str = Field(min_length=4, max_length=10)
    captcha_session: str
    captcha_code: str
    agree_terms: bool
    school: Optional[str] = None
    grade: Optional[str] = None
    learning_level: Optional[str] = None
    invite_code: Optional[str] = Field(default=None, min_length=4, max_length=16)

    @field_validator("agree_terms")
    @classmethod
    def _must_agree(cls, v: bool) -> bool:
        if not v:
            raise ValueError("必须同意《用户协议》和《隐私政策》")
        return v

    @field_validator("username")
    @classmethod
    def _check_username(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        if any(ch.isspace() for ch in v):
            raise ValueError("用户名不能包含空格")
        return v


class LoginRequest(BaseModel):
    """Identifier may be username, email, or phone."""
    identifier: str = Field(min_length=1)
    password: str = Field(min_length=1)
    captcha_session: Optional[str] = None
    captcha_code: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserSelf"


class ChangePasswordRequest(BaseModel):
    email: EmailStr
    phone: str = Field(min_length=11, max_length=20)
    captcha_session: str
    captcha_code: str
    code: str = Field(min_length=4, max_length=10)
    new_password: str = Field(min_length=6, max_length=128)


class RecoverPasswordRequest(BaseModel):
    email: EmailStr
    phone: str = Field(min_length=11, max_length=20)
    captcha_session: str
    captcha_code: str
    code: str = Field(min_length=4, max_length=10)
    new_password: str = Field(min_length=6, max_length=128)


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str
    new_password: str = Field(min_length=6, max_length=128)


class DeleteAccountRequest(BaseModel):
    email: EmailStr
    phone: str
    code: str


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

class ProfileUpdate(BaseModel):
    username: Optional[str] = Field(default=None, min_length=3, max_length=20)
    avatar: Optional[str] = Field(default=None, max_length=8)  # emoji
    school: Optional[str] = Field(default=None, max_length=64)
    grade: Optional[str] = Field(default=None, max_length=32)
    learning_level: Optional[str] = Field(default=None, max_length=32)
    target_level: Optional[str] = Field(default=None, max_length=32)
    theme_preference: Optional[Literal["light", "dark", "system"]] = None
    agent_prefer_level: Optional[str] = Field(default=None, max_length=16)
    # JSON-encoded list[str]; ``None`` clears the blacklist.
    agent_topic_blacklist: Optional[str] = Field(default=None, max_length=1024)
    # JSON-encoded list[str]; ``None`` clears the whitelist.
    agent_topic_whitelist: Optional[str] = Field(default=None, max_length=1024)
    # ISO 8601 datetime string; ``None`` clears the pause.
    agent_pause_until: Optional[str] = Field(default=None)


class UserSelf(BaseModel):
    id: int
    username: str
    email: str
    phone: Optional[str] = None
    avatar: Optional[str] = "🐱"
    school: Optional[str] = None
    grade: Optional[str] = None
    learning_level: Optional[str] = None
    target_level: Optional[str] = None
    theme_preference: str = "system"
    member_until: Optional[str] = None
    is_member: bool = False
    member_days_left: int = 0
    has_used_trial: bool = False
    has_easter_egg_used: bool = False
    points: int = 0
    must_change_password: bool = False
    created_at: Optional[str] = None
    agent_prefer_level: Optional[str] = None
    agent_topic_blacklist: Optional[str] = None
    agent_topic_whitelist: Optional[str] = None
    agent_topic_temp_blacklist: Optional[str] = None
    agent_pause_until: Optional[str] = None


# ---------------------------------------------------------------------------
# Membership / tasks / checkin / codes
# ---------------------------------------------------------------------------

class MembershipStatus(BaseModel):
    is_member: bool
    member_until: Optional[str]
    days_left: int
    has_used_trial: bool


class RedeemPointsRequest(BaseModel):
    days: int = Field(ge=1, le=365)


class RedeemPointsResponse(BaseModel):
    success: bool
    days_granted: int
    points_spent: int
    new_member_until: str
    points_balance: int
    message: str


class TaskItem(BaseModel):
    slug: str
    title: str
    description: str
    points: int
    category: Literal["newbie", "daily", "weekly"]
    progress: int = 0
    target: int = 1
    claimed: bool = False
    period: str = "once"


class TaskListOut(BaseModel):
    points_balance: int
    newbie_tasks: List[TaskItem] = []
    daily_tasks: List[TaskItem] = []
    weekly_tasks: List[TaskItem] = []
    daily_period: str = ""
    weekly_period: str = ""


class CalendarDayItem(BaseModel):
    date: str
    checked: bool
    points_granted: int = 0
    is_streak_bonus: bool = False
    is_today: bool = False
    is_future: bool = False


class CheckinCalendarOut(BaseModel):
    month: str
    today: str
    days: List[CalendarDayItem]
    current_streak: int = 0
    checked_in_today: bool = False
    today_reward_points: int = 0
    next_streak_bonus: Optional[int] = None
    days_to_next_bonus: Optional[int] = None


class CheckinResponse(BaseModel):
    success: bool
    streak_day: int
    points_granted: int
    message: str
    next_streak_bonus: Optional[int] = None


class RedeemCodeRequest(BaseModel):
    code: str = Field(min_length=4, max_length=64)


class RedeemCodeResponse(BaseModel):
    success: bool
    days_granted: int = 0
    new_member_until: Optional[str] = None
    message: str
    value_type: str = "days"
    days: int = 0
    points: int = 0
    points_balance: Optional[int] = None


class RedeemCodePreviewResponse(BaseModel):
    value_type: str
    days: int
    points: int
    description: Optional[str] = None
    valid: bool
    reason: Optional[str] = None


class RedemptionHistoryItem(BaseModel):
    code: str
    value_type: str  # 'days' or 'points'
    value: int
    description: Optional[str] = None
    redeemed_at: str


class RedemptionHistoryOut(BaseModel):
    redemptions: List[RedemptionHistoryItem]


class PlanInfo(BaseModel):
    monthly_price: float
    yearly_price: float
    lifetime_price: float


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

class AdminLoginRequest(BaseModel):
    username: str
    password: str


class AdminLoginResponse(BaseModel):
    success: bool
    must_change_password: bool


class AdminProfile(BaseModel):
    id: int
    username: str
    must_change_password: bool


class AdminChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


# Admin: LLM / TTS settings (the existing keys, namespaced under admin.*)
class AdminLLMSettings(BaseModel):
    llm_api_key: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: Optional[str] = None
    tts_api_key: Optional[str] = None
    tts_base_url: Optional[str] = None
    tts_model: Optional[str] = None
    tts_voice: Optional[str] = None


# Admin: SMTP / email
class AdminEmailSettings(BaseModel):
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None  # plain text on input; encrypted at rest
    smtp_from: Optional[str] = None
    smtp_from_name: Optional[str] = None
    smtp_use_tls: Optional[bool] = None


class AdminEmailSettingsView(BaseModel):
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password_set: bool = False
    smtp_from: str = ""
    smtp_from_name: str = "文中背单词"
    smtp_use_tls: bool = True


class AdminEmailTest(BaseModel):
    to: EmailStr


class AdminMarketingEmailRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    html_body: str = Field(min_length=1)
    text_body: Optional[str] = None
    target: Literal["all", "members", "non_members"] = "all"
    throttle_ms: int = Field(default=200, ge=0, le=5000)


class AdminMarketingPreviewResponse(BaseModel):
    total_recipients: int
    target: str


class AdminMarketingEmailResponse(BaseModel):
    total_recipients: int
    sent: int
    failed: int
    skipped: int
    failed_emails: List[str] = []
    duration_seconds: float


# Admin: Captcha
class AdminCaptchaSettings(BaseModel):
    enabled: bool


# Admin: activation codes
class ActivationCodeCreate(BaseModel):
    code: str = Field(min_length=3, max_length=64)
    type: Literal["reusable"] = "reusable"
    days: int = Field(ge=0, le=10000, default=0)
    max_uses: Optional[int] = Field(default=None, ge=1)
    description: Optional[str] = None
    value_type: Literal["days", "points"] = "days"
    points: int = Field(ge=0, le=1000000, default=0)


class ActivationCodeBatchCreate(BaseModel):
    days: int = Field(ge=0, le=10000, default=0)
    quantity: int = Field(ge=1, le=10000)
    description: Optional[str] = None
    value_type: Literal["days", "points"] = "days"
    points: int = Field(ge=0, le=1000000, default=0)


class ActivationCodeBatchOut(BaseModel):
    batch_id: str
    codes: List[str]


class ActivationCodeOut(BaseModel):
    id: int
    code: str
    type: str
    days: int
    max_uses: Optional[int]
    current_uses: int
    active: bool
    batch_id: Optional[str]
    description: Optional[str]
    created_at: str
    created_by: Optional[str]
    value_type: str = "days"
    points: int = 0


class ActivationCodeUpdate(BaseModel):
    active: Optional[bool] = None
    max_uses: Optional[int] = Field(default=None, ge=1)
    description: Optional[str] = None


# Admin: user management
class AdminUserOut(BaseModel):
    id: int
    username: str
    email: str
    phone: Optional[str]
    member_until: Optional[str]
    is_member: bool
    member_days_left: int
    deleted_at: Optional[str]
    created_at: str


class GrantDaysRequest(BaseModel):
    user_id: int
    days: int = Field(ge=1, le=10000)
    note: Optional[str] = None


class AdminResetUserPasswordRequest(BaseModel):
    user_id: int
    new_password: str = Field(min_length=6, max_length=128)


class AdminBanRequest(BaseModel):
    user_id: int


# Admin: dashboard
class DashboardMetrics(BaseModel):
    users_total: int
    users_today: int
    members_active: int
    members_today: int
    dau: int
    wau: int
    mau: int
    lookups_today: int
    articles_today: int
    redemptions_today: int
    redemptions_total: int
    code_active_total: int


# Resolve forward references
TokenResponse.model_rebuild()


# ---------------------------------------------------------------------------
# Word books / SRS (Layer 5: 背单词功能)
# ---------------------------------------------------------------------------

class WordBookCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: Optional[str] = Field(default=None, max_length=255)
    cover_emoji: Optional[str] = Field(default="📘", max_length=8)
    sort_order: int = Field(default=0)


class WordBookUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    description: Optional[str] = Field(default=None, max_length=255)
    cover_emoji: Optional[str] = Field(default=None, max_length=8)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class WordBookOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    cover_emoji: str = "📘"
    word_count: int = 0
    is_active: bool = True
    sort_order: int = 0
    created_at: str
    updated_at: Optional[str] = None


class WordBookEntryOut(BaseModel):
    id: int
    word: str
    order_index: int


class WordBookEntriesAdd(BaseModel):
    words: List[str]


class WordBookEntriesAddResult(BaseModel):
    added: int
    skipped: int
    total: int


class StudyPlanCreate(BaseModel):
    book_id: int
    total_days: int = Field(default=100, ge=1, le=3650)
    words_per_day: int = Field(default=20, ge=20, le=500)


class StudyPlanUpdate(BaseModel):
    total_days: int = Field(ge=1, le=3650)
    words_per_day: int = Field(ge=20, le=500)


class StudyPlanOut(BaseModel):
    id: int
    user_id: int
    book_id: int
    book_name: str
    total_days: int
    words_per_day: int
    start_date: str
    is_active: bool
    completed_at: Optional[str] = None
    created_at: str


class StudyCardOut(BaseModel):
    """A single word card returned to the client during a session."""
    id: int
    word: str
    status: int
    ease_factor: float
    interval_days: int
    repetitions: int
    last_rating: Optional[int] = None
    next_due_date: Optional[str] = None
    is_new: bool = False  # convenience: status == 0


class StudyQueueOut(BaseModel):
    """Today's queue: review-due cards first, then today's new cards."""
    plan: Optional[StudyPlanOut] = None
    review_cards: List[StudyCardOut] = []
    new_cards: List[StudyCardOut] = []
    completed_today: int = 0
    target_today: int = 0


class CardBatchOp(BaseModel):
    word_ids: List[int]


class ReviewSubmitRequest(BaseModel):
    card_id: int
    rating: int = Field(ge=0, le=2)  # 0=不会, 1=模糊, 2=认识
    duration_seconds: Optional[int] = Field(default=None, ge=0, le=3600)
    response_ms: Optional[int] = Field(default=None, ge=0, le=600000)


class ReviewSubmitResponse(BaseModel):
    card_id: int
    next_due_date: str
    interval_days: int
    repetitions: int
    status: int


class StudyStatsOut(BaseModel):
    total_words: int = 0
    new_words: int = 0
    learning_words: int = 0
    review_words: int = 0
    mastered_words: int = 0
    studied_today: int = 0
    target_today: int = 0
    streak_days: int = 0
    total_sessions: int = 0
    total_minutes: int = 0


class StudyProgressOut(BaseModel):
    plan: Optional[StudyPlanOut] = None
    stats: StudyStatsOut
    recent_sessions: List["StudySessionOut"] = []


class StudySessionOut(BaseModel):
    session_date: str
    new_count: int
    review_count: int
    known_count: int
    fuzzy_count: int
    unknown_count: int
    duration_seconds: int


StudyProgressOut.model_rebuild()


# ---------------------------------------------------------------------------
# Points center / cards
# ---------------------------------------------------------------------------

class PointLedgerItem(BaseModel):
    id: int
    delta: int
    source: str
    ref_id: Optional[str] = None
    description: Optional[str] = None
    balance_after: int
    created_at: str


class CardInfo(BaseModel):
    slug: str
    title: str
    days: int
    points: int
    description: str
    limit: str
    redeemed_today: bool = False
    redeemed_lifetime: bool = False


class CardRedeemResult(BaseModel):
    success: bool
    new_balance: int
    new_member_until: Optional[str] = None
    message: str
