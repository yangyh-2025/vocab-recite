import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Card,
  Form,
  Input,
  Button,
  Checkbox,
  message,
  Image,
  Typography,
  Modal,
} from 'antd'
import { GiftOutlined, ReloadOutlined } from '@ant-design/icons'
import { api, CaptchaResponse, TokenResponse } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'

const { Title } = Typography

interface RegisterFormValues {
  phone: string
  email: string
  password: string
  captcha_code: string
  code: string
  invite_code?: string
  agree_terms: boolean
}

export default function Register() {
  const navigate = useNavigate()
  const auth = useAuth()
  const [searchParams] = useSearchParams()
  const [form] = Form.useForm<RegisterFormValues>()
  const [submitting, setSubmitting] = useState(false)
  const [captcha, setCaptcha] = useState<CaptchaResponse | null>(null)
  const [captchaLoading, setCaptchaLoading] = useState(false)
  const [sending, setSending] = useState(false)
  const [countdown, setCountdown] = useState(0)
  const [termsOpen, setTermsOpen] = useState<null | 'terms' | 'privacy'>(null)
  const [hasInviteCode, setHasInviteCode] = useState(false)

  const refFromUrl = useMemo(() => {
    const raw = searchParams.get('ref')
    return raw ? raw.trim().toUpperCase() : ''
  }, [searchParams])

  useEffect(() => {
    if (refFromUrl) {
      form.setFieldValue('invite_code', refFromUrl)
      setHasInviteCode(true)
    }
  }, [refFromUrl, form])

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
      const email = form.getFieldValue('email')
      const captcha_code = form.getFieldValue('captcha_code')
      await form.validateFields(['email', 'captcha_code'])
      if (!captcha) {
        message.warning('图形验证码加载中，请稍候')
        return
      }
      setSending(true)
      await api.post('/api/auth/send-code', {
        email,
        purpose: 'register',
        captcha_session: captcha.session_id,
        captcha_code,
      })
      Modal.info({
        title: '验证码已发送',
        content: `验证码已发送到邮箱 ${email}，请查收。`,
      })
      setCountdown(60)
    } catch (err: any) {
      if (err?.errorFields) return
      const detail = err?.response?.data?.detail || err?.message || '发送失败'
      message.error(detail)
      await loadCaptcha()
    } finally {
      setSending(false)
    }
  }

  const handleSubmit = async (values: RegisterFormValues) => {
    if (!captcha) return
    setSubmitting(true)
    try {
      const inviteCode = values.invite_code?.trim().toUpperCase()
      const payload: Record<string, unknown> = {
        email: values.email.trim(),
        phone: values.phone.trim(),
        password: values.password,
        code: values.code.trim(),
        captcha_session: captcha.session_id,
        captcha_code: values.captcha_code.trim(),
        agree_terms: values.agree_terms,
      }
      if (inviteCode) {
        payload.invite_code = inviteCode
      }
      const res = await api.post<TokenResponse>('/api/auth/register', payload)
      auth.login(res.data.access_token, res.data.user)
      message.success(
        inviteCode
          ? '注册成功！您与邀请人各得 14 天 PRO 会员'
          : '注册成功！赠送 7 天会员体验',
      )
      navigate('/', { replace: true })
    } catch (err: any) {
      const detail = err?.response?.data?.detail || err?.message || '注册失败'
      message.error(detail)
      await loadCaptcha()
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--apple-bg)] px-4 py-10">
      <div className="w-full" style={{ maxWidth: 480 }}>
        <div className="mb-6 text-center">
          <Title level={2} style={{ margin: 0, fontWeight: 600, letterSpacing: '-0.5px' }}>
            创建账号
          </Title>
          <p className="mt-2 text-sm text-[var(--apple-text-secondary)]">
            {hasInviteCode
              ? '使用邀请码注册，您与邀请人各得 14 天 PRO 会员'
              : '注册即赠送 7 天 PRO 会员体验'}
          </p>
        </div>

        {hasInviteCode && (
          <div
            className="mb-4 flex items-start gap-3 rounded-2xl px-4 py-3 text-white"
            style={{ background: 'linear-gradient(135deg, #FFB347 0%, #FF8C42 100%)' }}
          >
            <GiftOutlined style={{ fontSize: 20, marginTop: 2 }} />
            <div className="text-sm leading-relaxed">
              检测到邀请码，注册后您与邀请人将各得{' '}
              <span className="font-semibold">14 天 PRO 会员</span>
              （替代 7 天试用）
            </div>
          </div>
        )}

        <Card style={{ borderRadius: 20 }} bodyStyle={{ padding: 28 }}>
          <Form<RegisterFormValues>
            form={form}
            layout="vertical"
            onFinish={handleSubmit}
            requiredMark={false}
            size="large"
            initialValues={{ agree_terms: false }}
          >
            <Form.Item
              label="手机号"
              name="phone"
              rules={[
                { required: true, message: '请输入手机号' },
                { pattern: /^1\d{10}$/, message: '请输入 11 位中国大陆手机号' },
              ]}
            >
              <Input placeholder="11 位手机号" maxLength={11} />
            </Form.Item>

            <Form.Item
              label="邮箱"
              name="email"
              rules={[
                { required: true, message: '请输入邮箱' },
                { type: 'email', message: '邮箱格式不正确' },
              ]}
            >
              <Input placeholder="you@example.com" autoComplete="email" />
            </Form.Item>

            <Form.Item
              label="密码"
              name="password"
              rules={[
                { required: true, message: '请输入密码' },
                { min: 6, message: '密码至少 6 位' },
              ]}
            >
              <Input.Password placeholder="至少 6 位" autoComplete="new-password" />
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
                  className="flex h-11 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl bg-[#F5F5F7]"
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

            <Form.Item
              label="验证码"
              name="code"
              rules={[
                { required: true, message: '请输入验证码' },
                { pattern: /^\d{6}$/, message: '请输入 6 位数字验证码' },
              ]}
            >
              <div className="flex items-center gap-2">
                <Form.Item name="code" noStyle rules={[{ required: true, message: '请输入验证码' }]}>
                  <Input placeholder="6 位数字验证码" maxLength={6} />
                </Form.Item>
                <Button
                  onClick={handleSendCode}
                  loading={sending}
                  disabled={countdown > 0}
                  style={{ width: 120, flexShrink: 0 }}
                >
                  {countdown > 0 ? `${countdown}s 后重发` : '获取验证码'}
                </Button>
              </div>
            </Form.Item>

            <Form.Item
              label={
                <span>
                  邀请码{' '}
                  <span className="text-xs text-[var(--apple-text-secondary)]">
                    （可选，使用邀请码可获得 14 天会员）
                  </span>
                </span>
              }
              name="invite_code"
              rules={[
                {
                  pattern: /^[A-Za-z0-9]{4,16}$/,
                  message: '邀请码为 4-16 位字母或数字',
                },
              ]}
              normalize={(v) => (typeof v === 'string' ? v.trim().toUpperCase() : v)}
            >
              <Input
                placeholder="可选 · 邀请码"
                maxLength={16}
                onChange={(e) => setHasInviteCode(Boolean(e.target.value.trim()))}
              />
            </Form.Item>

            <Form.Item
              name="agree_terms"
              valuePropName="checked"
              rules={[
                {
                  validator: (_, v) =>
                    v ? Promise.resolve() : Promise.reject(new Error('请阅读并同意条款')),
                },
              ]}
              style={{ marginBottom: 16 }}
            >
              <Checkbox>
                我已阅读并同意
                <a
                  className="mx-1 text-[var(--apple-blue)]"
                  onClick={(e) => {
                    e.preventDefault()
                    setTermsOpen('terms')
                  }}
                >
                  《用户协议》
                </a>
                和
                <a
                  className="ml-1 text-[var(--apple-blue)]"
                  onClick={(e) => {
                    e.preventDefault()
                    setTermsOpen('privacy')
                  }}
                >
                  《隐私政策》
                </a>
              </Checkbox>
            </Form.Item>

            <Form.Item style={{ marginBottom: 0 }}>
              <Button
                type="primary"
                htmlType="submit"
                block
                size="large"
                loading={submitting}
                style={{ height: 48, fontSize: 16, fontWeight: 600 }}
              >
                注册
              </Button>
            </Form.Item>
          </Form>

          <div className="mt-6 text-center text-sm">
            <span className="text-[var(--apple-text-secondary)]">已有账号？</span>
            <Link to="/login" className="ml-1 text-[var(--apple-blue)]">
              立即登录
            </Link>
          </div>
        </Card>
      </div>

      <Modal
        title={termsOpen === 'terms' ? '用户协议' : '隐私政策'}
        open={termsOpen !== null}
        onCancel={() => setTermsOpen(null)}
        footer={[
          <Button key="ok" type="primary" onClick={() => setTermsOpen(null)}>
            我已阅读
          </Button>,
        ]}
      >
        <p className="text-sm leading-6 text-[var(--apple-text-secondary)]">
          TODO: terms — 在正式上线前替换为最终条款文本。本应用仅用于英语学习场景，您的数据将被妥善保管。
        </p>
      </Modal>
    </div>
  )
}
