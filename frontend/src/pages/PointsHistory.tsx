import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Card, Table, Tag, message, Skeleton } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { ArrowLeftOutlined } from '@ant-design/icons'
import { pointsApi, PointLedgerItem } from '../lib/api'

const SOURCE_LABELS: Record<string, { label: string; color: string }> = {
  task: { label: '任务', color: 'blue' },
  checkin: { label: '签到', color: 'cyan' },
  redeem: { label: '兑换', color: 'orange' },
  admin: { label: '管理员', color: 'purple' },
  referral: { label: '邀请', color: 'magenta' },
  easter_egg: { label: '彩蛋', color: 'gold' },
  card: { label: 'PRO 卡兑换', color: 'geekblue' },
}

function sourceTag(source: string) {
  const cfg = SOURCE_LABELS[source] ?? { label: source, color: 'default' }
  return (
    <Tag color={cfg.color} style={{ borderRadius: 6, margin: 0 }}>
      {cfg.label}
    </Tag>
  )
}

function formatDateTime(iso: string): string {
  if (!iso) return '-'
  try {
    return new Date(iso).toLocaleString()
  } catch {
    return iso
  }
}

const PAGE_SIZE = 20

export default function PointsHistory() {
  const [items, setItems] = useState<PointLedgerItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [firstLoad, setFirstLoad] = useState(true)

  const fetchPage = useCallback(async (p: number) => {
    setLoading(true)
    try {
      const offset = (p - 1) * PAGE_SIZE
      const res = await pointsApi.ledger(PAGE_SIZE, offset)
      setItems(res.items)
      setTotal(res.total)
      setPage(p)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || err?.message || '加载失败')
    } finally {
      setLoading(false)
      setFirstLoad(false)
    }
  }, [])

  useEffect(() => {
    void fetchPage(1)
  }, [fetchPage])

  const columns: ColumnsType<PointLedgerItem> = [
    {
      title: '时间',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 180,
      render: (v: string) => (
        <span className="text-xs text-[var(--apple-text-secondary)]">{formatDateTime(v)}</span>
      ),
    },
    {
      title: '类型',
      dataIndex: 'source',
      key: 'source',
      width: 110,
      render: (v: string) => sourceTag(v),
    },
    {
      title: '变动',
      dataIndex: 'delta',
      key: 'delta',
      width: 100,
      align: 'right',
      render: (v: number) => (
        <span
          className="font-semibold"
          style={{ color: v >= 0 ? '#34C759' : '#FF3B30' }}
        >
          {v >= 0 ? `+${v}` : v}
        </span>
      ),
    },
    {
      title: '余额',
      dataIndex: 'balance_after',
      key: 'balance_after',
      width: 100,
      align: 'right',
      render: (v: number) => <span className="text-[var(--apple-text)]">{v}</span>,
    },
    {
      title: '备注',
      key: 'description',
      render: (_, row) => (
        <span className="text-xs text-[var(--apple-text-secondary)]">
          {row.description || row.ref_id || '-'}
        </span>
      ),
    },
  ]

  return (
    <div className="page-fade-in mx-auto max-w-4xl space-y-4">
      <div>
        <Link
          to="/points"
          className="inline-flex items-center gap-1 text-sm text-[var(--apple-blue)] hover:underline"
        >
          <ArrowLeftOutlined /> 返回积分中心
        </Link>
      </div>

      <Card
        style={{ borderRadius: 20 }}
        title={<span className="text-base font-semibold">积分明细</span>}
      >
        {firstLoad ? (
          <Skeleton active paragraph={{ rows: 6 }} />
        ) : (
          <Table<PointLedgerItem>
            rowKey="id"
            columns={columns}
            dataSource={items}
            loading={loading}
            scroll={{ x: 600 }}
            pagination={{
              current: page,
              pageSize: PAGE_SIZE,
              total,
              showSizeChanger: false,
              onChange: (p) => fetchPage(p),
            }}
            locale={{ emptyText: '暂无记录' }}
          />
        )}
      </Card>
    </div>
  )
}
