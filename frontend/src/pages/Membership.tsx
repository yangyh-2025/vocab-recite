import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Card,
  Button,
  Input,
  Tag,
  Progress,
  message,
  Typography,
  Skeleton,
  List,
} from 'antd'
import {
  CrownOutlined,
  GiftOutlined,
  CalendarOutlined,
  CheckCircleFilled,
  FireOutlined,
  CopyOutlined,
  TeamOutlined,
} from '@ant-design/icons'
import { api } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'

const { Text } = Typography

interface MembershipStatus {
  is_member: boolean
  member_until?: string | null
  days_left: number
  has_used_trial: boolean
}

interface Task {
  slug: string
  title: string
  description?: string
  reward_days: number
  completed: boolean
  granted_days?: number
  message?: string
  can_complete?: boolean
}

interface TasksResponse {
  tasks: Task[]
  total_granted_days: number
  cap_reached: boolean
  cap_days?: number
}

interface CheckinStatus {
  current_streak: number
  checked_in_today: boolean
  next_milestone?: number
  days_to_next?: number
}

interface CheckinResponse {
  success: boolean
  streak_day: number
  days_granted: number
  message: string
  next_milestone?: number
}

interface PlansResponse {
  monthly_price: number
  yearly_price: number
  lifetime_price: number
}

interface ReferralInfo {
  invite_code: string
  reward_days: number
  referral_count: number
  total_days_granted: number
  referrals: { username: string; created_at: string }[]
}

export default function Membership() {
  const auth = useAuth()
  const [status, setStatus] = useState<MembershipStatus | null>(null)
  const [tasks, setTasks] = useState<TasksResponse | null>(null)
  const [checkin, setCheckin] = useState<CheckinStatus | null>(null)
  const [plans, setPlans] = useState<PlansResponse | null>(null)
  const [referral, setReferral] = useState<ReferralInfo | null>(null)
  const [loading, setLoading] = useState(true)
  const [redeemCode, setRedeemCode] = useState('')
  const [redeeming, setRedeeming] = useState(false)
  const [checkinLoading, setCheckinLoading] = useState(false)
  const [taskLoadingSlug, setTaskLoadingSlug] = useState<string | null>(null)

  const fetchAll = useCallback(async () => {
    try {
      const [s, t, c, p, r] = await Promise.all([
        api.get<MembershipStatus>('/api/membership/status'),
        api.get<TasksResponse>('/api/membership/tasks'),
        api.get<CheckinStatus>('/api/membership/checkin'),
        api.get<PlansResponse>('/api/membership/plans'),
        api.get<ReferralInfo>('/api/referral/info'),
      ])
      setStatus(s.data)
      setTasks(t.data)
      setCheckin(c.data)
      setPlans(p.data)
      setReferral(r.data)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void fetchAll()
  }, [fetchAll])

  const handleRedeem = async () => {
    if (!redeemCode.trim()) {
      message.warning('请输入兑换码')
      return
    }
    setRedeeming(true)
    try {
      const res = await api.post<{ success: boolean; message: string }>('/api/membership/redeem', {
        code: redeemCode.trim(),
      })
      if (res.data.success) {
        message.success(res.data.message || '兑换成功')
        setRedeemCode('')
        await Promise.all([fetchAll(), auth.refresh()])
      } else {
        message.error(res.data.message || '兑换失败')
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '兑换失败')
    } finally {
      setRedeeming(false)
    }
  }

  const handleCheckin = async () => {
    setCheckinLoading(true)
    try {
      const res = await api.post<CheckinResponse>('/api/membership/checkin')
      message.success(res.data.message || `签到成功，获得 ${res.data.days_granted} 天`)
      await Promise.all([fetchAll(), auth.refresh()])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '签到失败')
    } finally {
      setCheckinLoading(false)
    }
  }

  const handleClaimTask = async (slug: string) => {
    setTaskLoadingSlug(slug)
    try {
      const res = await api.post<{ completed: boolean; newly_completed: boolean; days_granted: number; message?: string }>(
        `/api/membership/tasks/${slug}/complete`
      )
      if (res.data.newly_completed) {
        message.success(`完成任务，获得 ${res.data.days_granted} 天会员`)
      } else if (res.data.message) {
        message.info(res.data.message)
      } else {
        message.info('暂无可领取奖励')
      }
      await Promise.all([fetchAll(), auth.refresh()])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '领取失败')
    } finally {
      setTaskLoadingSlug(null)
    }
  }

  const copyToClipboard = useCallback(async (text: string, label: string) => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text)
      } else {
        const ta = document.createElement('textarea')
        ta.value = text
        ta.style.position = 'fixed'
        ta.style.left = '-9999px'
        document.body.appendChild(ta)
        ta.select()
        document.execCommand('copy')
        document.body.removeChild(ta)
      }
      message.success(`${label}已复制`)
    } catch {
      message.error('复制失败，请手动选择文本复制')
    }
  }, [])

  const inviteLink = useMemo(() => {
    if (!referral?.invite_code) return ''
    return `${window.location.origin}/register?ref=${referral.invite_code}`
  }, [referral?.invite_code])

  const statusBanner = useMemo(() => {
    if (!status) return null
    if (status.is_member) {
      return {
        title: `PRO 会员还剩 ${status.days_left} 天`,
        sub: status.member_until ? `有效期至 ${new Date(status.member_until).toLocaleDateString()}` : '',
        gradient: 'linear-gradient(135deg, #FFB347 0%, #FF8C42 100%)',
      }
    }
    if (status.has_used_trial) {
      return {
        title: '未开通会员',
        sub: '完成下方任务可获得会员体验',
        gradient: 'linear-gradient(135deg, #8E8E93 0%, #636366 100%)',
      }
    }
    return {
      title: '试用中',
      sub: '欢迎来到文章背词，享受 7 天 PRO 体验',
      gradient: 'linear-gradient(135deg, #5B8DEF 0%, #007AFF 100%)',
    }
  }, [status])

  if (loading) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <Skeleton active paragraph={{ rows: 4 }} />
        <Skeleton active paragraph={{ rows: 6 }} />
      </div>
    )
  }

  const capDays = tasks?.cap_days ?? 7
  const granted = tasks?.total_granted_days ?? 0
  const capPercent = Math.min(100, Math.round((granted / capDays) * 100))

  return (
    <div className="page-fade-in mx-auto max-w-3xl space-y-4">
      {/* Status Banner */}
      {statusBanner && (
        <div
          className="overflow-hidden rounded-3xl p-6 text-white shadow-lg"
          style={{ background: statusBanner.gradient }}
        >
          <div className="flex items-center gap-3">
            <CrownOutlined style={{ fontSize: 28 }} />
            <div className="flex-1">
              <div className="text-xl font-semibold sm:text-2xl">{statusBanner.title}</div>
              {statusBanner.sub && <div className="mt-1 text-sm opacity-90">{statusBanner.sub}</div>}
            </div>
          </div>
        </div>
      )}

      {/* Redeem code */}
      <Card style={{ borderRadius: 20 }} title={<span className="text-base font-semibold">兑换激活码</span>}>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input
            placeholder="请输入激活码"
            value={redeemCode}
            onChange={(e) => setRedeemCode(e.target.value)}
            onPressEnter={handleRedeem}
            size="large"
          />
          <Button
            type="primary"
            size="large"
            icon={<GiftOutlined />}
            loading={redeeming}
            onClick={handleRedeem}
            style={{ minWidth: 120 }}
          >
            兑换
          </Button>
        </div>
      </Card>

      {/* Invite friends */}
      {referral && (
        <Card
          style={{ borderRadius: 20 }}
          title={
            <span className="flex items-center gap-2 text-base font-semibold">
              <TeamOutlined /> 邀请好友
            </span>
          }
        >
          <div className="rounded-2xl bg-[rgba(255,140,66,0.08)] px-4 py-3 text-sm text-[var(--apple-text)]">
            邀请好友注册，双方各得{' '}
            <span className="font-semibold text-[#FF8C42]">
              {referral.reward_days} 天 PRO 会员
            </span>
            （邀请的好友将不再获得 7 天试用，直接享受 14 天会员）
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-2xl border border-[var(--apple-border)] p-4">
              <div className="text-xs text-[var(--apple-text-secondary)]">
                我的邀请码
              </div>
              <div className="mt-1 flex items-center justify-between gap-2">
                <span className="font-mono text-2xl font-bold tracking-wider text-[var(--apple-text)]">
                  {referral.invite_code}
                </span>
                <Button
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={() => copyToClipboard(referral.invite_code, '邀请码')}
                >
                  复制
                </Button>
              </div>
            </div>
            <div className="rounded-2xl border border-[var(--apple-border)] p-4">
              <div className="text-xs text-[var(--apple-text-secondary)]">
                邀请链接
              </div>
              <div className="mt-1 flex items-center justify-between gap-2">
                <span className="truncate text-sm text-[var(--apple-text-secondary)]">
                  {inviteLink}
                </span>
                <Button
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={() => copyToClipboard(inviteLink, '邀请链接')}
                >
                  复制
                </Button>
              </div>
            </div>
          </div>

          <div className="mt-4 flex items-center justify-between rounded-2xl bg-[#F9F9FB] px-4 py-3 text-sm">
            <span className="text-[var(--apple-text-secondary)]">已邀请人数</span>
            <span className="font-semibold text-[var(--apple-text)]">
              {referral.referral_count} 人 · 累计获得{' '}
              <span className="text-[var(--apple-blue)]">
                {referral.total_days_granted}
              </span>{' '}
              天
            </span>
          </div>

          {referral.referrals.length > 0 && (
            <List
              size="small"
              className="mt-3"
              dataSource={referral.referrals.slice(0, 5)}
              renderItem={(item) => (
                <List.Item className="!px-0">
                  <span className="text-sm text-[var(--apple-text)]">
                    {item.username}
                  </span>
                  <span className="text-xs text-[var(--apple-text-tertiary)]">
                    {item.created_at
                      ? new Date(item.created_at).toLocaleString()
                      : ''}
                  </span>
                </List.Item>
              )}
            />
          )}
        </Card>
      )}

      {/* Checkin */}
      <Card
        style={{ borderRadius: 20 }}
        title={
          <span className="flex items-center gap-2 text-base font-semibold">
            <CalendarOutlined /> 每日签到
          </span>
        }
      >
        <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-baseline gap-2">
              <span className="text-3xl font-bold text-[var(--apple-blue)]">
                {checkin?.current_streak ?? 0}
              </span>
              <span className="text-sm text-[var(--apple-text-secondary)]">天连续签到</span>
              {(checkin?.current_streak ?? 0) >= 3 && (
                <FireOutlined style={{ color: '#FF9500', fontSize: 20 }} />
              )}
            </div>
            {checkin?.next_milestone && checkin.days_to_next ? (
              <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
                再签 {checkin.days_to_next} 天可获得里程碑奖励（第 {checkin.next_milestone} 天）
              </div>
            ) : (
              <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
                每日签到累积奖励
              </div>
            )}
          </div>
          <Button
            type="primary"
            size="large"
            disabled={checkin?.checked_in_today || tasks?.cap_reached}
            loading={checkinLoading}
            onClick={handleCheckin}
            style={{ minWidth: 140 }}
          >
            {checkin?.checked_in_today ? '今日已签到' : '立即签到'}
          </Button>
        </div>
      </Card>

      {/* Tasks */}
      <Card
        style={{ borderRadius: 20 }}
        title={
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-base font-semibold">任务奖励</span>
            <Text type="secondary" style={{ fontSize: 12 }}>
              累计 {granted} 天 / 上限 {capDays} 天
            </Text>
          </div>
        }
      >
        <Progress
          percent={capPercent}
          showInfo={false}
          strokeColor={tasks?.cap_reached ? '#8E8E93' : 'var(--apple-blue)'}
          trailColor="#E5E5EA"
        />
        {tasks?.cap_reached && (
          <div className="mt-2 text-xs text-[var(--apple-text-secondary)]">
            已达到任务奖励上限，剩余任务将不再发放天数
          </div>
        )}

        <div className="mt-4 space-y-3">
          {tasks?.tasks.map((task) => {
            const disabled = (tasks.cap_reached && !task.completed) || taskLoadingSlug !== null
            return (
              <div
                key={task.slug}
                className="flex flex-col gap-3 rounded-2xl bg-[#F9F9FB] p-4 sm:flex-row sm:items-center"
                style={{ opacity: tasks.cap_reached && !task.completed ? 0.55 : 1 }}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-[var(--apple-text)]">{task.title}</span>
                    <Tag color="blue" style={{ borderRadius: 6 }}>
                      +{task.reward_days} 天
                    </Tag>
                    {task.completed && (
                      <Tag icon={<CheckCircleFilled />} color="success" style={{ borderRadius: 6 }}>
                        已完成{task.granted_days ? ` · 已获得 ${task.granted_days} 天` : ''}
                      </Tag>
                    )}
                  </div>
                  {task.description && (
                    <div className="mt-1 text-sm text-[var(--apple-text-secondary)]">
                      {task.description}
                    </div>
                  )}
                </div>
                <Button
                  type={task.completed ? 'default' : 'primary'}
                  disabled={task.completed || disabled}
                  loading={taskLoadingSlug === task.slug}
                  onClick={() => handleClaimTask(task.slug)}
                  style={{ minWidth: 100 }}
                >
                  {task.completed ? '已领取' : '立即领取'}
                </Button>
              </div>
            )
          })}
          {(!tasks || tasks.tasks.length === 0) && (
            <div className="rounded-2xl bg-[#F9F9FB] py-8 text-center text-sm text-[var(--apple-text-secondary)]">
              暂无任务
            </div>
          )}
        </div>
      </Card>

      {/* Plans */}
      <Card
        style={{ borderRadius: 20 }}
        title={<span className="text-base font-semibold">购买套餐</span>}
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <PlanCard
            title="月卡"
            price={plans?.monthly_price ?? 9.9}
            unit="/ 月"
          />
          <PlanCard
            title="年卡"
            price={plans?.yearly_price ?? 59.9}
            unit="/ 年"
            badge="省 52%"
            highlight
          />
          <PlanCard
            title="永久"
            price={plans?.lifetime_price ?? 99.9}
            unit="一次买断"
          />
        </div>
        <div className="mt-3 text-center text-xs text-[var(--apple-text-tertiary)]">
          支付功能暂未开放，敬请期待
        </div>
      </Card>
    </div>
  )
}

interface PlanCardProps {
  title: string
  price: number
  unit: string
  badge?: string
  highlight?: boolean
}

function PlanCard({ title, price, unit, badge, highlight }: PlanCardProps) {
  return (
    <div
      className="relative flex flex-col rounded-2xl border p-5 transition-all"
      style={{
        borderColor: highlight ? 'var(--apple-blue)' : 'var(--apple-border)',
        background: highlight ? 'rgba(0,122,255,0.04)' : '#FFFFFF',
      }}
    >
      {badge && (
        <div
          className="absolute -top-2 right-4 rounded-full px-2 py-0.5 text-xs font-semibold text-white"
          style={{ background: 'var(--apple-orange)' }}
        >
          {badge}
        </div>
      )}
      <div className="text-sm font-medium text-[var(--apple-text-secondary)]">{title}</div>
      <div className="mt-2 flex items-baseline gap-1">
        <span className="text-2xl font-bold text-[var(--apple-text)]">¥{price}</span>
        <span className="text-xs text-[var(--apple-text-secondary)]">{unit}</span>
      </div>
      <Button block disabled style={{ marginTop: 16 }}>
        暂未开放购买
      </Button>
    </div>
  )
}
