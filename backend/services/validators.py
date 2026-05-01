"""Email-domain and mobile-phone-prefix whitelists used at registration.

Centralised so the same lists govern both ``/api/auth/send-code`` and
``/api/auth/register``.  ``edu.cn`` is treated as a wildcard suffix to cover
every Chinese university (``student@pku.edu.cn`` etc.).
"""

from __future__ import annotations

from typing import Optional


# ---------------------------------------------------------------------------
# Email domain whitelist
# ---------------------------------------------------------------------------

# Exact-match domains (lower-case).  ``edu.cn`` is matched as a suffix below.
_EMAIL_DOMAINS_EXACT: frozenset[str] = frozenset({
    # 腾讯
    "qq.com", "vip.qq.com", "foxmail.com", "qq.vip.com", "exmail.qq.com",
    # 网易
    "163.com", "126.com", "yeah.net", "188.com", "163biz.com",
    # 运营商
    "139.com", "189.cn", "wo.com.cn",
    # 新浪/搜狐
    "sina.com.cn", "sina.cn", "sohu.com",
    # 微软
    "outlook.com", "live.com", "live.cn", "hotmail.com",
    # 阿里
    "aliyun.com", "dingtalk.com",
    # 老牌
    "263.net", "tom.com", "21cn.com", "etang.com", "sogou.com",
    # 其他常见
    "yahoo.com.cn", "icloud.com",
})

# Suffix-match: any address ending in ``@*.edu.cn`` (or ``@edu.cn`` itself).
_EMAIL_DOMAIN_SUFFIXES: tuple[str, ...] = (
    ".edu.cn",
)


def _extract_domain(email: str) -> Optional[str]:
    if not email or "@" not in email:
        return None
    return email.rsplit("@", 1)[-1].strip().lower()


def is_email_domain_allowed(email: str) -> bool:
    domain = _extract_domain(email)
    if not domain:
        return False
    if domain in _EMAIL_DOMAINS_EXACT:
        return True
    if domain == "edu.cn":
        return True
    return any(domain.endswith(suffix) for suffix in _EMAIL_DOMAIN_SUFFIXES)


# ---------------------------------------------------------------------------
# Mobile phone prefix whitelist (mainland China, 11-digit numbers)
# ---------------------------------------------------------------------------

_PHONE_PREFIXES: frozenset[str] = frozenset({
    # 移动
    "134", "135", "136", "137", "138", "139",
    "150", "151", "152", "157", "158", "159",
    "178",
    "182", "183", "184", "187", "188",
    "195", "197", "198",
    # 联通
    "130", "131", "132",
    "155", "156",
    "166",
    "175", "176",
    "185", "186",
    "196",
    # 电信
    "133",
    "153",
    "173", "177",
    "180", "181", "189",
    "190", "191", "193", "199",
    # 广电
    "192",
})


def is_phone_prefix_allowed(phone: str) -> bool:
    """Strict mainland-China mobile validation: 11 digits, whitelisted prefix."""
    if not phone:
        return False
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) != 11:
        return False
    return digits[:3] in _PHONE_PREFIXES


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    """Strip non-digit characters; return None if blank."""
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits or None
