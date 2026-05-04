"""Agent pipeline package.

Sub-modules:
    types               — shared dataclasses (AgentJob, ProfileSnapshot, …)
    registry            — AgentJobRegistry: priority queues + dispatcher
    orchestrator        — pipeline driver, called by registry per job
    scheduler           — 00:30 cron + 03:30 retry + 04:00 atomic switch
    events_aggregator   — sub-agent: derive ProfileSnapshot from events
    picker_review       — sub-agent: pick review words
    promoter_newword    — sub-agent: pick new words
    profiler_personality — sub-agent: weekly LLM personality summary
    author_article      — sub-agent: LLM article writer + rewriter
    warmer_tts          — sub-agent: TTS warm-up
    guards.budget       — BudgetGuard
    guards.lint         — LintGuard
"""
