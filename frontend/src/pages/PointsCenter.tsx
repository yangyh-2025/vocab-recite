import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Card,
  Button,
  Tag,
  Progress,
  message,
  Typography,
  Skeleton,
} from 'antd'
import {
  GiftOutlined,
  CheckCircleFilled,
  HistoryOutlined,
} from '@ant-design/icons'
import { api } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'
import CheckinPanel from '../components/CheckinPanel'

const { Text } = Typography

interface Task {
  slug: string
  title: string
  description?: string
  points: number
  category: 'newbie' | 'daily' | 'weekly'
  progress: number
  target: number
  claimed: boolean
  period: string
}

interface TasksResponse {
  points_balance: number
  newbie_tasks: Task[]
  daily_tasks: Task[]
  weekly_tasks: Task[]
  daily_period: string
  weekly_period: string
}

interface CalendarDay {
  date: string
  checked: boolean
  points_granted: number
  is_streak_bonus: boolean
  is_today: boolean
  is_future: boolean
}

interface CheckinCalendar {
  month: string
  today: string
  days: CalendarDay[]
  current_streak: number
  checked_in_today: boolean
  today_reward_points: number
  next_streak_bonus: number | null
  days_to_next_bonus: number | null
}

interface CheckinResponse {
  success: boolean
  streak_day: number
  points_granted: number
  message: string
  next_streak_bonus?: number
}

interface ClaimResponse {
  claimed: boolean
  newly_claimed: boolean
  points_granted: number
  points_balance: number
  message: string
}

function currentShanghaiMonth(): string {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  return `${y}-${m}`
}

function shiftMonthString(ym: string, delta: number): string {
  const [y, m] = ym.split('-').map(Number)
  const date = new Date(y, m - 1 + delta, 1)
  const ny = date.getFullYear()
  const nm = String(date.getMonth() + 1).padStart(2, '0')
  return `${ny}-${nm}`
}

export default function PointsCenter() {
  const auth = useAuth()
  const navigate = useNavigate()
  const [tasks, setTasks] = useState<TasksResponse | null>(null)
  const [calendar, setCalendar] = useState<CheckinCalendar | null>(null)
  const [calendarMonth, setCalendarMonth] = useState<string>(currentShanghaiMonth())
  const [loading, setLoading] = useState(true)
  const [checkinLoading, setCheckinLoading] = useState(false)
  const [taskLoadingSlug, setTaskLoadingSlug] = useState<string | null>(null)

  const fetchAll = useCallback(async (month?: string) => {
    const targetMonth = month ?? calendarMonth
    try {
      const [t, cal] = await Promise.all([
        api.get<TasksResponse>('/api/membership/tasks'),
        api.get<CheckinCalendar>('/api/membership/checkin/calendar', {
          params: { month: targetMonth },
        }),
      ])
      setTasks(t.data)
      setCalendar(cal.data)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }, [calendarMonth])

  useEffect(() => {
    void fetchAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Refetch only the calendar when month changes (skip first render)
  const [didMount, setDidMount] = useState(false)
  useEffect(() => {
    if (!didMount) {
      setDidMount(true)
      return
    }
    let cancelled = false
    ;(async () => {
      try {
        const res = await api.get<CheckinCalendar>('/api/membership/checkin/calendar', {
          params: { month: calendarMonth },
        })
        if (!cancelled) setCalendar(res.data)
      } catch (err: any) {
        if (!cancelled) message.error(err?.response?.data?.detail || '日历加载失败')
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calendarMonth])

  const handleCheckin = async () => {
    setCheckinLoading(true)
    try {
      const res = await api.post<CheckinResponse>('/api/membership/checkin')
      message.success(res.data.message || `签到成功，获得 ${res.data.points_granted} 积分`)
      await Promise.all([fetchAll(), auth.refresh()])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '签到失败')
    } finally {
      setCheckinLoading(false)
    }
  }

  const handleClaim = async (slug: string) => {
    setTaskLoadingSlug(slug)
    try {
      const res = await api.post<ClaimResponse>(`/api/membership/tasks/${slug}/claim`)
      if (res.data.newly_claimed) {
        message.success(`领取成功，获得 ${res.data.points_granted} 积分`)
      } else {
        message.info(res.data.message || '已领取')
      }
      await Promise.all([fetchAll(), auth.refresh()])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '领取失败')
    } finally {
      setTaskLoadingSlug(null)
    }
  }

  const leadingPadding = useMemo(() => {
    if (!calendar?.days || calendar.days.length === 0) return [] as number[]
    const first = calendar.days[0]
    const [y, m, d] = first.date.split('-').map(Number)
    const dayOfWeek = new Date(y, m - 1, d).getDay()
    const offset = (dayOfWeek + 6) % 7
    return Array.from({ length: offset }, (_, i) => i)
  }, [calendar?.days])

  const shiftMonth = (delta: number) => {
    const next = shiftMonthString(calendarMonth, delta)
    const cur = currentShanghaiMonth()
    if (next > cur) return
    setCalendarMonth(next)
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <Skeleton active paragraph={{ rows: 4 }} />
        <Skeleton active paragraph={{ rows: 6 }} />
      </div>
    )
  }

  const pointsBalance = tasks?.points_balance ?? 0

  return (
    <div className="page-fade-in mx-auto max-w-3xl space-y-4">
      {/* Header: balance card with gradient */}
      <div
        className="overflow-hidden rounded-3xl p-6 text-white shadow-lg"
        style={{
          background:
            'linear-gradient(135deg, #5B8DEF 0%, #007AFF 50%, #7B5BEF 100%)',
        }}
      >
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <div className="text-sm opacity-90">积分余额</div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="text-5xl font-bold leading-none">{pointsBalance}</span>
              <span className="text-base opacity-90">积分</span>
            </div>
            <div className="mt-2 text-xs opacity-80">
              累积积分可兑换会员、卡片等多种奖励
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => navigate('/points/exchange')}
              className="inline-flex items-center justify-center gap-2 h-12 px-4 rounded-2xl border border-white/40 bg-white/15 text-white font-semibold backdrop-blur-md hover:bg-white/25 transition"
            >
              <GiftOutlined /> 积分兑换
            </button>
            <button
              type="button"
              onClick={() => navigate('/points/history')}
              className="inline-flex items-center justify-center gap-2 h-12 px-4 rounded-2xl border border-white/40 bg-white/15 text-white font-semibold backdrop-blur-md hover:bg-white/25 transition"
            >
              <HistoryOutlined /> 积分明细
            </button>
          </div>
        </div>
      </div>

      {/* Daily check-in */}
      <CheckinPanel
        calendar={calendar}
        calendarMonth={calendarMonth}
        checkinLoading={checkinLoading}
        onCheckin={handleCheckin}
        onShiftMonth={shiftMonth}
        currentMonth={currentShanghaiMonth()}
        leadingPadding={leadingPadding}
      />

      {/* Daily tasks */}
      <Card
        style={{ borderRadius: 20 }}
        title={
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-base font-semibold">每日任务</span>
            <Text type="secondary" style={{ fontSize: 12 }}>
              本日 · {tasks?.daily_period} · 0:00 自动刷新
            </Text>
          </div>
        }
      >
        <div className="space-y-3">
          {tasks?.daily_tasks && tasks.daily_tasks.length > 0 ? (
            tasks.daily_tasks.map((task) => (
              <TaskRow
                key={task.slug}
                task={task}
                onClaim={handleClaim}
                loading={taskLoadingSlug === task.slug}
              />
            ))
          ) : (
            <div className="rounded-2xl bg-[var(--apple-light-gray)] py-6 text-center text-sm text-[var(--apple-text-secondary)]">
              暂无每日任务
            </div>
          )}
        </div>
      </Card>

      {/* Weekly tasks */}
      <Card
        style={{ borderRadius: 20 }}
        title={
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-base font-semibold">每周任务</span>
            <Text type="secondary" style={{ fontSize: 12 }}>
              本周 · {tasks?.weekly_period} · 每周一 0:00 自动刷新
            </Text>
          </div>
        }
      >
        <div className="space-y-3">
          {tasks?.weekly_tasks && tasks.weekly_tasks.length > 0 ? (
            tasks.weekly_tasks.map((task) => (
              <TaskRow
                key={task.slug}
                task={task}
                onClaim={handleClaim}
                loading={taskLoadingSlug === task.slug}
              />
            ))
          ) : (
            <div className="rounded-2xl bg-[var(--apple-light-gray)] py-6 text-center text-sm text-[var(--apple-text-secondary)]">
              暂无每周任务
            </div>
          )}
        </div>
      </Card>

      {/* Newbie tasks */}
      <Card
        style={{ borderRadius: 20 }}
        title={
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-base font-semibold">新手任务</span>
            <Text type="secondary" style={{ fontSize: 12 }}>
              完成一次性任务获得引导奖励
            </Text>
          </div>
        }
      >
        <div className="space-y-3">
          {tasks?.newbie_tasks && tasks.newbie_tasks.length > 0 ? (
            tasks.newbie_tasks.map((task) => (
              <TaskRow
                key={task.slug}
                task={task}
                onClaim={handleClaim}
                loading={taskLoadingSlug === task.slug}
              />
            ))
          ) : (
            <div className="rounded-2xl bg-[var(--apple-light-gray)] py-6 text-center text-sm text-[var(--apple-text-secondary)]">
              暂无新手任务
            </div>
          )}
        </div>
      </Card>
    </div>
  )
}

interface TaskRowProps {
  task: Task
  onClaim: (slug: string) => void
  loading: boolean
}

function TaskRow({ task, onClaim, loading }: TaskRowProps) {
  const percent = Math.min(100, Math.round((task.progress / Math.max(1, task.target)) * 100))
  const canClaim = task.progress >= task.target && !task.claimed
  return (
    <div className="rounded-2xl bg-[var(--apple-light-gray)] p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-[var(--apple-text)]">{task.title}</span>
            <Tag color="blue" style={{ borderRadius: 6 }}>
              +{task.points} 积分
            </Tag>
            {task.claimed && (
              <Tag icon={<CheckCircleFilled />} color="success" style={{ borderRadius: 6 }}>
                已领取
              </Tag>
            )}
          </div>
          {task.description && (
            <div className="mt-1 text-xs text-[var(--apple-text-secondary)]">{task.description}</div>
          )}
        </div>
        <Button
          size="middle"
          type={canClaim ? 'primary' : 'default'}
          disabled={!canClaim}
          loading={loading}
          onClick={() => onClaim(task.slug)}
          style={{ minWidth: 88 }}
        >
          {task.claimed ? '已领取' : canClaim ? '立即领取' : '未达成'}
        </Button>
      </div>
      <div className="mt-2 flex items-center gap-2">
        <Progress
          percent={percent}
          showInfo={false}
          size="small"
          strokeColor={canClaim ? '#34C759' : 'var(--apple-blue)'}
          className="flex-1"
        />
        <span className="text-xs text-[var(--apple-text-tertiary)]">
          {Math.min(task.progress, task.target)}/{task.target}
        </span>
      </div>
    </div>
  )
}
