import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Card,
  Form,
  Input,
  Select,
  Button,
  message,
  Modal,
  Tag,
  Typography,
  Space,
  Divider,
  Progress,
} from 'antd'
import {
  CrownOutlined,
  GiftOutlined,
  LogoutOutlined,
  DeleteOutlined,
  LockOutlined,
  ReadOutlined,
} from '@ant-design/icons'
import { api, UserSelf } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'
import { studyApi } from '../services/api'
import type { StudyProgress } from '../types'

const { Title, Text } = Typography

const EDUCATION_STAGES = ['小学', '初中', '高中', '本科', '研究生']

const GRADE_MAP: Record<string, string[]> = {
  '小学': ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级'],
  '初中': ['七年级（初一）', '八年级（初二）', '九年级（初三）'],
  '高中': ['十年级（高一）', '十一年级（高二）', '十二年级（高三）'],
  '本科': ['大一', '大二', '大三', '大四'],
  '研究生': ['研一', '研二', '研三'],
}

const TARGET_LEVEL_OPTIONS = [
  '小学', '初中', '高中', '四级', '六级', '考研', '专四', '专八', '雅思', '托福',
].map((l) => ({ label: l, value: l }))

const AVATAR_PRESETS = ['🐱', '🐶', '🐰', '🦊', '🐼', '🐯', '🐸', '🐙', '🦄', '🌸', '🌟', '⚡']

interface ProfileFormValues {
  username: string
  avatar?: string
  school?: string
  grade?: string
  learning_level?: string
  target_level?: string
}

interface PasswordFormValues {
  old_password: string
  new_password: string
  confirm_password: string
}

interface DeleteFormValues {
  email: string
  phone: string
  code: string
}

export default function Profile() {
  const auth = useAuth()
  const navigate = useNavigate()
  const user = auth.user as UserSelf

  const [form] = Form.useForm<ProfileFormValues>()
  const [pwdForm] = Form.useForm<PasswordFormValues>()
  const [delForm] = Form.useForm<DeleteFormValues>()

  const [avatar, setAvatar] = useState<string>(user?.avatar || '🐱')
  const [saving, setSaving] = useState(false)
  const [eggLoading, setEggLoading] = useState(false)
  const [pwdSaving, setPwdSaving] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [delSending, setDelSending] = useState(false)
  const [delCountdown, setDelCountdown] = useState(0)
  const [deleting, setDeleting] = useState(false)
  const [progress, setProgress] = useState<StudyProgress | null>(null)

  const educationStage = Form.useWatch('learning_level', form)

  useEffect(() => {
    if (user) {
      form.setFieldsValue({
        username: user.username,
        school: user.school || undefined,
        grade: user.grade || undefined,
        learning_level: user.learning_level || '本科',
        target_level: user.target_level || undefined,
      })
      setAvatar(user.avatar || '🐱')
    }
  }, [user, form])

  useEffect(() => {
    if (delCountdown <= 0) return
    const t = window.setTimeout(() => setDelCountdown((c) => c - 1), 1000)
    return () => window.clearTimeout(t)
  }, [delCountdown])

  useEffect(() => {
    if (!user) return
    studyApi
      .getProgress()
      .then((res) => setProgress(res.data))
      .catch(() => setProgress(null))
  }, [user])

  const handleSave = async (values: ProfileFormValues) => {
    setSaving(true)
    try {
      await api.put<UserSelf>('/api/profile/me', {
        username: values.username.trim(),
        avatar,
        school: values.school?.trim() || null,
        grade: values.grade || null,
        learning_level: values.learning_level || null,
        target_level: values.target_level || null,
      })
      await auth.refresh()
      message.success('保存成功')
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  const handleEasterEgg = async () => {
    setEggLoading(true)
    try {
      const res = await api.post<{ success: boolean; message: string; new_member_until?: string }>(
        '/api/profile/me/easter-egg'
      )
      if (res.data.success) {
        message.success(res.data.message || '🎉 校友福利已发放')
        await auth.refresh()
      } else {
        message.info(res.data.message || '没有可用福利')
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '兑换失败')
    } finally {
      setEggLoading(false)
    }
  }

  const handleChangePassword = async (values: PasswordFormValues) => {
    setPwdSaving(true)
    try {
      await api.post('/api/auth/change-password', {
        old_password: values.old_password,
        new_password: values.new_password,
      })
      message.success('密码修改成功，请重新登录')
      pwdForm.resetFields()
      await auth.logout()
      navigate('/login', { replace: true })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '修改失败')
    } finally {
      setPwdSaving(false)
    }
  }

  const handleSendDeleteCode = async () => {
    try {
      await delForm.validateFields(['email'])
      const email = delForm.getFieldValue('email')
      setDelSending(true)
      await api.post('/api/auth/send-code', { email, purpose: 'delete_account' })
      message.success('验证码已发送')
      setDelCountdown(60)
    } catch (err: any) {
      if (err?.errorFields) return
      message.error(err?.response?.data?.detail || err?.message || '发送失败')
    } finally {
      setDelSending(false)
    }
  }

  const handleDeleteAccount = async (values: DeleteFormValues) => {
    setDeleting(true)
    try {
      await api.post('/api/auth/delete-account', values)
      message.warning('账户已注销')
      setDeleteOpen(false)
      await auth.logout()
      navigate('/', { replace: true })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '注销失败')
    } finally {
      setDeleting(false)
    }
  }

  const handleLogout = async () => {
    await auth.logout()
    navigate('/login', { replace: true })
  }

  const handleEducationStageChange = () => {
    form.setFieldValue('grade', undefined)
  }

  if (!user) return null

  const gradeOptions = (educationStage ? GRADE_MAP[educationStage] : []) || []

  return (
    <div className="page-fade-in mx-auto max-w-2xl space-y-4">
      {/* Header card */}
      <Card style={{ borderRadius: 20 }} bodyStyle={{ padding: 24 }}>
        <div className="flex flex-col items-center gap-3 text-center sm:flex-row sm:text-left">
          <div
            className="flex shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#E0EAFF] to-[#F5F5F7]"
            style={{ width: 88, height: 88, fontSize: 44 }}
          >
            {avatar}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center justify-center gap-2 sm:justify-start">
              <Title level={3} style={{ margin: 0 }}>
                {user.username}
              </Title>
              {user.is_member && (
                <Tag
                  icon={<CrownOutlined />}
                  color="gold"
                  style={{ borderRadius: 8, padding: '2px 10px' }}
                >
                  PRO · 还剩 {user.member_days_left} 天
                </Tag>
              )}
            </div>
            <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">{user.email}</div>
            {user.phone && (
              <div className="text-sm text-[var(--apple-text-secondary)]">{user.phone}</div>
            )}
          </div>
          <Space wrap>
            <Button onClick={() => navigate('/membership')} icon={<CrownOutlined />}>
              会员中心
            </Button>
            <Button onClick={handleLogout} icon={<LogoutOutlined />}>
              退出登录
            </Button>
          </Space>
        </div>
      </Card>

      {/* Learning progress */}
      <StudyProgressCard progress={progress} onGo={() => navigate('/study')} />

      {/* Profile form */}
      <Card title={<span className="text-base font-semibold">个人资料</span>} style={{ borderRadius: 20 }}>
        <Form<ProfileFormValues>
          form={form}
          layout="vertical"
          onFinish={handleSave}
          requiredMark={false}
        >
          <Form.Item label="头像">
            <div className="flex flex-wrap gap-2">
              {AVATAR_PRESETS.map((emoji) => {
                const active = avatar === emoji
                return (
                  <button
                    type="button"
                    key={emoji}
                    onClick={() => setAvatar(emoji)}
                    className={`flex items-center justify-center rounded-2xl text-2xl transition-all ${
                      active
                        ? 'bg-[rgba(0,122,255,0.12)] ring-2 ring-[var(--apple-blue)]'
                        : 'bg-[#F5F5F7] hover:bg-[#EBEBED]'
                    }`}
                    style={{ width: 48, height: 48 }}
                  >
                    {emoji}
                  </button>
                )
              })}
            </div>
          </Form.Item>

          <Form.Item
            label="用户名"
            name="username"
            rules={[
              { required: true, message: '请输入用户名' },
              { min: 3, max: 20, message: '用户名长度 3-20' },
            ]}
          >
            <Input placeholder="3-20 个字符" />
          </Form.Item>

          <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
            <Form.Item label="学校（选填）" name="school">
              <Input placeholder="如：北京大学" />
            </Form.Item>
            <Form.Item label="教育阶段" name="learning_level">
              <Select
                options={EDUCATION_STAGES.map((s) => ({ label: s, value: s }))}
                placeholder="选择教育阶段"
                allowClear
                onChange={handleEducationStageChange}
              />
            </Form.Item>
          </div>

          <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
            <Form.Item label="年级" name="grade">
              <Select
                options={gradeOptions.map((g) => ({ label: g, value: g }))}
                placeholder="选择年级"
                allowClear
                disabled={!educationStage}
              />
            </Form.Item>
            <Form.Item label="学习目标" name="target_level">
              <Select
                options={TARGET_LEVEL_OPTIONS}
                placeholder="选择英语学习目标"
                allowClear
              />
            </Form.Item>
          </div>

          <Form.Item style={{ marginBottom: 0 }}>
            <Space wrap>
              <Button type="primary" htmlType="submit" loading={saving}>
                保存修改
              </Button>
              {user.school && (
                <Button
                  icon={<GiftOutlined />}
                  loading={eggLoading}
                  onClick={handleEasterEgg}
                  disabled={user.has_easter_egg_used}
                >
                  {user.has_easter_egg_used ? '校友福利已领取' : '兑换校友福利'}
                </Button>
              )}
            </Space>
          </Form.Item>
        </Form>
      </Card>

      {/* Change password */}
      <Card title={<span className="text-base font-semibold">修改密码</span>} style={{ borderRadius: 20 }}>
        <Form<PasswordFormValues>
          form={pwdForm}
          layout="vertical"
          onFinish={handleChangePassword}
          requiredMark={false}
        >
          <Form.Item
            label="当前密码"
            name="old_password"
            rules={[{ required: true, message: '请输入当前密码' }]}
          >
            <Input.Password prefix={<LockOutlined style={{ color: '#A1A1A6' }} />} />
          </Form.Item>
          <Form.Item
            label="新密码"
            name="new_password"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 6, message: '密码至少 6 位' },
            ]}
          >
            <Input.Password prefix={<LockOutlined style={{ color: '#A1A1A6' }} />} />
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
            <Input.Password prefix={<LockOutlined style={{ color: '#A1A1A6' }} />} />
          </Form.Item>
          <Form.Item style={{ marginBottom: 0 }}>
            <Button type="primary" htmlType="submit" loading={pwdSaving}>
              修改密码
            </Button>
            <Text type="secondary" style={{ marginLeft: 12, fontSize: 12 }}>
              修改成功后会自动退出登录
            </Text>
          </Form.Item>
        </Form>
      </Card>

      {/* Danger zone */}
      <Card style={{ borderRadius: 20, borderTop: '3px solid #FF3B30' }}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="font-semibold text-[var(--apple-red)]">注销账户</div>
            <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
              注销后账户数据将被永久删除，无法恢复
            </div>
          </div>
          <Button danger icon={<DeleteOutlined />} onClick={() => setDeleteOpen(true)}>
            注销账户
          </Button>
        </div>
      </Card>

      <Modal
        title={<span className="text-[var(--apple-red)]">确认注销账户</span>}
        open={deleteOpen}
        onCancel={() => setDeleteOpen(false)}
        footer={null}
        destroyOnClose
      >
        <Form<DeleteFormValues>
          form={delForm}
          layout="vertical"
          onFinish={handleDeleteAccount}
          requiredMark={false}
        >
          <p className="mb-4 text-sm text-[var(--apple-text-secondary)]">
            请填写以下信息以验证身份。注销后所有数据无法恢复。
          </p>
          <Form.Item
            label="邮箱"
            name="email"
            rules={[
              { required: true, message: '请输入邮箱' },
              { type: 'email', message: '邮箱格式不正确' },
            ]}
          >
            <Input placeholder="账户邮箱" />
          </Form.Item>
          <Form.Item
            label="手机号"
            name="phone"
            rules={[{ required: true, message: '请输入手机号' }, { pattern: /^1\d{10}$/, message: '手机号格式错误' }]}
          >
            <Input placeholder="账户绑定的手机号" maxLength={11} />
          </Form.Item>
          <Form.Item label="邮箱验证码" required>
            <div className="flex items-center gap-2">
              <Form.Item
                name="code"
                noStyle
                rules={[{ required: true, message: '请输入验证码' }]}
              >
                <Input placeholder="6 位数字验证码" maxLength={6} />
              </Form.Item>
              <Button
                onClick={handleSendDeleteCode}
                loading={delSending}
                disabled={delCountdown > 0}
                style={{ width: 120, flexShrink: 0 }}
              >
                {delCountdown > 0 ? `${delCountdown}s` : '获取验证码'}
              </Button>
            </div>
          </Form.Item>
          <Divider />
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDeleteOpen(false)}>取消</Button>
            <Button danger htmlType="submit" loading={deleting}>
              确认注销
            </Button>
          </div>
        </Form>
      </Modal>
    </div>
  )
}

interface StudyProgressCardProps {
  progress: StudyProgress | null
  onGo: () => void
}

function StudyProgressCard({ progress, onGo }: StudyProgressCardProps) {
  if (!progress) return null

  const { plan, stats, recent_sessions } = progress
  const target = stats.target_today || (plan ? plan.words_per_day : 0)
  const todayPercent =
    target > 0 ? Math.min(100, Math.round((stats.studied_today / target) * 100)) : 0
  const masteryPercent =
    stats.total_words > 0
      ? Math.round((stats.mastered_words / stats.total_words) * 100)
      : 0

  return (
    <Card style={{ borderRadius: 20 }}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <ReadOutlined style={{ color: 'var(--apple-blue)' }} />
            <span className="text-base font-semibold text-[var(--apple-text)]">
              背单词进度
            </span>
          </div>
          {plan ? (
            <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
              当前词书：{plan.book_name} · 每日 {plan.words_per_day} 词 · 共 {plan.total_days} 天
            </div>
          ) : (
            <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
              尚未创建学习计划
            </div>
          )}
        </div>
        <Button onClick={onGo} className="rounded-xl">
          {plan ? '继续学习' : '开始背单词'}
        </Button>
      </div>

      {plan && (
        <>
          <div className="mt-4">
            <div className="mb-1.5 flex justify-between text-xs text-[var(--apple-text-secondary)]">
              <span>今日进度</span>
              <span>
                {stats.studied_today} / {target}
              </span>
            </div>
            <Progress
              percent={todayPercent}
              showInfo={false}
              strokeColor="var(--apple-blue)"
              trailColor="#E5E5EA"
            />
          </div>

          <div className="mt-3">
            <div className="mb-1.5 flex justify-between text-xs text-[var(--apple-text-secondary)]">
              <span>已掌握</span>
              <span>
                {stats.mastered_words} / {stats.total_words}
              </span>
            </div>
            <Progress
              percent={masteryPercent}
              showInfo={false}
              strokeColor="var(--apple-green)"
              trailColor="#E5E5EA"
            />
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatCell label="新词" value={stats.new_words} />
            <StatCell label="学习中" value={stats.learning_words} />
            <StatCell label="复习中" value={stats.review_words} />
            <StatCell label="已掌握" value={stats.mastered_words} />
          </div>

          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-[var(--apple-text-secondary)]">
            <span>连续学习 {stats.streak_days} 天</span>
            <span>累计 {stats.total_sessions} 天</span>
            <span>累计学习 {stats.total_minutes} 分钟</span>
          </div>

          {recent_sessions.length > 0 && (
            <div className="mt-4">
              <div className="mb-2 text-xs uppercase tracking-widest text-[var(--apple-text-secondary)]">
                最近 14 天
              </div>
              <div className="flex flex-wrap gap-1.5">
                {recent_sessions.slice(0, 14).reverse().map((s) => {
                  const total = s.new_count + s.review_count
                  const intensity =
                    total === 0 ? 0 : Math.min(1, total / Math.max(target || 1, 1))
                  const bg =
                    intensity === 0
                      ? '#F2F2F7'
                      : `rgba(0,122,255,${0.2 + 0.6 * intensity})`
                  return (
                    <span
                      key={s.session_date}
                      title={`${s.session_date} · 学习 ${total} 词`}
                      className="h-7 w-7 rounded-md text-[10px] font-medium text-white"
                      style={{
                        backgroundColor: bg,
                        display: 'inline-flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: intensity === 0 ? 'var(--apple-text-tertiary)' : '#fff',
                      }}
                    >
                      {total > 0 ? total : ''}
                    </span>
                  )
                })}
              </div>
            </div>
          )}
        </>
      )}
    </Card>
  )
}

function StatCell({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl bg-[#F9F9FB] px-3 py-2.5 text-center">
      <div className="text-lg font-semibold text-[var(--apple-text)]">{value}</div>
      <div className="mt-0.5 text-xs text-[var(--apple-text-secondary)]">{label}</div>
    </div>
  )
}
