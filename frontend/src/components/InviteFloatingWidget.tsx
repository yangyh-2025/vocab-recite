import { useState, useEffect } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { CloseOutlined, GiftOutlined } from '@ant-design/icons'
import { useAuth } from '../contexts/AuthContext'

const STORAGE_KEY = 'invite_widget_dismissed_until'
const HIDE_DURATION_MS = 60 * 60 * 1000

function isDismissed(): boolean {
  const raw = localStorage.getItem(STORAGE_KEY)
  if (!raw) return false
  const until = Number(raw)
  if (!Number.isFinite(until)) return false
  return until > Date.now()
}

export default function InviteFloatingWidget() {
  const { user } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [visible, setVisible] = useState(false)
  const [isMobile, setIsMobile] = useState(false)

  useEffect(() => {
    setVisible(!isDismissed())
  }, [location.pathname])

  useEffect(() => {
    const check = () => setIsMobile(window.innerWidth < 768)
    check()
    window.addEventListener('resize', check)
    return () => window.removeEventListener('resize', check)
  }, [])

  if (!user) return null
  if (location.pathname === '/membership') return null
  if (!visible) return null

  const handleClose = (e: React.MouseEvent) => {
    e.stopPropagation()
    localStorage.setItem(
      STORAGE_KEY,
      String(Date.now() + HIDE_DURATION_MS),
    )
    setVisible(false)
  }

  const handleClick = () => navigate('/membership')

  if (isMobile) {
    return (
      <button
        type="button"
        onClick={handleClick}
        className="fixed bottom-24 right-4 z-40 flex h-14 w-14 items-center justify-center rounded-full text-white shadow-lg active:scale-95"
        style={{
          background: 'linear-gradient(135deg, #FFB347 0%, #FF8C42 100%)',
        }}
        aria-label="邀请好友各得 14 天 PRO"
      >
        <span
          onClick={handleClose}
          className="absolute -top-1 -right-1 flex h-5 w-5 items-center justify-center rounded-full bg-white/95 text-[10px] text-[#FF8C42] shadow"
        >
          <CloseOutlined />
        </span>
        <div className="flex flex-col items-center leading-none">
          <GiftOutlined style={{ fontSize: 18 }} />
          <span className="mt-0.5 text-[10px] font-semibold">14天</span>
        </div>
      </button>
    )
  }

  return (
    <div
      className="fixed right-3 top-1/2 z-40 hidden -translate-y-1/2 md:block"
      role="complementary"
    >
      <div
        className="relative w-[200px] cursor-pointer overflow-hidden rounded-2xl px-4 py-3 text-white shadow-lg transition-transform hover:-translate-y-0.5"
        style={{
          background: 'linear-gradient(135deg, #FFB347 0%, #FF8C42 100%)',
        }}
        onClick={handleClick}
      >
        <button
          type="button"
          onClick={handleClose}
          className="absolute right-2 top-2 flex h-5 w-5 items-center justify-center rounded-full bg-white/30 text-white hover:bg-white/50"
          aria-label="关闭"
        >
          <CloseOutlined style={{ fontSize: 10 }} />
        </button>
        <div className="flex items-center gap-2">
          <GiftOutlined style={{ fontSize: 22 }} />
          <div className="text-sm font-semibold leading-tight">
            邀请好友
            <br />
            各得 14 天 PRO
          </div>
        </div>
        <div className="mt-2 inline-block rounded-full bg-white/25 px-2.5 py-0.5 text-xs font-medium">
          查看详情 →
        </div>
      </div>
    </div>
  )
}
