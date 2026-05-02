import { Tag } from 'antd'
import { Link } from 'react-router-dom'
import { ThunderboltOutlined } from '@ant-design/icons'

function format(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(n % 1_000 === 0 ? 0 : 1)}K`
  return String(n)
}

export default function PointsBadge({ points }: { points: number }) {
  return (
    <Link to="/points">
      <Tag color="blue" className="!m-0 cursor-pointer rounded-full px-2.5 flex items-center gap-1">
        <ThunderboltOutlined />
        <span>{format(points)}</span>
      </Tag>
    </Link>
  )
}
