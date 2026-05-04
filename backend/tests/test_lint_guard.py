"""LintGuard rule tests — feed known-bad and known-good drafts."""
from __future__ import annotations

from services.agent.guards import lint
from services.agent.types import ArticleDraft

from .conftest import run_async


def _make_draft(content: str, words=None, level: str = "B1") -> ArticleDraft:
    return ArticleDraft(
        title="Test",
        content=content,
        translation="",
        words=words or [],
        genre="记叙文",
        theme="日常生活",
        word_level=level,
        tts_voice=None,
        llm_tokens=0,
    )


def test_lint_rejects_bad_draft_with_all_four_rules():
    """A single draft engineered to violate all four rules at once."""
    targets = [
        "abandon", "benevolent", "candid", "diligent", "elevate",
        "fortitude", "gracious", "humble", "impartial", "judicious",
    ]
    # Coverage: 0 of 10 → < 80%.
    # ASCII: 大量中文字符 → ascii_ratio collapses → < 95%.
    # Sent-len stddev: huge swing 1-word vs 80+-word sentences.
    # Word count: way too short for n=10 (target ≈ 300, band [240..360]).
    bad = (
        "Hi。"
        "今天我决定写一段非常奇怪的中文混合英文段落，用来欺骗 LintGuard。"
        "It rained! "
        + ("Then " * 80)
        + "stop."
    )
    draft = _make_draft(bad, words=targets, level="B1")
    report = run_async(lint.check(draft, targets))
    assert report.ok is False, "draft should fail overall"
    rules_hit = {issue.rule for issue in report.issues}
    assert "coverage" in rules_hit
    assert "ascii" in rules_hit
    assert "sent_len_stddev" in rules_hit
    assert "word_count" in rules_hit


def test_lint_accepts_clean_draft():
    """A draft that satisfies all four rules → ok=True."""
    targets = ["careful", "morning", "garden", "water"]
    sentences = [
        "Every morning I tend the small garden by my house with great care.",
        "The careful watering keeps the green leaves bright and alive.",
        "I water each plant with a steady hand and a slow and quiet step.",
        "My grandfather taught me to be careful around the fragile young roots.",
        "Birds gather in the garden when the morning sun warms the earth.",
        "I keep a list of jobs and water the herbs first thing each day.",
        "The morning air is cool and the garden smells of damp soil.",
        "When the sun climbs higher I rest and watch the plants drink the water.",
        "A careful plan helps the small garden grow tall through every season.",
        "I water the garden again at dusk and the careful work is done.",
    ]
    body = " ".join(sentences)
    draft = _make_draft(body, words=targets, level="B1")
    report = run_async(lint.check(draft, targets))
    assert report.ok is True, (
        f"clean draft should pass; got issues={[i.rule for i in report.issues]} "
        f"coverage={report.coverage_ratio} ascii={report.ascii_ratio} "
        f"stddev={report.sent_len_stddev} wc={report.word_count}"
    )
    assert report.coverage_ratio is not None and report.coverage_ratio >= 0.80
    assert report.ascii_ratio is not None and report.ascii_ratio >= 0.95
