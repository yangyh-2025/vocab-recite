import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Card,
  Button,
  Input,
  message,
  Skeleton,
  List,
  Modal,
} from 'antd'
import {
  CrownOutlined,
  GiftOutlined,
  CopyOutlined,
  TeamOutlined,
  RightOutlined,
  HistoryOutlined,
} from '@ant-design/icons'
import { api } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'

interface MembershipStatus {
  is_member: boolean
  member_until?: string | null
  days_left: number
  has_used_trial: boolean
}

interface PlansResponse {
  monthly_price: number
  yearly_price: number
  lifetime_price: number
}

interface ReferralInfo {
  invite_code: string
  reward_days?: number
  reward_points?: number
  referral_count: number
  total_days_granted?: number
  total_points_granted?: number
  referrals: { username: string; created_at: string }[]
}

interface RedeemPreview {
  value_type: 'days' | 'points'
  days: number
  points: number
  description?: string | null
  valid: boolean
  reason?: string | null
}

interface RedeemResult {
  success: boolean
  message: string
  value_type?: 'days' | 'points'
  days?: number
  points?: number
  points_balance?: number | null
}

interface RedemptionHistoryItem {
  code: string
  value_type: 'days' | 'points'
  value: number
  description: string | null
  redeemed_at: string
}

interface RedemptionHistoryResponse {
  redemptions: RedemptionHistoryItem[]
}

export default function Membership() {
  const auth = useAuth()
  const [status, setStatus] = useState<MembershipStatus | null>(null)
  const [plans, setPlans] = useState<PlansResponse | null>(null)
  const [referral, setReferral] = useState<ReferralInfo | null>(null)
  const [loading, setLoading] = useState(true)
  const [redeemCode, setRedeemCode] = useState('')
  const [redeeming, setRedeeming] = useState(false)
  const [historyVisible, setHistoryVisible] = useState(false)
  const [historyData, setHistoryData] = useState<RedemptionHistoryItem[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)

  const fetchAll = useCallback(async () => {
    try {
      const [s, p, r] = await Promise.all([
        api.get<MembershipStatus>('/api/membership/status'),
        api.get<PlansResponse>('/api/membership/plans'),
        api.get<ReferralInfo>('/api/referral/info'),
      ])
      setStatus(s.data)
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
    const code = redeemCode.trim()
    if (!code) {
      message.warning('请输入兑换码')
      return
    }
    setRedeeming(true)
    let preview: RedeemPreview
    try {
      // Step 1: preview the redeem code to know what user will get
      const previewRes = await api.post<RedeemPreview>(
        '/api/membership/redeem/preview',
        { code },
      )
      preview = previewRes.data
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '兑换码校验失败')
      setRedeeming(false)
      return
    }

    // Step 2: if backend says invalid, show error and abort
    if (!preview.valid) {
      message.error(preview.reason || '兑换码无效')
      setRedeeming(false)
      return
    }

    // Step 3: build confirmation content based on value_type
    const confirmContent = (
      <div>
        {preview.value_type === 'points' ? (
          <>
            将兑换 <b>{preview.points} 积分</b>，确认继续？
          </>
        ) : (
          <>
            将兑换 <b>{preview.days} 天</b> 会员，确认继续？
          </>
        )}
        {preview.description && (
          <div className="mt-2 text-xs text-[var(--apple-text-tertiary)]">
            {preview.description}
          </div>
        )}
      </div>
    )

    Modal.confirm({
      title: '确认兑换',
      content: confirmContent,
      okText: '确认兑换',
      cancelText: '取消',
      onCancel: () => {
        setRedeeming(false)
      },
      onOk: async () => {
        try {
          const res = await api.post<RedeemResult>('/api/membership/redeem', {
            code,
          })
          if (res.data.success) {
            const valueType = res.data.value_type || preview.value_type
            const successText =
              valueType === 'points'
                ? `已成功兑换 ${res.data.points ?? preview.points} 积分`
                : `已成功兑换 ${res.data.days ?? preview.days} 天会员`
            Modal.success({
              title: '兑换成功',
              content: successText,
            })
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
      },
    })
  }

  const fetchHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const res = await api.get<RedemptionHistoryResponse>('/api/membership/redeem-history')
      setHistoryData(res.data.redemptions)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '加载兑换记录失败')
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  const openHistory = useCallback(() => {
    setHistoryVisible(true)
    void fetchHistory()
  }, [fetchHistory])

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
        sub: '完成下方任务可获得积分，兑换会员体验',
        gradient: 'linear-gradient(135deg, #8E8E93 0%, #636366 100%)',
      }
    }
    return {
      title: '试用中',
      sub: '欢迎来到文中背单词，享受 7 天 PRO 体验',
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

      {/* Points center quick link */}
      <Link
        to="/points"
        className="flex items-center justify-between rounded-2xl bg-[rgba(0,122,255,0.08)] px-5 py-4 transition-all hover:bg-[rgba(0,122,255,0.14)]"
      >
        <div>
          <div className="text-base font-semibold text-[var(--apple-blue)]">前往积分中心</div>
          <div className="mt-0.5 text-xs text-[var(--apple-text-secondary)]">
            查看任务、签到日历，兑换 PRO 卡
          </div>
        </div>
        <RightOutlined style={{ color: 'var(--apple-blue)' }} />
      </Link>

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
          <Button
            size="large"
            icon={<HistoryOutlined />}
            onClick={openHistory}
            style={{ minWidth: 120 }}
          >
            兑换历史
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
              {referral.reward_days ?? 7} 天 PRO 会员
            </span>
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

          <div className="mt-4 flex items-center justify-between rounded-2xl bg-[var(--apple-light-gray)] px-4 py-3 text-sm">
            <span className="text-[var(--apple-text-secondary)]">已邀请人数</span>
            <span className="font-semibold text-[var(--apple-text)]">
              {referral.referral_count} 人 · 累计获得{' '}
              <span className="text-[var(--apple-blue)]">
                {referral.total_days_granted ?? referral.total_points_granted ?? 0}
              </span>{' '}
              天会员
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

      {/* Redemption History Modal */}
      <Modal
        open={historyVisible}
        title="兑换历史"
        onCancel={() => setHistoryVisible(false)}
        footer={null}
      >
        {historyLoading ? (
          <Skeleton active paragraph={{ rows: 4 }} />
        ) : historyData.length === 0 ? (
          <div className="py-8 text-center text-sm text-[var(--apple-text-secondary)]">
            暂无兑换记录
          </div>
        ) : (
          <List
            size="small"
            dataSource={historyData}
            renderItem={(item) => (
              <List.Item className="!px-0">
                <div className="flex w-full flex-col gap-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-sm font-semibold text-[var(--apple-text)]">
                      {item.code}
                    </span>
                    <span className="text-sm font-semibold text-[var(--apple-blue)]">
                      {item.value_type === 'days'
                        ? `${item.value} 天`
                        : `${item.value} 积分`}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-[var(--apple-text-secondary)]">
                      {item.value_type === 'days' ? '会员天数' : '积分'}
                    </span>
                    <span className="text-xs text-[var(--apple-text-tertiary)]">
                      {new Date(item.redeemed_at).toLocaleString()}
                    </span>
                  </div>
                  {item.description && (
                    <div className="text-xs text-[var(--apple-text-tertiary)]">
                      {item.description}
                    </div>
                  )}
                </div>
              </List.Item>
            )}
          />
        )}
      </Modal>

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
        background: highlight ? 'rgba(0,122,255,0.04)' : 'var(--apple-card-bg)',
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
