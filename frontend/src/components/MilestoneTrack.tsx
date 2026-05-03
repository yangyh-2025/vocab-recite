import { CheckOutlined } from '@ant-design/icons'

export interface Milestone {
  day: number
  reward: number
}

interface MilestoneTrackProps {
  currentStreak: number
  milestones?: Milestone[]
}

const DEFAULT_MILESTONES: Milestone[] = [
  { day: 3, reward: 500 },
  { day: 7, reward: 1000 },
  { day: 14, reward: 2000 },
  { day: 30, reward: 5000 },
]

export default function MilestoneTrack({
  currentStreak,
  milestones = DEFAULT_MILESTONES,
}: MilestoneTrackProps) {
  // Find the index of the next milestone (first one strictly greater than currentStreak)
  const nextIdx = milestones.findIndex((m) => m.day > currentStreak)
  // -1 means all completed
  const allCompleted = nextIdx === -1

  return (
    <div className="rounded-2xl bg-[var(--apple-light-gray)] p-4">
      <div className="mb-2 text-xs font-medium text-[var(--apple-text-secondary)]">
        签到连签奖励
      </div>
      <div className="flex items-start justify-between">
        {milestones.map((m, idx) => {
          const completed = currentStreak >= m.day
          const isNext = !allCompleted && idx === nextIdx
          // Node base
          let nodeClass =
            'flex items-center justify-center rounded-full text-white font-semibold transition'
          // Sizes (mobile / desktop)
          nodeClass += ' h-6 w-6 sm:h-7 sm:w-7 text-[10px] sm:text-xs'
          if (completed) {
            nodeClass += ' bg-[var(--apple-green)]'
          } else if (isNext) {
            nodeClass +=
              ' bg-[var(--apple-card-bg)] text-[var(--apple-blue)] ring-2 ring-[var(--apple-blue)]'
          } else {
            nodeClass += ' bg-[#D2D2D7] text-white'
          }

          // Connector to the next node
          const showConnector = idx < milestones.length - 1
          const connectorActive = currentStreak >= milestones[idx + 1]?.day
          const connectorCurrent =
            !allCompleted && idx + 1 === nextIdx && currentStreak >= m.day

          return (
            <div
              key={m.day}
              className="flex flex-1 flex-col items-center"
              style={{ position: 'relative' }}
            >
              <div className="flex w-full items-center">
                {/* Left spacer to center the node */}
                <div className="flex-1" />
                <div className={nodeClass}>
                  {completed ? (
                    <CheckOutlined style={{ fontSize: 12 }} />
                  ) : (
                    m.day
                  )}
                </div>
                <div className="flex-1 relative">
                  {showConnector && (
                    <div
                      className="absolute left-0 right-[-100%] top-1/2 h-0.5 -translate-y-1/2"
                      style={{
                        background: connectorActive
                          ? 'var(--apple-green)'
                          : connectorCurrent
                            ? 'var(--apple-blue)'
                            : '#D2D2D7',
                      }}
                    />
                  )}
                </div>
              </div>
              <div
                className={`mt-2 whitespace-nowrap text-center text-[10px] sm:text-xs ${
                  completed
                    ? 'text-[var(--apple-green)]'
                    : isNext
                      ? 'text-[var(--apple-blue)] font-semibold'
                      : 'text-[var(--apple-text-tertiary)]'
                }`}
              >
                <div>第{m.day}天</div>
                <div>+{m.reward}积分</div>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
