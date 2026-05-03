import { memo } from 'react'

export type SegmentedItem = {
  key: string
  label: string
  count?: number
}

type Props = {
  items: SegmentedItem[]
  value: string
  onChange: (key: string) => void
  className?: string
}

/**
 * iOS-style segmented control (capsule).
 * - Mobile: full-width
 * - Desktop: inline-flex
 */
function SegmentedControl({ items, value, onChange, className = '' }: Props) {
  return (
    <div
      role="tablist"
      className={`inline-flex w-full gap-1 rounded-2xl bg-[var(--apple-light-gray)] p-1 md:w-auto md:inline-flex ${className}`}
    >
      {items.map((item) => {
        const active = item.key === value
        return (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(item.key)}
            className={`flex-1 rounded-xl px-4 py-2 text-sm font-medium transition-all ${
              active
                ? 'bg-[var(--apple-card-bg)] text-[var(--apple-text)] shadow-[0_1px_3px_rgba(0,0,0,0.08)]'
                : 'text-[var(--apple-text-secondary)]'
            }`}
          >
            <span>{item.label}</span>
            {typeof item.count === 'number' && (
              <span className="ml-1 text-xs opacity-70">{item.count}</span>
            )}
          </button>
        )
      })}
    </div>
  )
}

export default memo(SegmentedControl)
