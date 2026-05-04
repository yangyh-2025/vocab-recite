import { Link } from 'react-router-dom'
import { Button } from 'antd'
import { useIsMobile } from '../hooks/useIsMobile'

export default function LandingNav() {
  const isMobile = useIsMobile()

  return (
    <header className="glass sticky top-0 z-50 safe-area-top">
      <div className="mx-auto max-w-6xl px-4 md:px-6">
        <div className="flex h-14 items-center justify-between">
          <Link to="/" className="flex shrink-0 items-center gap-2">
            <img
              src="/logo.png"
              alt="文中背单词"
              className="h-8 w-auto object-contain"
            />
            <span className="text-base font-semibold tracking-wide text-[var(--apple-text)]">
              文中背单词
            </span>
          </Link>

          <div className="flex items-center gap-3">
            <Link
              to="/login"
              className="text-sm font-medium text-[var(--apple-text-secondary)] transition-colors hover:text-[var(--apple-blue)]"
            >
              登录
            </Link>
            {!isMobile && (
              <Link to="/register">
                <Button
                  type="primary"
                  className="rounded-xl px-5 text-sm font-semibold"
                >
                  免费注册
                </Button>
              </Link>
            )}
          </div>
        </div>
      </div>
    </header>
  )
}
