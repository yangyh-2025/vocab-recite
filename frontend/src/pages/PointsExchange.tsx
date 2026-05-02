import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button, Card, Skeleton, Modal, message } from 'antd'
import { ArrowLeftOutlined, CrownOutlined } from '@ant-design/icons'
import { pointsApi, CardInfo } from '../lib/api'
import { useAuth } from '../contexts/AuthContext'

const CARD_GRADIENTS: Record<string, string> = {
  pro_day: 'linear-gradient(135deg, #5B8DEF 0%, #007AFF 100%)',
  pro_week: 'linear-gradient(135deg, #007AFF 0%, #5856D6 100%)',
  pro_month: 'linear-gradient(135deg, #5856D6 0%, #7B5BEF 100%)',
  pro_year: 'linear-gradient(135deg, #7B5BEF 0%, #AF52DE 100%)',
}

const DEFAULT_GRADIENT = 'linear-gradient(135deg, #5B8DEF 0%, #7B5BEF 100%)'

export default function PointsExchange() {
  const auth = useAuth()
  const [cards, setCards] = useState<CardInfo[]>([])
  const [balance, setBalance] = useState<number>(0)
  const [loading, setLoading] = useState(true)
  const [redeeming, setRedeeming] = useState<string | null>(null)

  const fetchAll = useCallback(async () => {
    try {
      const data = await pointsApi.cards()
      setCards(data.items)
      setBalance(data.balance)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }, [message])

  useEffect(() => {
    void fetchAll()
  }, [fetchAll])

  const handleRedeem = (card: CardInfo) => {
    Modal.confirm({
      title: `确认兑换${card.title}？`,
      content: (
        <div>
          <div>将花费 <span className="font-semibold text-[var(--apple-blue)]">{card.points}</span> 积分</div>
          <div className="mt-1">获得 <span className="font-semibold">{card.days}</span> 天 PRO 会员</div>
          <div className="mt-1 text-xs text-[var(--apple-text-tertiary)]">{card.limit}</div>
        </div>
      ),
      okText: '确认兑换',
      cancelText: '取消',
      centered: true,
      onOk: async () => {
        setRedeeming(card.slug)
        try {
          const res = await pointsApi.redeem(card.slug)
          if (res.success) {
            message.success(res.message || `兑换成功，获得 ${card.days} 天 PRO`)
            await Promise.all([fetchAll(), auth.refresh()])
          } else {
            message.error(res.message || '兑换失败')
          }
        } catch (err: any) {
          message.error(err?.response?.data?.detail || err?.message || '兑换失败')
        } finally {
          setRedeeming(null)
        }
      },
    })
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4">
        <Skeleton active paragraph={{ rows: 2 }} />
        <Skeleton active paragraph={{ rows: 6 }} />
      </div>
    )
  }

  return (
    <div className="page-fade-in mx-auto max-w-5xl space-y-4">
      {/* Back link */}
      <div>
        <Link
          to="/points"
          className="inline-flex items-center gap-1 text-sm text-[var(--apple-blue)] hover:underline"
        >
          <ArrowLeftOutlined /> 返回积分中心
        </Link>
      </div>

      {/* Balance header */}
      <Card style={{ borderRadius: 20 }}>
        <div className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <div className="text-xs text-[var(--apple-text-secondary)]">积分余额</div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="text-4xl font-bold text-[var(--apple-blue)]">{balance}</span>
              <span className="text-sm text-[var(--apple-text-secondary)]">积分</span>
            </div>
          </div>
          <div className="text-xs text-[var(--apple-text-tertiary)]">
            通过签到、任务、邀请获得积分
          </div>
        </div>
      </Card>

      {/* Membership exchange section */}
      <h3 className="text-lg font-semibold mb-3">会员兑换</h3>

      {/* Cards grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card) => {
          const insufficient = balance < card.points
          const limited =
            card.slug === 'pro_day' ? card.redeemed_lifetime : card.redeemed_today
          const disabled = insufficient || limited
          let hint: string | null = null
          if (limited) {
            hint = card.slug === 'pro_day' ? '已兑换过（终身仅限一次）' : '今日已兑换'
          } else if (insufficient) {
            hint = `还差 ${card.points - balance} 积分`
          }

          return (
            <Card
              key={card.slug}
              style={{
                borderRadius: 20,
                background: CARD_GRADIENTS[card.slug] ?? DEFAULT_GRADIENT,
                border: 'none',
                color: '#fff',
                overflow: 'hidden',
              }}
              bodyStyle={{ padding: 20, color: '#fff' }}
            >
              <div className="flex h-full flex-col text-white">
                <div className="flex items-center justify-between">
                  <div className="text-2xl font-bold">{card.title}</div>
                  <CrownOutlined style={{ fontSize: 22, opacity: 0.85 }} />
                </div>

                <div className="mt-3">
                  <div className="flex items-baseline gap-1">
                    <span className="text-3xl font-bold leading-none">{card.days}</span>
                    <span className="text-sm opacity-90">天 PRO</span>
                  </div>
                  <div className="mt-2 flex items-baseline gap-1">
                    <span className="text-xl font-semibold">{card.points}</span>
                    <span className="text-xs opacity-90">积分</span>
                  </div>
                </div>

                {card.description && (
                  <div className="mt-2 text-xs opacity-90">{card.description}</div>
                )}

                <div className="mt-3 rounded-lg bg-[rgba(255,255,255,0.15)] px-2 py-1 text-[11px] leading-tight opacity-95">
                  {card.limit}
                </div>

                <div className="mt-auto pt-4">
                  <Button
                    block
                    size="large"
                    disabled={disabled}
                    loading={redeeming === card.slug}
                    onClick={() => handleRedeem(card)}
                    style={
                      disabled
                        ? undefined
                        : {
                            background: 'rgba(255,255,255,0.95)',
                            color: '#1d1d1f',
                            borderColor: 'transparent',
                            fontWeight: 600,
                          }
                    }
                  >
                    {limited
                      ? card.slug === 'pro_day'
                        ? '已兑换'
                        : '今日已兑换'
                      : insufficient
                        ? '积分不足'
                        : '立即兑换'}
                  </Button>
                  {hint && (
                    <div className="mt-2 text-center text-[11px] opacity-90">{hint}</div>
                  )}
                </div>
              </div>
            </Card>
          )
        })}
      </div>

      {cards.length === 0 && (
        <Card style={{ borderRadius: 20 }}>
          <div className="py-8 text-center text-sm text-[var(--apple-text-secondary)]">
            暂无可兑换的卡片
          </div>
        </Card>
      )}

      {/* Other exchange section */}
      <h3 className="text-lg font-semibold mt-8 mb-3">其他兑换</h3>
      <div className="rounded-2xl bg-[#F5F5F7] p-6 text-center text-[var(--apple-text-tertiary)]">
        更多兑换物即将上线
      </div>
    </div>
  )
}
