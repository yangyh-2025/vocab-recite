import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Card, Form, Input, Button, message, Image, Typography } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { api, CaptchaResponse } from '../lib/api'

const { Title } = Typography

interface ForgotFormValues {
  email: string
  captcha_code: string
  code: string
  new_password: string
  confirm_password: string
}

export default function ForgotPassword() {
  const navigate = useNavigate()
  const [form] = Form.useForm<ForgotFormValues>()
  const [submitting, setSubmitting] = useState(false)
  const [sending, setSending] = useState(false)
  const [countdown, setCountdown] = useState(0)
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
    void loadCaptcha()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (countdown <= 0) return
    const t = window.setTimeout(() => setCountdown((c) => c - 1), 1000)
    return () => window.clearTimeout(t)
  }, [countdown])

  const handleSendCode = async () => {
    try {
      await form.validateFields(['email', 'captcha_code'])
      const email = form.getFieldValue('email')
      const captcha_code = form.getFieldValue('captcha_code')
      if (!captcha) {
        message.warning('图形验证码加载中，请稍候')
        return
      }
      setSending(true)
      await api.post('/api/auth/send-code', {
        email,
        purpose: 'reset_password',
        captcha_session: captcha.session_id,
        captcha_code,
      })
      message.success('验证码已发送，请查收邮箱')
      setCountdown(60)
    } catch (err: any) {
      if (err?.errorFields) return
      message.error(err?.response?.data?.detail || err?.message || '发送失败')
      await loadCaptcha()
    } finally {
      setSending(false)
    }
  }

  const handleSubmit = async (values: ForgotFormValues) => {
    setSubmitting(true)
    try {
      await api.post('/api/auth/reset-password', {
        email: values.email.trim(),
        code: values.code.trim(),
        new_password: values.new_password,
      })
      message.success('密码已重置，请登录')
      navigate('/login', { replace: true })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '重置失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--apple-bg)] px-4 py-10">
      <div className="w-full" style={{ maxWidth: 420 }}>
        <div className="mb-6 text-center">
          <Title level={2} style={{ margin: 0, fontWeight: 600, letterSpacing: '-0.5px' }}>
            重置密码
          </Title>
          <p className="mt-2 text-sm text-[var(--apple-text-secondary)]">
            通过邮箱验证码找回你的密码
          </p>
        </div>

        <Card style={{ borderRadius: 20 }} bodyStyle={{ padding: 28 }}>
          <Form<ForgotFormValues>
            form={form}
            layout="vertical"
            onFinish={handleSubmit}
            requiredMark={false}
            size="large"
          >
            <Form.Item
              label="邮箱"
              name="email"
              rules={[
                { required: true, message: '请输入邮箱' },
                { type: 'email', message: '邮箱格式不正确' },
              ]}
            >
              <Input placeholder="注册时使用的邮箱" autoComplete="email" />
            </Form.Item>

            <Form.Item label="图形验证码" required>
              <div className="flex items-center gap-2">
                <Form.Item
                  name="captcha_code"
                  noStyle
                  rules={[{ required: true, message: '请输入图形验证码' }]}
                >
                  <Input placeholder="图形验证码" maxLength={6} />
                </Form.Item>
                <div
                  className="flex h-11 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl bg-[var(--apple-light-gray)]"
                  style={{ width: 120 }}
                  onClick={loadCaptcha}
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
                    <ReloadOutlined spin={captchaLoading} style={{ color: '#86868B' }} />
                  )}
                </div>
              </div>
            </Form.Item>

            <Form.Item label="邮箱验证码" required>
              <div className="flex items-center gap-2">
                <Form.Item
                  name="code"
                  noStyle
                  rules={[
                    { required: true, message: '请输入邮箱验证码' },
                    { pattern: /^\d{6}$/, message: '请输入 6 位数字验证码' },
                  ]}
                >
                  <Input placeholder="6 位数字验证码" maxLength={6} />
                </Form.Item>
                <Button
                  onClick={handleSendCode}
                  loading={sending}
                  disabled={countdown > 0}
                  style={{ width: 120, flexShrink: 0 }}
                >
                  {countdown > 0 ? `${countdown}s` : '获取验证码'}
                </Button>
              </div>
            </Form.Item>

            <Form.Item
              label="新密码"
              name="new_password"
              rules={[
                { required: true, message: '请输入新密码' },
                { min: 6, message: '密码至少 6 位' },
              ]}
            >
              <Input.Password placeholder="至少 6 位" autoComplete="new-password" />
            </Form.Item>

            <Form.Item
              label="确认新密码"
              name="confirm_password"
              dependencies={['new_password']}
              rules={[
                { required: true, message: '请再次输入密码' },
                ({ getFieldValue }) => ({
                  validator(_, value) {
                    if (!value || getFieldValue('new_password') === value) {
                      return Promise.resolve()
                    }
                    return Promise.reject(new Error('两次输入的密码不一致'))
                  },
                }),
              ]}
            >
              <Input.Password placeholder="请再次输入新密码" autoComplete="new-password" />
            </Form.Item>

            <Form.Item style={{ marginBottom: 0, marginTop: 24 }}>
              <Button
                type="primary"
                htmlType="submit"
                block
                size="large"
                loading={submitting}
                style={{ height: 48, fontSize: 16, fontWeight: 600 }}
              >
                重置密码
              </Button>
            </Form.Item>
          </Form>

          <div className="mt-6 text-center text-sm">
            <Link to="/login" className="text-[var(--apple-text-secondary)] hover:text-[var(--apple-blue)]">
              ← 返回登录
            </Link>
          </div>
        </Card>
      </div>
    </div>
  )
}
