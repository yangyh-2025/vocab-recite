import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Card,
  Form,
  Input,
  Select,
  Button,
  message,
  Modal,
  List,
  Tag,
  Typography,
  Space,
  Progress,
  Popconfirm,
  Spin,
} from 'antd'
import {
  CrownOutlined,
  GiftOutlined,
  LogoutOutlined,
  ReadOutlined,
  RightOutlined,
  SafetyOutlined,
  SwapOutlined,
  EditOutlined,
} from '@ant-design/icons'
import { api, UserSelf } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'
import { useTheme } from '../contexts/ThemeContext'
import SegmentedControl from '../components/SegmentedControl'
import type { SegmentedItem } from '../components/SegmentedControl'
import { studyApi, todayApi } from '../services/api'
import type { StudyPlan, StudyProgress, WordBook } from '../types'

const THEME_ITEMS: SegmentedItem[] = [
  { key: 'light', label: '浅色' },
  { key: 'dark', label: '深色' },
  { key: 'system', label: '跟随系统' },
]

const DEFAULT_TOTAL_DAYS = 100
const DEFAULT_WORDS_PER_DAY = 30

const { Title } = Typography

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

// ===================== Page =====================

export default function Profile() {
  const auth = useAuth()
  const navigate = useNavigate()
  const user = auth.user as UserSelf
  const { pref, setPref } = useTheme()

  const [form] = Form.useForm<ProfileFormValues>()
  const [avatar, setAvatar] = useState<string>(user?.avatar || '🐱')
  const [saving, setSaving] = useState(false)
  const [eggLoading, setEggLoading] = useState(false)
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

  const refreshProgress = useCallback(async () => {
    try {
      const res = await studyApi.getProgress()
      setProgress(res.data)
    } catch {
      setProgress(null)
    }
  }, [])

  useEffect(() => {
    if (!user) return
    refreshProgress()
  }, [user, refreshProgress])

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

  const handleLogout = async () => {
    await auth.logout()
    navigate('/login', { replace: true })
  }

  const handleEducationStageChange = () => {
    form.setFieldValue('grade', undefined)
  }

  const handleAbandon = async () => {
    try {
      await studyApi.abandonPlan()
      message.success('已放弃当前计划')
      setProgress((prev) =>
        prev
          ? {
              ...prev,
              plan: null,
            }
          : null,
      )
    } catch {
      message.error('操作失败')
    }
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
          </Space>
        </div>
      </Card>

      {/* Learning progress */}
      <StudyProgressCard
        progress={progress}
        onGo={() => navigate('/study')}
        onAbandon={handleAbandon}
        onRefresh={refreshProgress}
      />

      {/* Study preferences (AI agent) */}
      <StudyPreferencesCard user={user} onSaved={() => auth.refresh()} />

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
                        : 'bg-[var(--apple-light-gray)] hover:bg-[#EBEBED]'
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

      {/* Appearance */}
      <Card
        title={<span className="text-base font-semibold">外观</span>}
        style={{ borderRadius: 20 }}
      >
        <div className="text-sm text-[var(--apple-text-secondary)]">
          主题模式 - 选择全局主题，「跟随系统」会根据设备设置自动切换。
        </div>
        <div className="mt-3">
          <SegmentedControl
            items={THEME_ITEMS}
            value={pref}
            onChange={(key) => setPref(key as 'light' | 'dark' | 'system')}
          />
        </div>
      </Card>

      {/* Privacy & Security entry */}
      <Card
        style={{ borderRadius: 20 }}
        bodyStyle={{ padding: '8px 16px' }}
      >
        <button
          type="button"
          onClick={() => navigate('/profile/security')}
          className="flex w-full items-center justify-between px-1 py-3 text-left transition-colors hover:bg-[rgba(0,0,0,0.03)]"
        >
          <span className="flex items-center gap-3 text-[var(--apple-text)]">
            <SafetyOutlined style={{ fontSize: 18 }} />
            <span>隐私与安全</span>
          </span>
          <RightOutlined style={{ fontSize: 12, color: 'var(--apple-text-tertiary)' }} />
        </button>
      </Card>

      {/* Footer logout */}
      <div className="mt-6 flex items-center justify-center pb-4 text-sm">
        <Button type="text" icon={<LogoutOutlined />} onClick={handleLogout}>
          退出登录
        </Button>
      </div>
    </div>
  )
}

// ===================== Study progress =====================

interface StudyProgressCardProps {
  progress: StudyProgress | null
  onGo: () => void
  onAbandon?: () => void
  onRefresh?: () => Promise<void> | void
}

function StudyProgressCard({ progress, onGo, onAbandon, onRefresh }: StudyProgressCardProps) {
  const plan: StudyPlan | null = progress?.plan ?? null

  const [pickerOpen, setPickerOpen] = useState(false)
  const [books, setBooks] = useState<WordBook[]>([])
  const [booksLoading, setBooksLoading] = useState(false)
  const [switchingBookId, setSwitchingBookId] = useState<number | null>(null)
  const [editModalOpen, setEditModalOpen] = useState(false)
  const [editLoading, setEditLoading] = useState(false)
  const [editTotalDays, setEditTotalDays] = useState<number>(plan?.total_days || DEFAULT_TOTAL_DAYS)
  const [editWordsPerDay, setEditWordsPerDay] = useState<number>(plan?.words_per_day || DEFAULT_WORDS_PER_DAY)

  useEffect(() => {
    if (editModalOpen) {
      setEditTotalDays(plan?.total_days || DEFAULT_TOTAL_DAYS)
      setEditWordsPerDay(plan?.words_per_day || DEFAULT_WORDS_PER_DAY)
    }
  }, [editModalOpen, plan])

  const openPicker = useCallback(async () => {
    setPickerOpen(true)
    setBooksLoading(true)
    try {
      const res = await studyApi.listBooks()
      setBooks(res.data)
    } catch {
      message.error('加载词书失败')
    } finally {
      setBooksLoading(false)
    }
  }, [])

  const closePicker = () => {
    if (switchingBookId !== null) return
    setPickerOpen(false)
  }

  const handlePickBook = async (book: WordBook) => {
    if (switchingBookId !== null) return
    const totalDays = plan?.total_days || DEFAULT_TOTAL_DAYS
    const wordsPerDay = plan?.words_per_day || DEFAULT_WORDS_PER_DAY
    setSwitchingBookId(book.id)
    try {
      await studyApi.createPlan({
        book_id: book.id,
        total_days: totalDays,
        words_per_day: wordsPerDay,
      })
      message.success(`已切换到《${book.name}》`)
      setPickerOpen(false)
      if (onRefresh) await onRefresh()
    } catch (err: unknown) {
      const detail =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined
      message.error(detail || '切换词书失败')
    } finally {
      setSwitchingBookId(null)
    }
  }

  const handleEditPlan = async () => {
    if (!plan) return
    setEditLoading(true)
    try {
      await studyApi.createPlan({
        book_id: plan.book_id,
        total_days: editTotalDays,
        words_per_day: editWordsPerDay,
      })
      message.success('计划已更新')
      setEditModalOpen(false)
      if (onRefresh) await onRefresh()
    } catch (err: unknown) {
      const detail =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined
      message.error(detail || '更新计划失败')
    } finally {
      setEditLoading(false)
    }
  }

  if (!progress) return null

  const { stats, recent_sessions } = progress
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
              trailColor="var(--apple-border)"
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
              trailColor="var(--apple-border)"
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

          <div className="mt-4 flex flex-wrap gap-2 border-t border-[rgba(0,0,0,0.04)] pt-4">
            <Button
              size="small"
              icon={<SwapOutlined />}
              onClick={openPicker}
              className="rounded-lg"
            >
              更换词书
            </Button>
            <Button
              size="small"
              icon={<EditOutlined />}
              onClick={() => setEditModalOpen(true)}
              className="rounded-lg"
            >
              修改计划
            </Button>
            {onAbandon && (
              <Popconfirm
                title="放弃当前计划？"
                description="放弃后将清空当前学习进度，不可恢复。"
                onConfirm={onAbandon}
                okText="确认放弃"
                cancelText="取消"
              >
                <Button
                  size="small"
                  danger
                  className="rounded-lg"
                >
                  放弃计划
                </Button>
              </Popconfirm>
            )}
          </div>
        </>
      )}

      {!plan && (
        <div className="mt-4 flex flex-wrap gap-2 border-t border-[rgba(0,0,0,0.04)] pt-4">
          <Button
            size="small"
            type="primary"
            onClick={openPicker}
            className="rounded-lg"
          >
            选择词书
          </Button>
        </div>
      )}

      <Modal
        title={plan ? '更换词书' : '选择词书'}
        open={pickerOpen}
        onCancel={closePicker}
        footer={null}
        destroyOnClose
        maskClosable={switchingBookId === null}
      >
        {booksLoading ? (
          <div className="flex justify-center py-10">
            <Spin />
          </div>
        ) : books.length === 0 ? (
          <div className="py-8 text-center text-sm text-[var(--apple-text-secondary)]">
            暂无可用词书
          </div>
        ) : (
          <List
            dataSource={books}
            renderItem={(book) => {
              const isCurrent = plan?.book_id === book.id
              return (
                <List.Item
                  actions={[
                    <Button
                      key="select"
                      type={isCurrent ? 'default' : 'primary'}
                      size="small"
                      disabled={isCurrent || switchingBookId !== null}
                      loading={switchingBookId === book.id}
                      onClick={() => handlePickBook(book)}
                      className="rounded-lg"
                    >
                      {isCurrent ? '当前词书' : '选择'}
                    </Button>,
                  ]}
                >
                  <List.Item.Meta
                    avatar={
                      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--apple-light-gray)] text-2xl">
                        {book.cover_emoji || '📘'}
                      </span>
                    }
                    title={
                      <span className="text-[15px] font-semibold text-[var(--apple-text)]">
                        {book.name}
                      </span>
                    }
                    description={
                      <span className="text-xs text-[var(--apple-text-secondary)]">
                        {book.word_count} 词
                        {book.description ? ` · ${book.description}` : ''}
                      </span>
                    }
                  />
                </List.Item>
              )
            }}
          />
        )}
      </Modal>

      <Modal
        title="修改计划"
        open={editModalOpen}
        onCancel={() => setEditModalOpen(false)}
        onOk={handleEditPlan}
        confirmLoading={editLoading}
        destroyOnClose
      >
        <div className="space-y-4 py-2">
          <div>
            <label className="mb-1 block text-sm text-[var(--apple-text)]">学习天数</label>
            <Input
              type="number"
              min={1}
              max={3650}
              value={editTotalDays}
              onChange={(e) => setEditTotalDays(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="mb-1 block text-sm text-[var(--apple-text)]">每日单词数</label>
            <Input
              type="number"
              min={20}
              max={500}
              value={editWordsPerDay}
              onChange={(e) => setEditWordsPerDay(Number(e.target.value))}
            />
          </div>
        </div>
      </Modal>
    </Card>
  )
}

function StatCell({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl bg-[var(--apple-light-gray)] px-3 py-2.5 text-center">
      <div className="text-lg font-semibold text-[var(--apple-text)]">{value}</div>
      <div className="mt-0.5 text-xs text-[var(--apple-text-secondary)]">{label}</div>
    </div>
  )
}

// ===================== Study preferences (AI agent) =====================

const PREFER_LEVEL_OPTIONS = [
  { label: '自动判断', value: '' },
  { label: 'A2 · 入门', value: 'A2' },
  { label: 'B1 · 进阶', value: 'B1' },
  { label: 'B2 · 高阶', value: 'B2' },
  { label: 'C1 · 流利', value: 'C1' },
  { label: 'C2 · 母语级', value: 'C2' },
]

const TOPIC_OPTIONS = [
  { label: '政治', value: 'politics' },
  { label: '体育', value: 'sports' },
  { label: '娱乐', value: 'entertainment' },
  { label: '科技', value: 'tech' },
  { label: '商业', value: 'business' },
  { label: '历史', value: 'history' },
  { label: '自然', value: 'nature' },
  { label: '艺术', value: 'art' },
  { label: '宗教', value: 'religion' },
  { label: '军事', value: 'military' },
]

function parseTopicBlacklist(raw?: string | null): string[] {
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === 'string') : []
  } catch {
    return []
  }
}

function StudyPreferencesCard({
  user,
  onSaved,
}: {
  user: UserSelf
  onSaved: () => Promise<void> | void
}) {
  const [level, setLevel] = useState<string>(user.agent_prefer_level || '')
  const [blacklist, setBlacklist] = useState<string[]>(
    parseTopicBlacklist(user.agent_topic_blacklist),
  )
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setLevel(user.agent_prefer_level || '')
    setBlacklist(parseTopicBlacklist(user.agent_topic_blacklist))
  }, [user.agent_prefer_level, user.agent_topic_blacklist])

  const toggleTopic = (value: string) => {
    setBlacklist((prev) =>
      prev.includes(value) ? prev.filter((t) => t !== value) : [...prev, value],
    )
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      await api.put<UserSelf>('/api/profile/me', {
        agent_prefer_level: level || null,
        agent_topic_blacklist: blacklist.length ? JSON.stringify(blacklist) : null,
      })
      message.success('已保存学习偏好，正在重新规划今日学习包…')
      try {
        await todayApi.prepare()
      } catch {
        /* surfaced via stream */
      }
      await onSaved()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card
      title={
        <span className="text-base font-semibold">学习偏好</span>
      }
      extra={
        <span className="text-xs text-[var(--apple-text-secondary)]">AI 每日学习包</span>
      }
      style={{ borderRadius: 20 }}
    >
      <div className="space-y-5">
        <div>
          <div className="mb-2 text-sm font-medium text-[var(--apple-text)]">
            学习水平偏好
          </div>
          <div className="text-xs text-[var(--apple-text-secondary)]">
            选择后 AI 会按该 CEFR 等级生成文章；不选则根据你的历史表现自动判断。
          </div>
          <div className="mt-3">
            <Select
              className="w-full"
              value={level}
              onChange={(v) => setLevel(v)}
              options={PREFER_LEVEL_OPTIONS}
              placeholder="自动判断"
              allowClear
            />
          </div>
        </div>

        <div>
          <div className="mb-2 text-sm font-medium text-[var(--apple-text)]">
            不希望出现的话题
          </div>
          <div className="text-xs text-[var(--apple-text-secondary)]">
            勾选不感兴趣的题材，今日学习包将自动跳过相关内容。
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {TOPIC_OPTIONS.map((opt) => {
              const active = blacklist.includes(opt.value)
              return (
                <button
                  type="button"
                  key={opt.value}
                  onClick={() => toggleTopic(opt.value)}
                  className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${
                    active
                      ? 'border-[var(--apple-blue)] bg-[rgba(0,122,255,0.08)] text-[var(--apple-blue)]'
                      : 'border-[var(--apple-border)] bg-transparent text-[var(--apple-text-secondary)] hover:border-[var(--apple-text-secondary)]'
                  }`}
                >
                  {opt.label}
                </button>
              )
            })}
          </div>
        </div>

        <div className="flex items-center justify-end pt-1">
          <Button type="primary" onClick={handleSave} loading={saving}>
            保存偏好
          </Button>
        </div>
      </div>
    </Card>
  )
}
