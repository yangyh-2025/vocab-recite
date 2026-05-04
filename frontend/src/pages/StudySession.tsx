import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Modal, Popconfirm, Skeleton, Spin, message } from 'antd'
import { ArrowLeftOutlined, CloseOutlined, SoundOutlined } from '@ant-design/icons'
import FlipCard from '../components/FlipCard'
import WordDetailCard from '../components/WordDetailCard'
import { lookupApi, studyApi, todayApi } from '../services/api'
import {
  playWordAudio as cachedPlayWordAudio,
  playTextAudio as cachedPlayTextAudio,
} from '../services/audioCache'
import { useAuth } from '../contexts/AuthContext'
import type { LookupResult, StudyCard, StudyQueue } from '../types'

// ---------------------------------------------------------------------------
// Counter persistence (per user, per day)
// ---------------------------------------------------------------------------

interface CardCounter {
  knowStreak: number
  needed: 3 | 4 | 5
  mastered: boolean
}

type CounterMap = Record<string, CardCounter>

function todayKey(): string {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function counterStorageKey(userId: string | number, dateStr: string): string {
  return `study_counter:${userId}:${dateStr}`
}

function pruneStaleCounterKeys(userId: string | number, keep: string) {
  try {
    const prefix = `study_counter:${userId}:`
    const keepKey = counterStorageKey(userId, keep)
    const toRemove: string[] = []
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i)
      if (k && k.startsWith(prefix) && k !== keepKey) {
        toRemove.push(k)
      }
    }
    toRemove.forEach((k) => localStorage.removeItem(k))
  } catch {
    /* ignore */
  }
}

function loadCounter(userId: string | number): CounterMap {
  const key = counterStorageKey(userId, todayKey())
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed === 'object') return parsed as CounterMap
    return {}
  } catch {
    try {
      localStorage.removeItem(key)
    } catch {
      /* ignore */
    }
    return {}
  }
}

function saveCounter(userId: string | number, data: CounterMap) {
  try {
    localStorage.setItem(counterStorageKey(userId, todayKey()), JSON.stringify(data))
  } catch {
    /* ignore */
  }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function playAudio(word: string) {
  if (!word) return
  void cachedPlayWordAudio(word)
}

function playTextAudio(text: string) {
  void cachedPlayTextAudio(text)
}

// ---------------------------------------------------------------------------
// StudySession
// ---------------------------------------------------------------------------

type LastRating = 'know' | 'fuzzy' | 'unknown' | null

export default function StudySession() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const userKey = user?.id != null ? String(user.id) : 'guest'

  const [queue, setQueue] = useState<StudyQueue | null>(null)
  const [pool, setPool] = useState<StudyCard[]>([])
  const [currentCard, setCurrentCard] = useState<StudyCard | null>(null)
  const [flipped, setFlipped] = useState(false)
  const [lastRating, setLastRating] = useState<LastRating>(null)
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [lookupLoading, setLookupLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [loading, setLoading] = useState(true)
  const [counter, setCounter] = useState<CounterMap>({})
  const [totalToday, setTotalToday] = useState(0)
  const [doneToday, setDoneToday] = useState(0)

  // Card slide animation state
  const [slidePhase, setSlidePhase] = useState<'idle' | 'exit'>('idle')
  const isTransitioning = slidePhase !== 'idle'
  const hasAnimatedRef = useRef(false)

  const cardStartRef = useRef<number>(Date.now())
  const lookupCacheRef = useRef<Map<string, LookupResult>>(new Map())
  const lastCardIdRef = useRef<number | null>(null)
  const flippedEventRef = useRef<Set<number>>(new Set())

  // Fire-and-forget event emitter for v3 agent (flip/skip/delete).
  // Backend silently ignores events for users without an active today run,
  // so we don't need to gate by source.
  const emitTodayEvent = useCallback(
    (word: string, eventType: 'flip' | 'skip' | 'delete') => {
      if (!word) return
      const responseMs = Math.max(0, Date.now() - cardStartRef.current)
      void todayApi
        .event({ word, event_type: eventType, response_ms: responseMs })
        .catch(() => {
          /* silent — must not block UI */
        })
    },
    [],
  )

  // Touch gesture refs
  const touchStartRef = useRef<{ x: number; y: number; time: number } | null>(null)
  const flipCardWrapRef = useRef<HTMLDivElement | null>(null)

  // -------------------------------------------------------------------------
  // Counter persistence
  // -------------------------------------------------------------------------

  useEffect(() => {
    pruneStaleCounterKeys(userKey, todayKey())
    setCounter(loadCounter(userKey))
  }, [userKey])

  // -------------------------------------------------------------------------
  // Pool management
  // -------------------------------------------------------------------------

  const pickNextCard = useCallback(
    (currentPool: StudyCard[], currentCounter: CounterMap, excludeId: number | null) => {
      const candidates = currentPool.filter((c) => !currentCounter[c.id]?.mastered)
      if (candidates.length === 0) return null
      let pickFrom = candidates
      if (excludeId != null && candidates.length > 1) {
        pickFrom = candidates.filter((c) => c.id !== excludeId)
        if (pickFrom.length === 0) pickFrom = candidates
      }
      const idx = Math.floor(Math.random() * pickFrom.length)
      return pickFrom[idx]
    },
    [],
  )

  const fetchLookup = useCallback(async (word: string) => {
    if (!word) return
    const cached = lookupCacheRef.current.get(word)
    if (cached) {
      setLookupResult(cached)
      return
    }
    setLookupLoading(true)
    setLookupResult(null)
    try {
      const res = await lookupApi.lookup(word)
      lookupCacheRef.current.set(word, res.data)
      setLookupResult(res.data)
    } catch (err) {
      console.error('lookup failed', err)
    } finally {
      setLookupLoading(false)
    }
  }, [])

  const presentCard = useCallback(
    (card: StudyCard | null) => {
      setCurrentCard(card)
      setFlipped(false)
      setLastRating(null)
      cardStartRef.current = Date.now()
      if (card) {
        lastCardIdRef.current = card.id
        const cached = lookupCacheRef.current.get(card.word)
        setLookupResult(cached ?? null)
        if (!cached) {
          void fetchLookup(card.word)
        }
        playAudio(card.word)
      } else {
        setLookupResult(null)
      }
    },
    [fetchLookup],
  )

  // Emit `flip` event once per card-id per session (when going front -> back).
  const handleFlipEvent = useCallback(
    (card: StudyCard | null) => {
      if (!card) return
      if (flippedEventRef.current.has(card.id)) return
      flippedEventRef.current.add(card.id)
      emitTodayEvent(card.word, 'flip')
    },
    [emitTodayEvent],
  )

  const advance = useCallback(
    (nextPool: StudyCard[], nextCounter: CounterMap) => {
      const next = pickNextCard(nextPool, nextCounter, lastCardIdRef.current)
      presentCard(next)
    },
    [pickNextCard, presentCard],
  )

  const animatedAdvance = useCallback(
    (nextPool: StudyCard[], nextCounter: CounterMap) => {
      hasAnimatedRef.current = true
      setSlidePhase('exit')
      setTimeout(() => {
        advance(nextPool, nextCounter)
        setSlidePhase('idle')
      }, 250)
    },
    [advance],
  )

  const loadQueue = useCallback(async () => {
    setLoading(true)
    try {
      const res = await studyApi.getQueue()
      const q: StudyQueue = res.data
      setQueue(q)
      const allCards = [...q.review_cards, ...q.new_cards]
      setPool(allCards)
      setTotalToday(allCards.length + (q.completed_today || 0))
      setDoneToday(q.completed_today || 0)
      const fresh = loadCounter(userKey)
      setCounter(fresh)
      lastCardIdRef.current = null
      flippedEventRef.current = new Set()
      const next = pickNextCard(allCards, fresh, null)
      presentCard(next)
    } catch (err) {
      console.error('load queue failed', err)
      message.error('加载学习队列失败')
    } finally {
      setLoading(false)
    }
  }, [pickNextCard, presentCard, userKey])

  useEffect(() => {
    void loadQueue()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // -------------------------------------------------------------------------
  // Review submission
  // -------------------------------------------------------------------------

  const submitRating = useCallback(
    async (cardId: number, rating: 0 | 1 | 2) => {
      const duration = Math.max(0, Math.round((Date.now() - cardStartRef.current) / 1000))
      try {
        await studyApi.submitReview({
          card_id: cardId,
          rating,
          duration_seconds: duration,
        })
      } catch (err) {
        console.error('submit review failed', err)
        message.error('提交失败')
      }
    },
    [],
  )

  // -------------------------------------------------------------------------
  // Rating handlers
  // -------------------------------------------------------------------------

  const handleKnow = useCallback(async () => {
    if (!currentCard || submitting) return
    setSubmitting(true)
    const cardId = currentCard.id
    try {
      await submitRating(cardId, 2)

      // Compute next counter state synchronously so we can decide on mastery.
      const prev = counter[cardId] ?? { knowStreak: 0, needed: 3 as 3 | 4 | 5, mastered: false }
      const nextStreak = prev.knowStreak + 1
      const reachedMastery = nextStreak >= prev.needed
      const nextEntry: CardCounter = {
        knowStreak: nextStreak,
        needed: prev.needed,
        mastered: reachedMastery,
      }
      const nextCounter: CounterMap = { ...counter, [cardId]: nextEntry }
      setCounter(nextCounter)
      saveCounter(userKey, nextCounter)

      if (reachedMastery) {
        message.success(`「${currentCard.word}」今日已学会`)
        const nextPool = pool.filter((c) => c.id !== cardId)
        setPool(nextPool)
        setDoneToday((d) => d + 1)
        animatedAdvance(nextPool, nextCounter)
      } else {
        setLastRating('know')
        handleFlipEvent(currentCard)
        setFlipped(true)
      }
    } finally {
      setSubmitting(false)
    }
  }, [advance, counter, currentCard, handleFlipEvent, pool, submitRating, submitting, userKey])

  const handleFuzzyOrUnknown = useCallback(
    async (rating: 0 | 1) => {
      if (!currentCard || submitting) return
      setSubmitting(true)
      const cardId = currentCard.id
      try {
        await submitRating(cardId, rating)
        const reset: CardCounter = { knowStreak: 0, needed: 5, mastered: false }
        const nextCounter: CounterMap = { ...counter, [cardId]: reset }
        setCounter(nextCounter)
        saveCounter(userKey, nextCounter)
        setLastRating(rating === 1 ? 'fuzzy' : 'unknown')
        // rating=0 ("不会") is treated as the v3 "skip" signal — user
        // chose to bypass active recall.
        if (rating === 0) {
          emitTodayEvent(currentCard.word, 'skip')
        }
        handleFlipEvent(currentCard)
        setFlipped(true)
        if (!lookupResult && !lookupLoading) {
          void fetchLookup(currentCard.word)
        }
      } finally {
        setSubmitting(false)
      }
    },
    [counter, currentCard, emitTodayEvent, fetchLookup, handleFlipEvent, lookupLoading, lookupResult, submitRating, submitting, userKey],
  )

  const handleNext = useCallback(() => {
    animatedAdvance(pool, counter)
  }, [animatedAdvance, counter, pool])

  const handleMarkWrong = useCallback(() => {
    if (!currentCard) return
    const cardId = currentCard.id
    const reset: CardCounter = { knowStreak: 0, needed: 5, mastered: false }
    const nextCounter: CounterMap = { ...counter, [cardId]: reset }
    setCounter(nextCounter)
    saveCounter(userKey, nextCounter)
    message.info('已重置今日计数')
    // Keep card in pool, advance (it may be re-picked later if pool>1).
    animatedAdvance(pool, nextCounter)
  }, [animatedAdvance, counter, currentCard, pool, userKey])

  const handleDelete = useCallback(async () => {
    if (!currentCard) return
    const cardId = currentCard.id
    const word = currentCard.word
    try {
      await studyApi.deleteCard(cardId)
      emitTodayEvent(word, 'delete')
      message.success(`「${word}」已加入「已学会」`)
      const nextPool = pool.filter((c) => c.id !== cardId)
      setPool(nextPool)
      const nextCounter: CounterMap = {
        ...counter,
        [cardId]: { knowStreak: counter[cardId]?.needed ?? 3, needed: counter[cardId]?.needed ?? 3, mastered: true },
      }
      setCounter(nextCounter)
      saveCounter(userKey, nextCounter)
      setDoneToday((d) => d + 1)
      animatedAdvance(nextPool, nextCounter)
    } catch {
      message.error('操作失败')
    }
  }, [animatedAdvance, counter, currentCard, emitTodayEvent, pool, userKey])

  // -------------------------------------------------------------------------
  // Touch gestures
  // -------------------------------------------------------------------------

  const handleTouchStart = useCallback((e: React.TouchEvent) => {
    const t = e.touches[0]
    touchStartRef.current = { x: t.clientX, y: t.clientY, time: Date.now() }
  }, [])

  const handleTouchEnd = useCallback(
    (e: React.TouchEvent) => {
      if (!touchStartRef.current || !currentCard || isTransitioning) return
      const start = touchStartRef.current
      const t = e.changedTouches[0]
      const dx = t.clientX - start.x
      const dy = t.clientY - start.y
      const dt = Date.now() - start.time
      const absDx = Math.abs(dx)
      const absDy = Math.abs(dy)

      // Swipe left to next card (only on back face)
      if (absDx > 50 && absDx > absDy && dx < 0 && flipped) {
        handleNext()
        touchStartRef.current = null
        return
      }

      // Tap to flip (short duration, small movement, and not on interactive elements)
      if (dt < 300 && absDx < 10 && absDy < 10) {
        const target = e.target as HTMLElement
        // Ignore taps on buttons, links, or other interactive elements
        const interactive = target.closest('button, a, input, [role="button"]')
        if (!interactive) {
          setFlipped((f) => {
            const next = !f
            if (next) handleFlipEvent(currentCard)
            return next
          })
        }
      }

      touchStartRef.current = null
    },
    [currentCard, flipped, handleFlipEvent, handleNext, isTransitioning],
  )

  const handleJumpPhrase = useCallback((phrase: string) => {
    Modal.info({
      title: phrase,
      content: '请使用 AI 查词功能查看详细释义。',
      okText: '好的',
    })
  }, [])

  // -------------------------------------------------------------------------
  // Derived UI state
  // -------------------------------------------------------------------------

  const remaining = useMemo(
    () => pool.filter((c) => !counter[c.id]?.mastered).length,
    [pool, counter],
  )
  const total = totalToday > 0 ? totalToday : pool.length + doneToday
  const progressDone = Math.max(0, total - remaining)
  const progressText = total > 0 ? `${progressDone} / ${total}` : '0 / 0'
  const progressPct = total > 0 ? Math.min(100, Math.round((progressDone / total) * 100)) : 0

  const firstExample = lookupResult?.examples?.[0]?.en ?? ''

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  if (!queue || !queue.plan) {
    return (
      <div className="page-fade-in mx-auto max-w-2xl rounded-2xl bg-[var(--apple-card-bg)] p-8 text-center shadow-[var(--apple-shadow-md)]">
        <p className="text-[var(--apple-text)]">尚未创建学习计划</p>
        <Button type="primary" className="mt-4 rounded-xl" onClick={() => navigate('/study')}>
          去创建计划
        </Button>
      </div>
    )
  }

  if (!currentCard) {
    return (
      <div className="page-fade-in mx-auto max-w-2xl rounded-2xl bg-[var(--apple-card-bg)] p-8 text-center shadow-[var(--apple-shadow-md)]">
        <div className="text-[40px]">🎉</div>
        <h2 className="mt-2 text-xl font-semibold text-[var(--apple-text)]">今日学习已完成</h2>
        <p className="mt-1 text-sm text-[var(--apple-text-secondary)]">
          已完成 {progressDone} / {total} 个单词
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          <Button onClick={() => navigate('/home')} className="rounded-xl">
            返回首页
          </Button>
          <Button onClick={() => void loadQueue()} type="primary" className="rounded-xl">
            刷新队列
          </Button>
        </div>
      </div>
    )
  }

  const word = currentCard.word

  // ---- Front face ---------------------------------------------------------
  const front = (
    <div className="flex h-full flex-col rounded-[20px] bg-[var(--apple-card-bg)] shadow-[var(--apple-shadow-md)]">
      <div className="flex-1 overflow-y-auto px-6 pb-4 pt-6">
        <div className="flex items-start justify-between">
          <div className="text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]">
            {progressText}
          </div>
          <Popconfirm
            title="加入「已学会」？"
            description="今后不再在此计划中复习该单词。"
            onConfirm={handleDelete}
            okText="确认"
            cancelText="取消"
          >
            <button
              type="button"
              className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--apple-light-gray)] text-[var(--apple-text-tertiary)] transition-colors hover:bg-[var(--apple-border)] hover:text-[var(--apple-text)]"
              title="加入「已学会」"
            >
              <CloseOutlined style={{ fontSize: 14 }} />
            </button>
          </Popconfirm>
        </div>

        <div className="mt-10 flex flex-col items-center text-center">
          <h1 className="break-words text-4xl font-semibold leading-tight tracking-tight text-[var(--apple-text)] md:text-5xl">
            {word}
          </h1>
          {(lookupResult?.phonetic || lookupLoading) && (
            <div className="mt-4 flex items-center gap-3">
              {lookupResult?.phonetic ? (
                <span className="text-lg text-[var(--apple-text-secondary)]">
                  {lookupResult.phonetic}
                </span>
              ) : (
                <span className="text-lg text-[var(--apple-text-tertiary)]">…</span>
              )}
              <button
                type="button"
                onClick={() => playAudio(word)}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--apple-light-gray)] text-[var(--apple-text)] transition-colors hover:bg-[var(--apple-border)]"
                title="播放发音"
              >
                <SoundOutlined style={{ fontSize: 14 }} />
              </button>
            </div>
          )}
        </div>

        <div className="mt-10 border-t border-[rgba(0,0,0,0.06)] pt-5">
          {lookupLoading && !firstExample ? (
            <div className="flex items-center justify-center py-2">
              <Skeleton paragraph={{ rows: 1 }} title={false} active />
            </div>
          ) : firstExample ? (
            <div className="flex items-start gap-3">
              <p className="flex-1 text-base italic leading-relaxed text-[var(--apple-text-secondary)]">
                {firstExample}
              </p>
              <button
                type="button"
                onClick={() => playTextAudio(firstExample)}
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--apple-light-gray)] text-[var(--apple-text)] transition-colors hover:bg-[var(--apple-border)]"
                title="播放例句"
              >
                <SoundOutlined style={{ fontSize: 14 }} />
              </button>
            </div>
          ) : (
            <p className="text-center text-sm text-[var(--apple-text-tertiary)]">暂无例句</p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-3 px-6 pb-6 pt-2">
        <button
          type="button"
          onClick={() => void handleFuzzyOrUnknown(0)}
          disabled={submitting || isTransitioning}
          className="h-14 rounded-[14px] bg-[var(--apple-red)] text-[17px] font-semibold text-white transition-all hover:opacity-90 disabled:opacity-60"
        >
          不会
        </button>
        <button
          type="button"
          onClick={() => void handleFuzzyOrUnknown(1)}
          disabled={submitting || isTransitioning}
          className="h-14 rounded-[14px] bg-[#FF9500] text-[17px] font-semibold text-white transition-all hover:opacity-90 disabled:opacity-60"
        >
          模糊
        </button>
        <button
          type="button"
          onClick={() => void handleKnow()}
          disabled={submitting || isTransitioning}
          className="h-14 rounded-[14px] bg-[var(--apple-blue)] text-[17px] font-semibold text-white transition-all hover:opacity-90 disabled:opacity-60"
        >
          认识
        </button>
      </div>
    </div>
  )

  // ---- Back face ----------------------------------------------------------
  const back = (
    <div className="flex h-full flex-col rounded-[20px] bg-[var(--apple-card-bg)] shadow-[var(--apple-shadow-md)]">
      <div className="flex-1 overflow-y-auto px-5 pb-4 pt-5">
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-3">
            <h2 className="text-2xl font-semibold tracking-tight text-[var(--apple-text)]">
              {word}
            </h2>
            {lookupResult?.phonetic && (
              <span className="text-sm text-[var(--apple-text-secondary)]">
                {lookupResult.phonetic}
              </span>
            )}
            <button
              type="button"
              onClick={() => playAudio(word)}
              className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--apple-light-gray)] text-[var(--apple-text)] transition-colors hover:bg-[var(--apple-border)]"
              title="播放发音"
            >
              <SoundOutlined style={{ fontSize: 14 }} />
            </button>
          </div>
          <Popconfirm
            title="加入「已学会」？"
            description="今后不再在此计划中复习该单词。"
            onConfirm={handleDelete}
            okText="确认"
            cancelText="取消"
          >
            <button
              type="button"
              className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--apple-light-gray)] text-[var(--apple-text-tertiary)] transition-colors hover:bg-[var(--apple-border)] hover:text-[var(--apple-text)]"
              title="加入「已学会」"
            >
              <CloseOutlined style={{ fontSize: 14 }} />
            </button>
          </Popconfirm>
        </div>

        <div className="mt-4">
          {lookupLoading && !lookupResult ? (
            <Skeleton active paragraph={{ rows: 6 }} />
          ) : lookupResult ? (
            <WordDetailCard
              result={lookupResult}
              onJumpPhrase={handleJumpPhrase}
              hideHeader
            />
          ) : (
            <div className="text-center text-sm text-[var(--apple-text-secondary)]">
              暂无释义数据
            </div>
          )}
        </div>
      </div>

      <div className="flex gap-3 px-5 pb-5 pt-2">
        {lastRating === 'know' && (
          <button
            type="button"
            onClick={handleMarkWrong}
            disabled={isTransitioning}
            className="h-12 flex-[0_0_auto] rounded-[14px] bg-[rgba(255,59,48,0.1)] px-5 text-[15px] font-semibold text-[var(--apple-red)] transition-colors hover:bg-[rgba(255,59,48,0.18)] disabled:opacity-60"
          >
            记错了
          </button>
        )}
        <button
          type="button"
          onClick={handleNext}
          disabled={isTransitioning}
          className="h-12 flex-1 rounded-[14px] bg-[var(--apple-blue)] text-[17px] font-semibold text-white transition-all hover:opacity-90 disabled:opacity-60"
        >
          下一个
        </button>
      </div>
    </div>
  )

  return (
    <div className="page-fade-in">
      <div className="sticky top-0 z-10 -mx-4 mb-3 border-b border-[rgba(0,0,0,0.04)] bg-[var(--apple-bg)]/85 px-4 py-2 backdrop-blur-md">
        <div className="mx-auto flex max-w-md items-center justify-between gap-3">
          <Button
            type="text"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate('/study')}
            className="text-[var(--apple-text-secondary)]"
          >
            返回
          </Button>
          <div className="flex flex-1 items-center gap-2 px-1">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--apple-border)]">
              <div
                className="h-full rounded-full bg-[var(--apple-blue)] transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            <span className="shrink-0 text-xs font-medium text-[var(--apple-text-secondary)]">
              {progressText}
            </span>
          </div>
        </div>
      </div>

      <div
        ref={flipCardWrapRef}
        className="mx-auto mb-6 mt-4 max-w-md px-4"
        onTouchStart={handleTouchStart}
        onTouchEnd={handleTouchEnd}
      >
        <div
          key={currentCard.id}
          className={slidePhase === 'exit' ? 'card-slide-exit' : hasAnimatedRef.current ? 'card-slide-enter' : ''}
        >
          <FlipCard
            flipped={flipped}
            front={front}
            back={back}
            noTransition={isTransitioning}
            className="block w-full h-[calc(100vh-180px)] min-h-[480px] max-h-[640px]"
          />
        </div>
      </div>
    </div>
  )
}
