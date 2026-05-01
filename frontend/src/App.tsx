import { useState, useEffect } from 'react'
import { Routes, Route, Link, useLocation, useNavigate, Navigate, Outlet } from 'react-router-dom'
import { ConfigProvider, Dropdown, Tag, Avatar } from 'antd'
import type { MenuProps } from 'antd'
import {
  BookOutlined,
  HistoryOutlined,
  SearchOutlined,
  UserOutlined,
  CrownOutlined,
  LogoutOutlined,
} from '@ant-design/icons'
import { antdTheme } from './theme'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import { AdminAuthProvider } from './contexts/AdminAuthContext'
import { RequireAuth } from './components/RequireAuth'
import { RequireAdmin } from './components/RequireAdmin'
import Home from './pages/Home'
import ArticleView from './pages/ArticleView'
import History from './pages/History'
import DictionaryPage from './pages/DictionaryPage'
import Login from './pages/Login'
import Register from './pages/Register'
import ForgotPassword from './pages/ForgotPassword'
import Profile from './pages/Profile'
import Membership from './pages/Membership'
import AdminLogin from './pages/admin/AdminLogin'
import AdminLayout from './pages/admin/AdminLayout'
import AdminDashboard from './pages/admin/AdminDashboard'
import LLMConfig from './pages/admin/LLMConfig'
import EmailConfig from './pages/admin/EmailConfig'
import CaptchaConfig from './pages/admin/CaptchaConfig'
import AdminCachePreload from './pages/admin/AdminCachePreload'
import Codes from './pages/admin/Codes'
import Users from './pages/admin/Users'

const menuItems = [
  { key: '/', icon: BookOutlined, label: '单词库' },
  { key: '/dictionary', icon: SearchOutlined, label: '查词' },
  { key: '/history', icon: HistoryOutlined, label: '历史记录' },
]

function UserMenu() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  if (!user) return null

  const handleLogout = async () => {
    await logout()
    navigate('/login')
  }

  const items: MenuProps['items'] = [
    {
      key: 'profile',
      icon: <UserOutlined />,
      label: '个人资料',
      onClick: () => navigate('/profile'),
    },
    {
      key: 'membership',
      icon: <CrownOutlined />,
      label: '会员中心',
      onClick: () => navigate('/membership'),
    },
    { type: 'divider' },
    {
      key: 'logout',
      icon: <LogoutOutlined />,
      label: '退出登录',
      onClick: handleLogout,
    },
  ]

  const avatarText = user.avatar || '🐱'

  return (
    <div className="ml-auto flex items-center gap-2">
      {user.is_member ? (
        <Tag color="gold" className="!m-0 rounded-full px-2.5">
          PRO {user.member_days_left}天
        </Tag>
      ) : (
        <Link to="/membership">
          <Tag className="!m-0 cursor-pointer rounded-full px-2.5">未开通</Tag>
        </Link>
      )}
      <Dropdown menu={{ items }} placement="bottomRight" trigger={['click']}>
        <button className="flex items-center gap-2 rounded-xl px-2 py-1 text-sm transition-all duration-200 hover:bg-[rgba(0,0,0,0.04)]">
          <Avatar
            size={28}
            style={{
              backgroundColor: 'rgba(0,122,255,0.1)',
              color: 'var(--apple-blue)',
              fontSize: 16,
            }}
          >
            {avatarText}
          </Avatar>
          <span className="hidden font-medium text-[var(--apple-text)] md:inline">
            {user.username}
          </span>
        </button>
      </Dropdown>
    </div>
  )
}

function DesktopNav({ currentPath }: { currentPath: string }) {
  return (
    <header className="glass sticky top-0 z-50 safe-area-top">
      <div className="mx-auto max-w-6xl px-4 md:px-6">
        <div className="flex h-14 items-center">
          <Link to="/" className="mr-8 shrink-0">
            <span className="text-lg font-semibold tracking-tight text-[var(--apple-text)]">
              文章背词
            </span>
          </Link>

          <nav className="flex items-center gap-1">
            {menuItems.map((item) => {
              const active = item.key === currentPath
              return (
                <Link
                  key={item.key}
                  to={item.key}
                  className={`
                    flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition-all duration-200
                    ${
                      active
                        ? 'bg-[rgba(0,122,255,0.08)] text-[var(--apple-blue)]'
                        : 'text-[var(--apple-text-secondary)] hover:bg-[rgba(0,0,0,0.04)] hover:text-[var(--apple-text)]'
                    }
                  `}
                >
                  <item.icon style={{ fontSize: 16 }} />
                  <span>{item.label}</span>
                </Link>
              )
            })}
          </nav>

          <UserMenu />
        </div>
      </div>
    </header>
  )
}

function MobileTabBar({ currentPath }: { currentPath: string }) {
  const navigate = useNavigate()

  return (
    <div className="mobile-tab-bar md:hidden">
      {menuItems.map((item) => {
        const active = item.key === currentPath
        return (
          <button
            key={item.key}
            className={`mobile-tab-bar-item ${active ? 'active' : ''}`}
            onClick={() => navigate(item.key)}
          >
            <span className="icon">
              <item.icon />
            </span>
            <span>{item.label}</span>
          </button>
        )
      })}
    </div>
  )
}

function MainLayout() {
  const location = useLocation()
  const [isMobile, setIsMobile] = useState(false)

  useEffect(() => {
    const checkMobile = () => setIsMobile(window.innerWidth < 768)
    checkMobile()
    window.addEventListener('resize', checkMobile)
    return () => window.removeEventListener('resize', checkMobile)
  }, [])

  return (
    <div className="flex min-h-screen flex-col bg-[var(--apple-bg)]">
      <DesktopNav currentPath={location.pathname} />

      <div className="glass sticky top-0 z-40 md:hidden safe-area-top">
        <div className="flex h-12 items-center justify-between px-4">
          <span className="text-base font-semibold tracking-tight text-[var(--apple-text)]">
            {menuItems.find((i) => i.key === location.pathname)?.label || '文章背词'}
          </span>
          <UserMenu />
        </div>
      </div>

      <main className="flex-1 px-4 py-4 md:px-6 md:py-6">
        <div className="mx-auto max-w-6xl page-fade-in">
          <Outlet />
        </div>
      </main>

      {isMobile && <div className="h-16 md:hidden" />}

      <MobileTabBar currentPath={location.pathname} />
    </div>
  )
}

function App() {
  return (
    <ConfigProvider theme={antdTheme}>
      <AuthProvider>
        <AdminAuthProvider>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/forgot-password" element={<ForgotPassword />} />

            <Route element={<MainLayout />}>
              <Route path="/dictionary" element={<DictionaryPage />} />
            </Route>

            <Route element={<RequireAuth><MainLayout /></RequireAuth>}>
              <Route path="/" element={<Home />} />
              <Route path="/history" element={<History />} />
              <Route path="/article/:id" element={<ArticleView />} />
              <Route path="/profile" element={<Profile />} />
              <Route path="/membership" element={<Membership />} />
            </Route>

            <Route path="/admin/login" element={<AdminLogin />} />
            <Route path="/admin" element={<RequireAdmin><AdminLayout /></RequireAdmin>}>
              <Route index element={<AdminDashboard />} />
              <Route path="llm" element={<LLMConfig />} />
              <Route path="email" element={<EmailConfig />} />
              <Route path="captcha" element={<CaptchaConfig />} />
              <Route path="cache" element={<AdminCachePreload />} />
              <Route path="codes" element={<Codes />} />
              <Route path="users" element={<Users />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AdminAuthProvider>
      </AuthProvider>
    </ConfigProvider>
  )
}

export default App
