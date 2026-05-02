import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Modal, Popconfirm, Spin, message } from 'antd'
import { ArrowLeftOutlined, DeleteOutlined, SoundOutlined } from '@ant-design/icons'
import WordDetailCard from '../components/WordDetailCard'
import { lookupApi, studyApi } from '../services/api'
import type { LookupResult, StudyCard, StudyQueue } from '../types'

const RATING_OPTIONS = [
  {
    label: '不会',
    rating: 0 as const,
    expand: true,
    cls: 'bg-white text-[var(--apple-red)] hover:bg-[rgba(255,59,48,0.08)]',
    border: 'border-[rgba(255,59,48,0.4)]',
  },
  {
    label: '模糊',
    rating: 1 as const,
    expand: true,
    cls: 'bg-white text-[#FF9500] hover:bg-[rgba(255,149,0,0.1)]',
    border: 'border-[rgba(255,149,0,0.4)]',
  },
  {
    label: '认识',
    rating: 2 as const,
    expand: false,
    cls: 'bg-[var(--apple-blue)] text-white hover:bg-[#0066D6]',
    border: 'border-transparent',
  },
]

export default function StudySession() {
  const navigate = useNavigate()
  const [queue, setQueue] = useState<StudyQueue | null>(null)
  const [cards, setCards] = useState<StudyCard[]>([])
  const [index, setIndex] = useState(0)
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [lookupLoading, setLookupLoading] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [pendingRating, setPendingRating] = useState<0 | 1 | null>(null)
  const [loading, setLoading] = useState(true)
  const cardStartRef = useRef<number>(Date.now())
  const lookupCacheRef = useRef<Map<string, LookupResult>>(new Map())

  const currentCard = cards[index]

  const loadQueue = useCallback(async () => {
    setLoading(true)
    try {
      const res = await studyApi.getQueue()
      const q: StudyQueue = res.data
      setQueue(q)
      // Review cards first, then today's new batch.
      setCards([...q.review_cards, ...q.new_cards])
      setIndex(0)
      setExpanded(false)
      setPendingRating(null)
    } catch (err) {
      console.error('load queue failed', err)
      message.error('加载学习队列失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadQueue()
  }, [loadQueue])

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

  useEffect(() => {
    if (currentCard) {
      cardStartRef.current = Date.now()
      setExpanded(false)
      setPendingRating(null)
      fetchLookup(currentCard.word)
    }
  }, [currentCard, fetchLookup])

  const playWordAudio = useCallback((word: string) => {
    if (!word) return
    const audio = new Audio(lookupApi.getAudioUrl(word))
    audio.play().catch(() => {})
  }, [])

  const goNext = useCallback(() => {
    setExpanded(false)
    setPendingRating(null)
    if (index + 1 >= cards.length) {
      // All cards in this batch finished — re-fetch to pick up newly due
      // cards or finalize the day.
      loadQueue()
    } else {
      setIndex((i) => i + 1)
    }
  }, [cards.length, index, loadQueue])

  const submitRating = useCallback(
    async (rating: 0 | 1 | 2) => {
      if (!currentCard || submitting) return
      const duration = Math.max(0, Math.round((Date.now() - cardStartRef.current) / 1000))
      setSubmitting(true)
      try {
        await studyApi.submitReview({
          card_id: currentCard.id,
          rating,
          duration_seconds: duration,
        })
      } catch (err) {
        console.error('submit review failed', err)
        message.error('提交失败')
      } finally {
        setSubmitting(false)
      }
    },
    [currentCard, submitting],
  )

  const handleRate = useCallback(
    async (rating: 0 | 1 | 2) => {
      if (!currentCard) return
      if (rating === 2) {
        // 认识: submit immediately and advance.
        await submitRating(2)
        goNext()
        return
      }
      // 模糊 / 不会: submit + expand details for review, then user clicks 下一个.
      setPendingRating(rating)
      setExpanded(true)
      await submitRating(rating)
      // Pre-load lookup result if it's not yet ready.
      if (!lookupResult && !lookupLoading) {
        await fetchLookup(currentCard.word)
      }
    },
    [currentCard, submitRating, lookupResult, lookupLoading, fetchLookup],
  )

  const handleDelete = useCallback(async () => {
    if (!currentCard) return
    try {
      await studyApi.deleteCard(currentCard.id)
      message.success(`「${currentCard.word}」已从背词列表移除`)
      // Drop locally and advance.
      const nextCards = cards.filter((c) => c.id !== currentCard.id)
      setCards(nextCards)
      if (index >= nextCards.length) {
        loadQueue()
      } else {
        setIndex((i) => Math.min(i, nextCards.length - 1))
      }
    } catch {
      message.error('删除失败')
    }
  }, [cards, currentCard, index, loadQueue])

  const handleJumpPhrase = useCallback((phrase: string) => {
    Modal.info({
      title: phrase,
      content: '请使用 AI 查词功能查看详细释义。',
      okText: '好的',
    })
  }, [])

  const totalCount = cards.length
  const doneInBatch = useMemo(() => index, [index])
  const progressText =
    totalCount > 0 ? `${doneInBatch + (currentCard ? 1 : 0)} / ${totalCount}` : '0 / 0'

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  if (!queue || !queue.plan) {
    return (
      <div className="page-fade-in mx-auto max-w-2xl rounded-2xl bg-white p-8 text-center shadow-[var(--apple-shadow-md)]">
        <p className="text-[var(--apple-text)]">尚未创建学习计划</p>
        <Button type="primary" className="mt-4 rounded-xl" onClick={() => navigate('/study')}>
          去创建计划
        </Button>
      </div>
    )
  }

  if (!currentCard) {
    const done = queue.completed_today || 0
    const target = queue.target_today || queue.plan.words_per_day
    return (
      <div className="page-fade-in mx-auto max-w-2xl rounded-2xl bg-white p-8 text-center shadow-[var(--apple-shadow-md)]">
        <div className="text-[40px]">🎉</div>
        <h2 className="mt-2 text-xl font-semibold text-[var(--apple-text)]">今日学习完成</h2>
        <p className="mt-1 text-sm text-[var(--apple-text-secondary)]">
          今日已完成 {done} / {target} 个单词
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          <Button onClick={() => navigate('/study')} className="rounded-xl">
            返回学习首页
          </Button>
          <Button onClick={loadQueue} type="primary" className="rounded-xl">
            刷新队列
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="page-fade-in mx-auto max-w-3xl space-y-4">
      <div className="flex items-center justify-between gap-3">
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          onClick={() => navigate('/study')}
          className="text-[var(--apple-text-secondary)]"
        >
          返回
        </Button>
        <div className="text-sm text-[var(--apple-text-secondary)]">
          本次进度 {progressText} · 待复习 {queue.review_cards.length} · 待新学{' '}
          {queue.new_cards.length}
        </div>
      </div>

      <div className="rounded-3xl bg-white p-6 shadow-[var(--apple-shadow-md)] md:p-8">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]">
              {currentCard.is_new ? '新学' : '复习'} · 已学习 {currentCard.repetitions} 次
            </div>
            <h1 className="mt-2 break-words text-[36px] font-semibold leading-tight tracking-tight text-[var(--apple-text)] md:text-[44px]">
              {currentCard.word}
            </h1>
            {lookupResult?.phonetic && (
              <span className="mt-2 inline-block text-base italic text-[var(--apple-text-secondary)] md:text-lg">
                {lookupResult.phonetic}
              </span>
            )}
          </div>
          <div className="flex shrink-0 flex-col items-end gap-2">
            <button
              type="button"
              onClick={() => playWordAudio(currentCard.word)}
              className="flex h-12 w-12 items-center justify-center rounded-full bg-[#F2F2F7] text-[var(--apple-text)] transition-colors hover:bg-[rgba(0,122,255,0.12)] hover:text-[var(--apple-blue)]"
              title="播放发音"
            >
              <SoundOutlined style={{ fontSize: 22 }} />
            </button>
            <Popconfirm
              title="移出背词列表？"
              description="今后不再在此计划中复习该单词。"
              onConfirm={handleDelete}
            >
              <Button
                type="text"
                size="small"
                icon={<DeleteOutlined />}
                className="text-[var(--apple-text-tertiary)]"
              >
                移除
              </Button>
            </Popconfirm>
          </div>
        </div>

        {/* Rating buttons */}
        <div className="mt-6 grid grid-cols-3 gap-3">
          {RATING_OPTIONS.map((opt) => {
            const active = pendingRating === opt.rating
            return (
              <button
                key={opt.rating}
                type="button"
                onClick={() => handleRate(opt.rating)}
                disabled={submitting}
                className={`rounded-2xl border px-3 py-3 text-base font-semibold transition-all ${opt.cls} ${opt.border} ${
                  active ? 'ring-2 ring-offset-2 ring-[rgba(0,122,255,0.3)]' : ''
                } ${submitting ? 'opacity-60' : ''}`}
              >
                {opt.label}
              </button>
            )
          })}
        </div>

        {/* Definition (expanded after 模糊 / 不会, or via toggle) */}
        {!expanded && (
          <button
            type="button"
            onClick={() => setExpanded(true)}
            className="mt-4 w-full rounded-xl bg-[#F9F9FB] px-4 py-2.5 text-sm text-[var(--apple-text-secondary)] transition-colors hover:bg-[#F2F2F7]"
          >
            查看释义
          </button>
        )}

        {expanded && (
          <div className="mt-6 border-t border-[rgba(0,0,0,0.06)] pt-5">
            {lookupLoading ? (
              <div className="flex justify-center py-6">
                <Spin />
              </div>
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

            {pendingRating !== null && (
              <div className="mt-5 flex justify-end">
                <Button
                  type="primary"
                  size="large"
                  className="rounded-xl"
                  onClick={goNext}
                >
                  下一个
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
