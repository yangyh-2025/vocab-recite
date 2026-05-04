"""LintGuard — sanity-check an :class:`ArticleDraft` against hard quality rules.

Rules:

* ``coverage``        — ≥ 80% of target words appear in the body.
* ``ascii``           — ≥ 95% of body characters are ASCII.
* ``sent_len_stddev`` — sentence-length stddev within bounds for the level.
* ``word_count``      — total word count within ±20% of a heuristic target
                        (≈ 30 words per target word, floored at 50).

Each violated rule appears in :class:`LintReport.issues` with severity
``error`` (must rewrite). Returns ``ok=True`` only when every rule passes.
"""

from __future__ import annotations

import logging
import re
import statistics
from typing import Optional

from services.agent.types import ArticleDraft, LintIssue, LintReport

logger = logging.getLogger(__name__)

# Sentence-length stddev ceilings per level.
_SENT_LEN_STDDEV_BOUNDS: dict[str, float] = {
    "A1": 6.0,
    "A2": 8.0,
    "B1": 12.0,
    "B2": 16.0,
    "C1": 20.0,
    "C2": 20.0,
    # Localised level labels also accepted (mapped via author_article._LEVEL_MAP):
    "小学": 8.0,
    "初中": 12.0,
    "高中": 16.0,
    "四级": 16.0,
    "六级": 20.0,
    "考研": 20.0,
    "专四": 20.0,
    "专八": 20.0,
    "雅思": 20.0,
    "托福": 20.0,
}
_DEFAULT_STDDEV_BOUND = 20.0

_COVERAGE_MIN = 0.80
_ASCII_MIN = 0.95
_WORD_COUNT_TOLERANCE = 0.20
_WORD_COUNT_PER_TARGET = 30
_WORD_COUNT_FLOOR = 50

_SENTENCE_SPLIT_RE = re.compile(r"[.!?。！？]+")
_TOKEN_RE = re.compile(r"\b[A-Za-z]+(?:'[A-Za-z]+)?\b")


def _split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_SPLIT_RE.split(text or "")
    return [p.strip() for p in parts if p and p.strip()]


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text or "")


def _ascii_ratio(text: str) -> float:
    if not text:
        return 1.0
    ascii_count = sum(1 for ch in text if ord(ch) < 128)
    return ascii_count / len(text)


def _coverage_ratio(content: str, target_words: list[str]) -> float:
    if not target_words:
        return 1.0
    body = (content or "").lower()
    seen = 0
    distinct: set[str] = set()
    for w in target_words:
        wl = (w or "").lower().strip()
        if not wl or wl in distinct:
            continue
        distinct.add(wl)
        if wl in body:
            seen += 1
    if not distinct:
        return 1.0
    return seen / len(distinct)


def _sent_len_stddev(content: str) -> Optional[float]:
    sentences = _split_sentences(content)
    if len(sentences) < 2:
        return 0.0
    lens = [len(_tokenize(s)) for s in sentences]
    if len(lens) < 2:
        return 0.0
    try:
        return float(statistics.pstdev(lens))
    except statistics.StatisticsError:
        return 0.0


def _stddev_bound_for(level: str) -> float:
    if not level:
        return _DEFAULT_STDDEV_BOUND
    return _SENT_LEN_STDDEV_BOUNDS.get(level, _SENT_LEN_STDDEV_BOUNDS.get(level.upper(), _DEFAULT_STDDEV_BOUND))


def _word_count(content: str) -> int:
    return len(_tokenize(content))


def _expected_word_count(target_words: list[str]) -> int:
    n = max(0, len(target_words))
    return max(_WORD_COUNT_FLOOR, n * _WORD_COUNT_PER_TARGET)


async def check(draft: ArticleDraft, target_words: list[str]) -> LintReport:
    """Return a populated :class:`LintReport` for ``draft``."""
    content = draft.content or ""
    issues: list[LintIssue] = []

    # 1. Coverage.
    coverage = _coverage_ratio(content, target_words or [])
    if coverage < _COVERAGE_MIN:
        issues.append(
            LintIssue(
                rule="coverage",
                severity="error",
                message=(
                    f"only {coverage*100:.1f}% of target words present "
                    f"(need ≥ {_COVERAGE_MIN*100:.0f}%)"
                ),
                actual=round(coverage, 4),
                expected=_COVERAGE_MIN,
            )
        )

    # 2. ASCII ratio.
    ascii_ratio = _ascii_ratio(content)
    if ascii_ratio < _ASCII_MIN:
        issues.append(
            LintIssue(
                rule="ascii",
                severity="error",
                message=(
                    f"ascii ratio {ascii_ratio*100:.1f}% — body should be "
                    f"English ({_ASCII_MIN*100:.0f}%+ ASCII)"
                ),
                actual=round(ascii_ratio, 4),
                expected=_ASCII_MIN,
            )
        )

    # 3. Sentence length stddev.
    bound = _stddev_bound_for(draft.word_level)
    stddev = _sent_len_stddev(content) or 0.0
    if stddev > bound:
        issues.append(
            LintIssue(
                rule="sent_len_stddev",
                severity="error",
                message=(
                    f"sentence-length stddev {stddev:.2f} exceeds "
                    f"{bound:.0f} for level {draft.word_level}"
                ),
                actual=round(stddev, 2),
                expected=bound,
            )
        )

    # 4. Word count band.
    actual_wc = _word_count(content)
    expected_wc = _expected_word_count(target_words or [])
    low = int(expected_wc * (1 - _WORD_COUNT_TOLERANCE))
    high = int(expected_wc * (1 + _WORD_COUNT_TOLERANCE))
    if actual_wc < low or actual_wc > high:
        severity = "error"
        if abs(actual_wc - expected_wc) <= int(expected_wc * 0.30):
            # Borderline misses are warnings unless other rules also failed.
            severity = "warn"
        issues.append(
            LintIssue(
                rule="word_count",
                severity=severity,
                message=(
                    f"word count {actual_wc} outside [{low}, {high}] "
                    f"(target ≈ {expected_wc})"
                ),
                actual=float(actual_wc),
                expected=float(expected_wc),
            )
        )

    has_error = any(it.severity == "error" for it in issues)
    return LintReport(
        ok=not has_error,
        issues=issues,
        coverage_ratio=round(coverage, 4),
        ascii_ratio=round(ascii_ratio, 4),
        sent_len_stddev=round(stddev, 2),
        word_count=actual_wc,
    )


__all__ = ["check"]
