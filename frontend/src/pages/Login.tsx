import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Card, Form, Input, Button, message, Image, Typography } from 'antd'
import { LockOutlined, UserOutlined, ReloadOutlined } from '@ant-design/icons'
import { api, CaptchaResponse, TokenResponse } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'

const { Title } = Typography

interface LoginFormValues {
  identifier: string
  password: string
  captcha_code?: string
}

export default function Login() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const auth = useAuth()
  const [form] = Form.useForm<LoginFormValues>()
  const [submitting, setSubmitting] = useState(false)
  const [needCaptcha, setNeedCaptcha] = useState(false)
  const [captcha, setCaptcha] = useState<CaptchaResponse | null>(null)
  const [captchaLoading, setCaptchaLoading] = useState(false)

  const loadCaptcha = async () => {
    setCaptchaLoading(true)
    try {
      const res = await api.get<CaptchaResponse>('/api/auth/captcha')
      setCaptcha(res.data)
      form.setFieldValue('captcha_code', '')
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '获取验证码失败')
    } finally {
      setCaptchaLoading(false)
    }
  }

  useEffect(() => {
    if (needCaptcha && !captcha) {
      void loadCaptcha()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [needCaptcha])

  const handleSubmit = async (values: LoginFormValues) => {
    setSubmitting(true)
    try {
      const payload: Record<string, unknown> = {
        identifier: values.identifier.trim(),
        password: values.password,
      }
      if (needCaptcha && captcha) {
        payload.captcha_session = captcha.session_id
        payload.captcha_code = (values.captcha_code || '').trim()
      }
      const res = await api.post<TokenResponse>('/api/auth/login', payload)
      auth.login(res.data.access_token, res.data.user)
      message.success('登录成功')
      const redirect = searchParams.get('redirect') || '/'
      navigate(redirect, { replace: true })
    } catch (err: any) {
      const detail: string = err?.response?.data?.detail || err?.message || '登录失败'
      if (err?.response?.status === 401 && detail.includes('图形验证码')) {
        setNeedCaptcha(true)
        await loadCaptcha()
        message.warning('请输入图形验证码后重新登录')
      } else {
        if (needCaptcha) await loadCaptcha()
        message.error(detail)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--apple-bg)] px-4 py-10">
      <div className="w-full" style={{ maxWidth: 420 }}>
        <div className="mb-6 text-center">
          <Title level={2} style={{ margin: 0, fontWeight: 600, letterSpacing: '-0.5px' }}>
            文中背单词
          </Title>
          <p className="mt-2 text-sm text-[var(--apple-text-secondary)]">
            欢迎回来，继续你的英语学习之旅
          </p>
        </div>

        <Card style={{ borderRadius: 20 }} bodyStyle={{ padding: 28 }}>
          <Form<LoginFormValues>
            form={form}
            layout="vertical"
            onFinish={handleSubmit}
            requiredMark={false}
            size="large"
          >
            <Form.Item
              label="账号"
              name="identifier"
              rules={[{ required: true, message: '请输入用户名 / 邮箱 / 手机号' }]}
            >
              <Input
                prefix={<UserOutlined style={{ color: '#A1A1A6' }} />}
                placeholder="用户名 / 邮箱 / 手机号"
                autoComplete="username"
              />
            </Form.Item>

            <Form.Item
              label="密码"
              name="password"
              rules={[{ required: true, message: '请输入密码' }]}
            >
              <Input.Password
                prefix={<LockOutlined style={{ color: '#A1A1A6' }} />}
                placeholder="请输入密码"
                autoComplete="current-password"
              />
            </Form.Item>

            {needCaptcha && (
              <Form.Item
                label="图形验证码"
                name="captcha_code"
                rules={[{ required: true, message: '请输入图形验证码' }]}
              >
                <div className="flex items-center gap-2">
                  <Input placeholder="请输入图形验证码" maxLength={6} />
                  <div
                    className="flex h-11 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl bg-[var(--apple-light-gray)]"
                    style={{ width: 110 }}
                    onClick={loadCaptcha}
                    title="点击刷新"
                  >
                    {captcha ? (
                      <Image
                        src={captcha.image_base64}
                        preview={false}
                        height={44}
                        width={110}
                        style={{ objectFit: 'cover', borderRadius: 12 }}
                      />
                    ) : (
                      <ReloadOutlined spin={captchaLoading} style={{ color: '#86868B' }} />
                    )}
                  </div>
                </div>
              </Form.Item>
            )}

            <Form.Item style={{ marginTop: 24, marginBottom: 0 }}>
              <Button
                type="primary"
                htmlType="submit"
                block
                size="large"
                loading={submitting}
                style={{ height: 48, fontSize: 16, fontWeight: 600 }}
              >
                登录
              </Button>
            </Form.Item>
          </Form>

          <div className="mt-6 flex items-center justify-between text-sm">
            <Link
              to="/register"
              className="text-[var(--apple-blue)] hover:opacity-80"
            >
              还没有账号？立即注册
            </Link>
            <Link
              to="/forgot-password"
              className="text-[var(--apple-text-secondary)] hover:text-[var(--apple-blue)]"
            >
              忘记密码？
            </Link>
          </div>
        </Card>

        <div className="mt-6 text-center text-xs text-[var(--apple-text-tertiary)]">
          登录即表示同意《用户协议》与《隐私政策》
        </div>
      </div>
    </div>
  )
}
