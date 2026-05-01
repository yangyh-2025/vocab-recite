"""Pydantic schemas for the 文章背词 backend.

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
    purpose: Literal["register", "reset", "delete_account", "rebind"]
    captcha_session: str
    captcha_code: str


class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str
    purpose: Literal["register", "reset", "delete_account", "rebind"]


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
    old_password: str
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
    member_until: Optional[str] = None
    is_member: bool = False
    member_days_left: int = 0
    has_used_trial: bool = False
    has_easter_egg_used: bool = False
    must_change_password: bool = False
    created_at: Optional[str] = None


# ---------------------------------------------------------------------------
# Membership / tasks / checkin / codes
# ---------------------------------------------------------------------------

class MembershipStatus(BaseModel):
    is_member: bool
    member_until: Optional[str]
    days_left: int
    has_used_trial: bool


class TaskItem(BaseModel):
    slug: str
    title: str
    description: str
    days: int
    completed: bool


class TaskListOut(BaseModel):
    tasks: List[TaskItem]
    total_granted_days: int
    cap_reached: bool


class CheckinResponse(BaseModel):
    success: bool
    streak_day: int
    days_granted: int
    message: str
    next_milestone: Optional[int] = None


class RedeemCodeRequest(BaseModel):
    code: str = Field(min_length=4, max_length=64)


class RedeemCodeResponse(BaseModel):
    success: bool
    days_granted: int
    new_member_until: str
    message: str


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
    smtp_from_name: str = "文章背词"
    smtp_use_tls: bool = True


class AdminEmailTest(BaseModel):
    to: EmailStr


# Admin: Captcha
class AdminCaptchaSettings(BaseModel):
    enabled: bool


# Admin: activation codes
class ActivationCodeCreate(BaseModel):
    code: str = Field(min_length=3, max_length=64)
    type: Literal["reusable"] = "reusable"
    days: int = Field(ge=1, le=10000)
    max_uses: Optional[int] = Field(default=None, ge=1)
    description: Optional[str] = None


class ActivationCodeBatchCreate(BaseModel):
    days: int = Field(ge=1, le=10000)
    quantity: int = Field(ge=1, le=10000)
    description: Optional[str] = None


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
