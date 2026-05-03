import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Image, Input, message } from 'antd'
import { LeftOutlined, ReloadOutlined } from '@ant-design/icons'
import { api, CaptchaResponse } from '../../lib/api'

export function useCaptcha() {
  const [captcha, setCaptcha] = useState<CaptchaResponse | null>(null)
  const [loading, setLoading] = useState(false)

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const res = await api.get<CaptchaResponse>('/api/auth/captcha')
      setCaptcha(res.data)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '图形验证码加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  return { captcha, loading, refresh }
}

export function useSendCode() {
  const [cooldown, setCooldown] = useState(0)
  const timerRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (timerRef.current) {
        window.clearInterval(timerRef.current)
        timerRef.current = null
      }
    }
  }, [])

  const start = (seconds = 60) => {
    setCooldown(seconds)
    if (timerRef.current) window.clearInterval(timerRef.current)
    timerRef.current = window.setInterval(() => {
      setCooldown((s) => {
        if (s <= 1) {
          if (timerRef.current) {
            window.clearInterval(timerRef.current)
            timerRef.current = null
          }
          return 0
        }
        return s - 1
      })
    }, 1000)
  }

  return { cooldown, start }
}

interface CaptchaInputProps {
  captcha: CaptchaResponse | null
  loading: boolean
  onRefresh: () => void
  value: string
  onChange: (v: string) => void
}

export function CaptchaInput({ captcha, loading, onRefresh, value, onChange }: CaptchaInputProps) {
  return (
    <div className="flex items-center gap-2">
      <Input
        placeholder="图形验证码"
        maxLength={6}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <div
        className="flex h-11 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl bg-[var(--apple-light-gray)]"
        style={{ width: 120 }}
        onClick={onRefresh}
        title="点击刷新"
      >
        {captcha ? (
          <Image
            src={captcha.image_base64}
            preview={false}
            height={44}
            width={120}
            style={{ objectFit: 'cover', borderRadius: 12 }}
          />
        ) : (
          <ReloadOutlined spin={loading} style={{ color: '#86868B' }} />
        )}
      </div>
    </div>
  )
}

interface SecurityPageShellProps {
  title: string
  subtitle?: string
  children: React.ReactNode
}

export function SecurityPageShell({ title, subtitle, children }: SecurityPageShellProps) {
  const navigate = useNavigate()
  return (
    <div className="page-fade-in mx-auto max-w-2xl space-y-4">
      <button
        type="button"
        onClick={() => navigate('/profile/security')}
        className="flex items-center gap-1 text-sm text-[var(--apple-blue)] hover:opacity-80"
      >
        <LeftOutlined style={{ fontSize: 12 }} />
        <span>返回</span>
      </button>

      <Card
        title={<span className="text-base font-semibold">{title}</span>}
        style={{ borderRadius: 20 }}
      >
        {subtitle && (
          <p className="mb-3 text-sm text-[var(--apple-text-secondary)]">{subtitle}</p>
        )}
        {children}
      </Card>
    </div>
  )
}
