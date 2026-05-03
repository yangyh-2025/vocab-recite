import { CalendarOutlined, CheckOutlined, FireOutlined, LeftOutlined, RightOutlined } from '@ant-design/icons'
import MilestoneTrack from './MilestoneTrack'

export interface CalendarDay {
  date: string
  checked: boolean
  points_granted: number
  is_streak_bonus: boolean
  is_today: boolean
  is_future: boolean
}

export interface CheckinCalendar {
  month: string
  today: string
  days: CalendarDay[]
  current_streak: number
  checked_in_today: boolean
  today_reward_points: number
  next_streak_bonus: number | null
  days_to_next_bonus: number | null
}

interface CheckinPanelProps {
  calendar: CheckinCalendar | null
  calendarMonth: string
  checkinLoading: boolean
  onCheckin: () => void
  onShiftMonth: (delta: number) => void
  currentMonth: string
  leadingPadding: number[]
}

function formatMonth(ym: string): string {
  const [y, m] = ym.split('-')
  return `${y}年${parseInt(m, 10)}月`
}

export default function CheckinPanel({
  calendar,
  calendarMonth,
  checkinLoading,
  onCheckin,
  onShiftMonth,
  currentMonth,
  leadingPadding,
}: CheckinPanelProps) {
  const checkedCount = calendar?.days.filter((d) => d.checked).length ?? 0
  const streak = calendar?.current_streak ?? 0
  const checkedInToday = calendar?.checked_in_today ?? false
  const daysToNext = calendar?.days_to_next_bonus ?? null
  const nextMilestone = calendar?.next_streak_bonus ?? null

  return (
    <div
      className="rounded-2xl bg-[var(--apple-card-bg)] p-4 sm:p-5"
      style={{ boxShadow: 'var(--apple-shadow-md)' }}
    >
      <div className="mb-3 flex items-center gap-2 text-base font-semibold">
        <CalendarOutlined /> 每日签到
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,1fr)_300px] md:gap-6">
        {/* LEFT: Calendar */}
        <div>
          {/* Month switcher */}
          <div className="mb-3 flex items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => onShiftMonth(-1)}
              className="flex h-7 w-7 items-center justify-center rounded-full text-[var(--apple-text-secondary)] hover:bg-[#F2F2F7]"
            >
              <LeftOutlined />
            </button>
            <span className="text-sm font-medium">{formatMonth(calendarMonth)}</span>
            <button
              type="button"
              onClick={() => onShiftMonth(1)}
              disabled={calendarMonth >= currentMonth}
              className="flex h-7 w-7 items-center justify-center rounded-full text-[var(--apple-text-secondary)] hover:bg-[#F2F2F7] disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <RightOutlined />
            </button>
          </div>

          <div className="mx-auto aspect-square w-full max-w-md">
            <div className="grid h-full grid-cols-7 grid-rows-[auto_repeat(6,1fr)] gap-1 sm:gap-1.5">
              {['一', '二', '三', '四', '五', '六', '日'].map((d) => (
                <div
                  key={d}
                  className="flex items-center justify-center text-[10px] text-[var(--apple-text-tertiary)] sm:text-xs"
                >
                  {d}
                </div>
              ))}
              {leadingPadding.map((i) => (
                <div key={`pad-${i}`} />
              ))}
              {calendar?.days.map((day) => <CalendarCell key={day.date} day={day} />)}
            </div>
          </div>
        </div>

        {/* RIGHT: Status panel */}
        <div className="flex flex-col gap-4">
          <div>
            <div className="flex items-baseline gap-2">
              <span className="text-3xl font-bold text-[var(--apple-blue)] leading-none">
                {streak}
              </span>
              <span className="text-sm text-[var(--apple-text-secondary)]">天连续签到</span>
              {streak >= 3 && <FireOutlined style={{ color: '#FF9500', fontSize: 18 }} />}
            </div>
            <div className="mt-1 text-xs text-[var(--apple-text-secondary)]">
              本月已签 {checkedCount} 次
            </div>
          </div>

          <button
            type="button"
            onClick={onCheckin}
            disabled={checkedInToday || checkinLoading}
            className={`flex w-full h-14 items-center justify-center rounded-2xl text-base font-semibold transition ${
              checkedInToday
                ? 'bg-[var(--apple-border)] text-[var(--apple-text-tertiary)] cursor-not-allowed'
                : 'bg-[var(--apple-blue)] text-white hover:opacity-90 active:scale-[0.99]'
            }`}
          >
            {checkinLoading
              ? '签到中...'
              : checkedInToday
                ? '今日已签到'
                : `立即签到 +${calendar?.today_reward_points ?? 0}积分`}
          </button>

          <MilestoneTrack currentStreak={streak} />

          {!checkedInToday && nextMilestone && daysToNext != null && daysToNext > 0 && (
            <div className="rounded-xl bg-[var(--apple-light-gray)] p-3 text-center text-xs text-[var(--apple-text-secondary)]">
              再签 <span className="font-semibold text-[var(--apple-blue)]">{daysToNext}</span> 天可获得连签积分奖励
            </div>
          )}
          {checkedInToday && (
            <div className="rounded-xl bg-[var(--apple-light-gray)] p-3 text-center text-xs text-[var(--apple-text-secondary)]">
              今日已签到，明天再来
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function CalendarCell({ day }: { day: CalendarDay }) {
  const dayNum = parseInt(day.date.slice(-2), 10)
  let bg = 'bg-[var(--apple-light-gray)]'
  let textColor = 'text-[var(--apple-text)]'
  let icon: React.ReactNode = null
  const ringClass = day.is_today ? 'ring-2 ring-[var(--apple-blue)]' : ''
  const milestoneBorder = day.is_streak_bonus && day.checked ? 'border-2 border-[#FF9500]' : ''

  if (day.is_future) {
    bg = 'bg-[var(--apple-light-gray)] opacity-60'
    textColor = 'text-[var(--apple-text-tertiary)]'
  } else if (day.checked) {
    bg = 'bg-[var(--apple-blue)]'
    textColor = 'text-white'
    icon = <CheckOutlined style={{ fontSize: 9 }} />
  }

  return (
    <div
      className={`flex flex-col items-center justify-center rounded-lg ${bg} ${textColor} ${ringClass} ${milestoneBorder}`}
    >
      <div className="text-sm font-medium leading-tight sm:text-base">{dayNum}</div>
      {icon}
      {day.checked && day.points_granted > 0 && (
        <div className="text-[10px] leading-none sm:text-xs">+{day.points_granted}分</div>
      )}
    </div>
  )
}
