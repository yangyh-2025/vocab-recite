import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Form, Input, message } from 'antd'
import { api, UserSelf } from '../../lib/api'
import { useAuth } from '../../contexts/AuthContext'
import { CaptchaInput, SecurityPageShell, useCaptcha, useSendCode } from './_shared'

interface RecoverPasswordValues {
  email: string
  phone: string
  code: string
  new_password: string
  confirm_password: string
}

export default function RecoverPassword() {
  const auth = useAuth()
  const navigate = useNavigate()
  const user = auth.user as UserSelf
  const [form] = Form.useForm<RecoverPasswordValues>()
  const { captcha, loading: captchaLoading, refresh } = useCaptcha()
  const { cooldown, start } = useSendCode()
  const [captchaCode, setCaptchaCode] = useState('')
  const [sending, setSending] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    void refresh()
  }, [refresh])

  if (!user) return null

  const handleSendCode = async () => {
    if (!captchaCode.trim()) {
      message.warning('请先输入图形验证码')
      return
    }
    if (!captcha) {
      message.warning('图形验证码加载中，请稍候')
      return
    }
    let email: string
    try {
      const values = await form.validateFields(['email'])
      email = (values.email || '').trim()
    } catch {
      return
    }
    setSending(true)
    try {
      await api.post('/api/auth/send-code', {
        email,
        purpose: 'reset',
        captcha_session: captcha.session_id,
        captcha_code: captchaCode.trim(),
      })
      message.success('验证码已发送')
      start(60)
      await refresh()
      setCaptchaCode('')
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '发送失败')
      await refresh()
      setCaptchaCode('')
    } finally {
      setSending(false)
    }
  }

  const handleSubmit = async (values: RecoverPasswordValues) => {
    if (!captcha) {
      message.warning('图形验证码加载中，请稍候')
      return
    }
    if (!captchaCode.trim()) {
      message.warning('请先输入图形验证码')
      return
    }
    setSubmitting(true)
    try {
      await api.post('/api/auth/recover-password', {
        email: values.email.trim(),
        phone: values.phone.trim(),
        captcha_session: captcha.session_id,
        captcha_code: captchaCode.trim(),
        code: values.code.trim(),
        new_password: values.new_password,
      })
      message.success('密码重置成功，请重新登录')
      await auth.logout()
      navigate('/login', { replace: true })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '重置失败')
      await refresh()
      setCaptchaCode('')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <SecurityPageShell
      title="找回密码"
      subtitle="通过邮箱验证码重置当前账户密码，重置后将自动退出登录。"
    >
      <Form<RecoverPasswordValues>
        form={form}
        layout="vertical"
        onFinish={handleSubmit}
        requiredMark={false}
      >
        <Form.Item
          label="邮箱"
          name="email"
          rules={[
            { required: true, message: '请输入注册邮箱' },
            { type: 'email', message: '请输入有效的邮箱地址' },
          ]}
        >
          <Input placeholder="请输入注册邮箱" autoComplete="email" />
        </Form.Item>
        <Form.Item
          label="手机号"
          name="phone"
          rules={[
            { required: true, message: '请输入注册手机号' },
            { min: 11, message: '手机号至少 11 位' },
          ]}
        >
          <Input placeholder="请输入注册手机号" autoComplete="tel" />
        </Form.Item>
        <Form.Item label="图形验证码" required>
          <CaptchaInput
            captcha={captcha}
            loading={captchaLoading}
            onRefresh={refresh}
            value={captchaCode}
            onChange={setCaptchaCode}
          />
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
              disabled={cooldown > 0 || !captchaCode.trim()}
              style={{ width: 120, flexShrink: 0 }}
            >
              {cooldown > 0 ? `${cooldown}s` : '获取验证码'}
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
            { required: true, message: '请再次输入新密码' },
            ({ getFieldValue }) => ({
              validator(_, v) {
                if (!v || getFieldValue('new_password') === v) return Promise.resolve()
                return Promise.reject(new Error('两次输入的密码不一致'))
              },
            }),
          ]}
        >
          <Input.Password placeholder="请再次输入新密码" autoComplete="new-password" />
        </Form.Item>
        <div className="flex justify-end gap-2">
          <Button onClick={() => navigate('/profile/security')}>取消</Button>
          <Button type="primary" htmlType="submit" loading={submitting}>
            确认重置
          </Button>
        </div>
      </Form>
    </SecurityPageShell>
  )
}
