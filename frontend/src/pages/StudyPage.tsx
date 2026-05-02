import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, InputNumber, Modal, Popconfirm, Progress, Spin, message } from 'antd'
import { PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons'
import { studyApi } from '../services/api'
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
    refresh()
  }, [refresh])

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

  const startSession = () => {
    navigate('/study/session')
  }

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  // Plan dashboard
  if (plan && queue) {
    const target = queue.target_today || plan.words_per_day
    const done = queue.completed_today || 0
    const percent = target > 0 ? Math.min(100, Math.round((done / target) * 100)) : 0
    const totalToday = queue.review_cards.length + queue.new_cards.length
    const startDate = plan.start_date
    const dayIndex = Math.max(
      1,
      Math.floor(
        (Date.now() - new Date(startDate + 'T00:00:00').getTime()) / 86400000,
      ) + 1,
    )
    const isFinished = done >= target && totalToday === 0

    return (
      <div className="page-fade-in mx-auto max-w-3xl space-y-4">
        <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)] md:p-6">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]">
                当前词书
              </div>
              <h2 className="mt-1 text-[22px] font-semibold tracking-tight text-[var(--apple-text)] md:text-[26px]">
                {plan.book_name}
              </h2>
              <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
                第 {Math.min(dayIndex, plan.total_days)} / {plan.total_days} 天 · 每日 {plan.words_per_day} 词
              </div>
            </div>
            <Popconfirm title="放弃当前计划？" onConfirm={handleAbandon}>
              <Button size="small" type="text" className="text-[var(--apple-text-secondary)]">
                放弃计划
              </Button>
            </Popconfirm>
          </div>

          <div className="mt-4">
            <Progress
              percent={percent}
              strokeColor="var(--apple-blue)"
              trailColor="#E5E5EA"
            />
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-[var(--apple-text-secondary)]">
              <span>今日已完成：{done} / {target}</span>
              <span>待复习：{queue.review_cards.length}</span>
              <span>待新学：{queue.new_cards.length}</span>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap gap-3">
            <Button
              type="primary"
              size="large"
              icon={<PlayCircleOutlined />}
              onClick={startSession}
              disabled={totalToday === 0}
              className="rounded-xl"
            >
              {isFinished ? '今日已完成' : totalToday === 0 ? '暂无待学单词' : '开始学习'}
            </Button>
            <Button size="large" icon={<ReloadOutlined />} onClick={refresh} className="rounded-xl">
              刷新
            </Button>
          </div>

          {isFinished && (
            <div className="mt-4 rounded-xl bg-[rgba(52,199,89,0.08)] px-4 py-3 text-sm text-[var(--apple-green)]">
              🎉 今天的学习目标已完成，明天再继续吧！
            </div>
          )}
        </div>

        <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
          <div className="text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]">
            可选其他词书
          </div>
          {books.length === 0 ? (
            <div className="mt-3 text-sm text-[var(--apple-text-secondary)]">
              暂无可用词书
            </div>
          ) : (
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {books
                .filter((b) => b.id !== plan.book_id)
                .map((b) => (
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

  // No plan yet — show book picker
  return (
    <div className="page-fade-in mx-auto max-w-3xl space-y-4">
      <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)] md:p-6">
        <h2 className="text-[22px] font-semibold tracking-tight text-[var(--apple-text)] md:text-[26px]">
          选择一本词书开始背单词
        </h2>
        <p className="mt-1 text-sm text-[var(--apple-text-secondary)]">
          根据艾宾浩斯遗忘曲线安排每日复习，自动同步到你的单词库。
        </p>

        {books.length === 0 ? (
          <div className="mt-6 rounded-xl bg-[#F9F9FB] py-12 text-center text-sm text-[var(--apple-text-secondary)]">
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

function BookCard({ book, onPick }: { book: WordBook; onPick: () => void }) {
  return (
    <button
      type="button"
      onClick={onPick}
      className="flex items-center gap-3 rounded-2xl border border-transparent bg-[#F9F9FB] px-4 py-3 text-left transition-colors hover:border-[rgba(0,122,255,0.25)] hover:bg-[rgba(0,122,255,0.05)]"
    >
      <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-white text-2xl shadow-sm">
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
              onChange({ ...state, wordsPerDay: Math.max(MIN_WORDS_PER_DAY, Number(v) || MIN_WORDS_PER_DAY) })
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
