import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Checkbox, Form, Input, message } from 'antd'
import { api, UserSelf } from '../../lib/api'
import { useAuth } from '../../contexts/AuthContext'
import { CaptchaInput, SecurityPageShell, useCaptcha, useSendCode } from './_shared'

interface DeleteAccountValues {
  email: string
  phone: string
  code: string
}

export default function DeleteAccount() {
  const auth = useAuth()
  const navigate = useNavigate()
  const user = auth.user as UserSelf
  const [form] = Form.useForm<DeleteAccountValues>()
  const { captcha, loading: captchaLoading, refresh } = useCaptcha()
  const { cooldown, start } = useSendCode()
  const [captchaCode, setCaptchaCode] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [sending, setSending] = useState(false)
  const [deleting, setDeleting] = useState(false)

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
        purpose: 'delete_account',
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

  const handleSubmit = async (values: DeleteAccountValues) => {
    if (!confirmed) {
      message.warning('请先确认知晓注销影响')
      return
    }
    setDeleting(true)
    try {
      await api.post('/api/auth/delete-account', {
        email: values.email.trim(),
        phone: values.phone.trim(),
        code: values.code.trim(),
      })
      message.warning('账户已注销')
      await auth.logout()
      navigate('/login', { replace: true })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '注销失败')
      await refresh()
      setCaptchaCode('')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <SecurityPageShell
      title="注销账户"
      subtitle="请填写以下信息以验证身份。注销后所有数据无法恢复。"
    >
      <Form<DeleteAccountValues>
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
        <Form.Item style={{ marginBottom: 16 }}>
          <Checkbox checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)}>
            <span className="text-sm text-[var(--apple-text-secondary)]">
              我已知晓注销操作不可撤销，所有学习数据将被删除
            </span>
          </Checkbox>
        </Form.Item>
        <div className="flex justify-end gap-2">
          <Button onClick={() => navigate('/profile/security')}>取消</Button>
          <Button danger htmlType="submit" loading={deleting} disabled={!confirmed}>
            确认注销
          </Button>
        </div>
      </Form>
    </SecurityPageShell>
  )
}
