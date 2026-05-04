import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Alert,
  Button,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Spin,
  Tooltip,
  message,
} from 'antd'
import {
  BookOutlined,
  ReadOutlined,
  ReloadOutlined,
  SoundOutlined,
  SwapOutlined,
} from '@ant-design/icons'
import { studyApi, todayApi } from '../services/api'
import { useAuth } from '../contexts/AuthContext'
import { useTodayStream } from '../hooks/useTodayStream'
import type { StudyPlan, StudyQueue, WordBook } from '../types'

interface PlanSetupState {
  open: boolean
  bookId: number | null
  totalDays: number
  wordsPerDay: number
}

const DEFAULT_TOTAL_DAYS = 100
const DEFAULT_WORDS_PER_DAY = 30
const MIN_WORDS_PER_DAY = 20

export default function StudyPage() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const [loading, setLoading] = useState(true)
  const [books, setBooks] = useState<WordBook[]>([])
  const [plan, setPlan] = useState<StudyPlan | null>(null)
  const [queue, setQueue] = useState<StudyQueue | null>(null)
  const [setup, setSetup] = useState<PlanSetupState>({
    open: false,
    bookId: null,
    totalDays: DEFAULT_TOTAL_DAYS,
    wordsPerDay: DEFAULT_WORDS_PER_DAY,
  })
  const [creating, setCreating] = useState(false)

  const today = useTodayStream()
  const [autoPrepared, setAutoPrepared] = useState(false)

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const [booksRes, planRes, queueRes] = await Promise.all([
        studyApi.listBooks(),
        studyApi.getPlan(),
        studyApi.getQueue(),
      ])
      setBooks(booksRes.data)
      setPlan(planRes.data?.plan || null)
      setQueue(queueRes.data)
    } catch (err) {
      console.error('load study page failed', err)
      message.error('加载学习数据失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // Auto-trigger prepare if plan exists but no run row.
  useEffect(() => {
    if (autoPrepared) return
    if (today.loading) return
    if (!plan) return
    if (today.run) return
    setAutoPrepared(true)
    void todayApi.prepare().catch(() => {
      /* surfaced via stream */
    })
  }, [plan, today.loading, today.run, autoPrepared])

  const recommendedDays = (book: WordBook, perDay: number): number => {
    if (!book.word_count) return DEFAULT_TOTAL_DAYS
    return Math.max(1, Math.ceil(book.word_count / Math.max(MIN_WORDS_PER_DAY, perDay)))
  }

  const openSetup = (book: WordBook) => {
    const perDay = DEFAULT_WORDS_PER_DAY
    setSetup({
      open: true,
      bookId: book.id,
      totalDays: recommendedDays(book, perDay),
      wordsPerDay: perDay,
    })
  }

  const handleCreatePlan = async () => {
    if (!setup.bookId) return
    if (setup.wordsPerDay < MIN_WORDS_PER_DAY) {
      message.warning(`每日学习量不能少于 ${MIN_WORDS_PER_DAY} 个`)
      return
    }
    setCreating(true)
    try {
      await studyApi.createPlan({
        book_id: setup.bookId,
        total_days: setup.totalDays,
        words_per_day: setup.wordsPerDay,
      })
      message.success('学习计划已创建')
      setSetup((s) => ({ ...s, open: false }))
      await refresh()
    } catch (err: unknown) {
      const detail =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined
      message.error(detail || '创建计划失败')
    } finally {
      setCreating(false)
    }
  }

  const handleAbandon = async () => {
    try {
      await studyApi.abandonPlan()
      message.success('已放弃当前计划')
      await refresh()
    } catch {
      message.error('操作失败')
    }
  }

  const startSession = () => navigate('/study/session')
  const startReading = () => navigate('/study/article/today')

  const [regenerating, setRegenerating] = useState(false)

  const handleRegenerate = useCallback(async () => {
    setRegenerating(true)
    try {
      await todayApi.regenerate()
      message.success('正在重新生成文章…')
    } catch (err: unknown) {
      const status =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { status?: number } }).response?.status
          : undefined
      if (status === 429) {
        message.error('今日只能换 1 次，请明天再试')
      } else {
        message.error('换篇失败')
      }
    } finally {
      setRegenerating(false)
    }
  }, [])

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  // ============ Plan exists -> 今日学习包 ============
  if (plan && queue) {
    const queueTotal = queue.review_cards.length + queue.new_cards.length
    const localTarget = queue.target_today || plan.words_per_day
    const localDone = queue.completed_today || 0

    // Use stream/run progress when available, fall back to local queue
    const wordsCompleted =
      today.run?.words_completed != null ? today.run.words_completed : localDone
    const wordsTotal =
      today.run?.words_total != null && today.run.words_total > 0
        ? today.run.words_total
        : localTarget
    const percent =
      wordsTotal > 0 ? Math.min(100, Math.round((wordsCompleted / wordsTotal) * 100)) : 0
    const isFinished = wordsCompleted >= wordsTotal && queueTotal === 0

    const startDate = plan.start_date
    const dayIndex = Math.max(
      1,
      Math.floor(
        (Date.now() - new Date(startDate + 'T00:00:00').getTime()) / 86400000,
      ) + 1,
    )

    const isMember = !!user?.is_member
    const wordsReady = today.wordsReady
    const articleReady = today.articleReady
    const audioReady = today.audioReady
    const articleClickable = articleReady && isMember

    return (
      <div className="page-fade-in mx-auto max-w-3xl space-y-4">
        {/* Header card */}
        <div className="rounded-2xl bg-[var(--apple-card-bg)] p-5 shadow-[var(--apple-shadow-md)] md:p-6">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]">
                今日学习包
              </div>
              <h2 className="mt-1 text-[22px] font-semibold tracking-tight text-[var(--apple-text)] md:text-[26px]">
                {plan.book_name}
              </h2>
              <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
                第 {Math.min(dayIndex, plan.total_days)} / {plan.total_days} 天 · 每日{' '}
                {plan.words_per_day} 词
              </div>
            </div>
            <Popconfirm title="放弃当前计划？" onConfirm={handleAbandon}>
              <Button size="small" type="text" className="text-[var(--apple-text-secondary)]">
                放弃计划
              </Button>
            </Popconfirm>
          </div>

          {/* Top progress */}
          <div className="mt-4">
            <div className="mb-1.5 flex justify-between text-xs text-[var(--apple-text-secondary)]">
              <span>今日进度</span>
              <span>
                {wordsCompleted} / {wordsTotal}
              </span>
            </div>
            <Progress
              percent={percent}
              showInfo={false}
              strokeColor="var(--apple-blue)"
              trailColor="var(--apple-border)"
            />
          </div>

          {/* Status alerts */}
          {today.error && (
            <Alert
              type="error"
              showIcon
              className="mt-4 rounded-xl"
              message="今日学习包生成失败"
              description={today.error}
              action={
                <Button size="small" onClick={today.refresh}>
                  重试
                </Button>
              }
            />
          )}
          {today.blocked && (
            <Alert
              type="warning"
              showIcon
              className="mt-4 rounded-xl"
              message="今日额度已用尽"
              description={today.blockReason || '系统将在明日凌晨自动恢复，敬请期待。'}
            />
          )}
          {today.run?.degraded === 1 && (
            <Alert
              type="info"
              showIcon
              className="mt-4 rounded-xl"
              message="今日文章为复读版本"
              description="生成失败，已为你安排昨日文章再读一遍。"
            />
          )}
          {today.run?.degraded === 3 && (
            <Alert
              type="info"
              showIcon
              className="mt-4 rounded-xl"
              message="今日仅推送单词"
              description="文章稍后补发，请先开始背词。"
            />
          )}

          {/* Two big buttons */}
          <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Button
              type="primary"
              size="large"
              icon={<BookOutlined />}
              onClick={startSession}
              disabled={!wordsReady && queueTotal === 0}
              className="!h-14 w-full rounded-xl text-base font-semibold"
            >
              {isFinished ? '今日已完成' : '开始背词'}
            </Button>

            {articleClickable ? (
              <Button
                size="large"
                icon={<ReadOutlined />}
                onClick={startReading}
                className="!h-14 w-full rounded-xl border-[var(--apple-blue)] text-base font-semibold !text-[var(--apple-blue)]"
              >
                开始阅读
              </Button>
            ) : (
              <Tooltip
                title={
                  !isMember
                    ? 'PRO 解锁文章阅读'
                    : !articleReady
                    ? '文章生成中，稍候再来'
                    : ''
                }
              >
                <Button
                  size="large"
                  icon={<ReadOutlined />}
                  disabled
                  className="!h-14 w-full rounded-xl text-base font-semibold"
                >
                  开始阅读
                </Button>
              </Tooltip>
            )}
          </div>

          {/* Ready-flag chip strip */}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <ReadyChip icon={<BookOutlined />} label="词" ready={wordsReady} />
            <ReadyChip icon={<ReadOutlined />} label="文" ready={articleReady} />
            <ReadyChip icon={<SoundOutlined />} label="音" ready={audioReady} />

            {/* 换一篇 */}
            {articleReady && (
              <Button
                type="text"
                size="small"
                icon={<SwapOutlined />}
                loading={regenerating}
                onClick={handleRegenerate}
                className="ml-auto rounded-lg text-[var(--apple-text-secondary)] hover:!text-[var(--apple-blue)]"
              >
                换一篇
              </Button>
            )}
            <Button
              type="text"
              size="small"
              icon={<ReloadOutlined />}
              onClick={() => {
                void refresh()
                void today.refresh()
              }}
              className={`rounded-lg text-[var(--apple-text-secondary)] ${
                isMember && articleReady ? '' : 'ml-auto'
              }`}
            >
              刷新
            </Button>
          </div>

          {/* Today queue summary */}
          <div className="mt-4 grid grid-cols-3 gap-2 text-center">
            <SummaryCell label="待复习" value={queue.review_cards.length} />
            <SummaryCell label="待新学" value={queue.new_cards.length} />
            <SummaryCell label="今日已完成" value={localDone} />
          </div>

          {isFinished && (
            <div className="mt-4 rounded-xl bg-[rgba(52,199,89,0.08)] px-4 py-3 text-sm text-[var(--apple-green)]">
              🎉 今天的学习目标已完成，明天再继续吧！
            </div>
          )}
        </div>

        {/* Tips for non-PRO */}
        {!isMember && (
          <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)] md:p-5">
            <div className="flex items-start gap-3">
              <span className="text-2xl">✨</span>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold text-[var(--apple-text)]">
                  开通 PRO 解锁文中背单词
                </div>
                <div className="mt-1 text-xs text-[var(--apple-text-secondary)]">
                  AI 每日为你定制配套文章 + 听力，单词在语境中真正记住。
                </div>
              </div>
              <Button size="small" onClick={() => navigate('/membership')} className="rounded-lg">
                了解
              </Button>
            </div>
          </div>
        )}

        <PlanSetupModal
          state={setup}
          books={books}
          loading={creating}
          onChange={setSetup}
          onSubmit={handleCreatePlan}
          onCancel={() => setSetup((s) => ({ ...s, open: false }))}
        />
      </div>
    )
  }

  // ============ No plan yet — book picker ============
  return (
    <div className="page-fade-in mx-auto max-w-3xl space-y-4">
      <div className="rounded-2xl bg-[var(--apple-card-bg)] p-5 shadow-[var(--apple-shadow-md)] md:p-6">
        <h2 className="text-[22px] font-semibold tracking-tight text-[var(--apple-text)] md:text-[26px]">
          选择一本词书开始背单词
        </h2>
        <p className="mt-1 text-sm text-[var(--apple-text-secondary)]">
          根据艾宾浩斯遗忘曲线安排每日复习，自动同步到你的单词库。
        </p>

        {books.length === 0 ? (
          <div className="mt-6 rounded-xl bg-[var(--apple-light-gray)] py-12 text-center text-sm text-[var(--apple-text-secondary)]">
            暂无可用词书，请联系管理员
          </div>
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {books.map((b) => (
              <BookCard key={b.id} book={b} onPick={() => openSetup(b)} />
            ))}
          </div>
        )}
      </div>

      <PlanSetupModal
        state={setup}
        books={books}
        loading={creating}
        onChange={setSetup}
        onSubmit={handleCreatePlan}
        onCancel={() => setSetup((s) => ({ ...s, open: false }))}
      />
    </div>
  )
}

// ============ Sub-components ============

function ReadyChip({
  icon,
  label,
  ready,
}: {
  icon: React.ReactNode
  label: string
  ready: boolean
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors ${
        ready
          ? 'bg-[rgba(52,199,89,0.12)] text-[var(--apple-green)]'
          : 'bg-[var(--apple-light-gray)] text-[var(--apple-text-secondary)]'
      }`}
    >
      <span className="text-sm">{icon}</span>
      <span>{label}</span>
      <span>{ready ? '✓' : '⏳'}</span>
    </span>
  )
}

function SummaryCell({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl bg-[var(--apple-light-gray)] px-3 py-2.5">
      <div className="text-lg font-semibold text-[var(--apple-text)]">{value}</div>
      <div className="mt-0.5 text-xs text-[var(--apple-text-secondary)]">{label}</div>
    </div>
  )
}

function BookCard({ book, onPick }: { book: WordBook; onPick: () => void }) {
  return (
    <button
      type="button"
      onClick={onPick}
      className="flex items-center gap-3 rounded-2xl border border-transparent bg-[var(--apple-light-gray)] px-4 py-3 text-left transition-colors hover:border-[rgba(0,122,255,0.25)] hover:bg-[rgba(0,122,255,0.05)]"
    >
      <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-[var(--apple-card-bg)] text-2xl shadow-sm">
        {book.cover_emoji || '📘'}
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-[15px] font-semibold text-[var(--apple-text)]">
          {book.name}
        </div>
        <div className="mt-0.5 truncate text-xs text-[var(--apple-text-secondary)]">
          {book.word_count} 词{book.description ? ` · ${book.description}` : ''}
        </div>
      </div>
    </button>
  )
}

interface SetupModalProps {
  state: PlanSetupState
  books: WordBook[]
  loading: boolean
  onChange: (s: PlanSetupState) => void
  onSubmit: () => void
  onCancel: () => void
}

function PlanSetupModal({
  state,
  books,
  loading,
  onChange,
  onSubmit,
  onCancel,
}: SetupModalProps) {
  const book = books.find((b) => b.id === state.bookId)
  const totalWords = book?.word_count || 0
  const planTotal = state.totalDays * state.wordsPerDay
  const coverNote =
    totalWords > 0 && planTotal > 0
      ? planTotal >= totalWords
        ? `计划安排可覆盖整本词书（${totalWords} 词）`
        : `当前安排可学 ${planTotal} 词，词书共 ${totalWords} 词`
      : ''

  return (
    <Modal
      title={book ? `开始学习「${book.name}」` : '开始学习'}
      open={state.open}
      onCancel={onCancel}
      onOk={onSubmit}
      confirmLoading={loading}
      okText="创建计划"
      cancelText="取消"
      destroyOnClose
    >
      <div className="space-y-4 pt-1">
        <div>
          <div className="mb-1.5 text-sm text-[var(--apple-text-secondary)]">学习天数</div>
          <InputNumber
            min={1}
            max={365}
            value={state.totalDays}
            onChange={(v) => onChange({ ...state, totalDays: Number(v) || 1 })}
            className="w-full"
            addonAfter="天"
          />
        </div>
        <div>
          <div className="mb-1.5 text-sm text-[var(--apple-text-secondary)]">
            每日单词数（最少 {MIN_WORDS_PER_DAY} 个）
          </div>
          <InputNumber
            min={MIN_WORDS_PER_DAY}
            max={500}
            value={state.wordsPerDay}
            onChange={(v) =>
              onChange({
                ...state,
                wordsPerDay: Math.max(MIN_WORDS_PER_DAY, Number(v) || MIN_WORDS_PER_DAY),
              })
            }
            className="w-full"
            addonAfter="词"
          />
        </div>
        {coverNote && (
          <div className="rounded-xl bg-[rgba(0,122,255,0.06)] px-3 py-2 text-sm text-[var(--apple-text)]">
            {coverNote}
          </div>
        )}
      </div>
    </Modal>
  )
}
