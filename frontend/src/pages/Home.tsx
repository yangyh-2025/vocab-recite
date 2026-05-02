import { useState, useEffect, useCallback, memo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Button,
  Input,
  Space,
  message,
  Popconfirm,
  Pagination,
  Modal,
  Spin,
  Tag,
  Checkbox,
} from 'antd'
import {
  PlusOutlined,
  DeleteOutlined,
  FileExcelOutlined,
  ThunderboltOutlined,
  HistoryOutlined,
} from '@ant-design/icons'
import { wordApi, studyApi } from '../services/api'
import WordImportModal from '../components/WordImportModal'
import ArticleConfigModal from '../components/ArticleConfigModal'
import SegmentedControl from '../components/SegmentedControl'
import type { SegmentedItem } from '../components/SegmentedControl'
import { useAuth } from '../contexts/AuthContext'

type WordStatus = 'review' | 'new' | 'mastered'

interface StatusWord {
  word_id: number
  word: string
  gen_count: number
  srs_status: number | null
  mastered_manual: number | null
  next_due_date: string | null
  repetitions: number | null
  lapses: number | null
}

const PAGE_SIZE = 30

function formatDueLabel(nextDue: string | null): string {
  if (!nextDue) return '待安排'
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const due = new Date(nextDue)
  due.setHours(0, 0, 0, 0)
  const diffMs = due.getTime() - today.getTime()
  const diffDays = Math.round(diffMs / 86400000)
  if (diffDays === 0) return '今日待复习'
  if (diffDays < 0) return `逾期 ${-diffDays} 天`
  if (diffDays === 1) return '明日复习'
  return `${diffDays} 天后复习`
}

/* ===== 状态标签 ===== */
function StatusBadge({ status, item }: { status: WordStatus; item: StatusWord }) {
  if (status === 'review') {
    return (
      <Tag
        color="orange"
        className="!m-0 rounded-full"
        style={{
          backgroundColor: 'rgba(255,149,0,0.12)',
          color: 'var(--apple-orange)',
        }}
      >
        待复习 · {formatDueLabel(item.next_due_date)}
      </Tag>
    )
  }
  if (status === 'mastered') {
    const isManual = item.mastered_manual === 1
    return (
      <Tag
        className="!m-0 rounded-full"
        style={{
          backgroundColor: isManual
            ? 'rgba(0,122,255,0.12)'
            : 'rgba(52,199,89,0.14)',
          color: isManual ? 'var(--apple-blue)' : 'var(--apple-green)',
        }}
      >
        {isManual ? '已学会' : '已掌握'}
      </Tag>
    )
  }
  return (
    <Tag
      className="!m-0 rounded-full"
      style={{
        backgroundColor: 'rgba(142,142,147,0.14)',
        color: 'var(--apple-text-secondary)',
      }}
    >
      未学习
    </Tag>
  )
}

/* ===== 单词卡片 ===== */
const WordRow = memo(function WordRow({
  item,
  status,
  selected,
  onJump,
  onDelete,
  onToggleSelect,
  onMaster,
  onReset,
}: {
  item: StatusWord
  status: WordStatus
  selected: boolean
  onJump: (word: string) => void
  onDelete: (id: number) => void
  onToggleSelect: (id: number) => void
  onMaster: (word_id: number) => void
  onReset: (word_id: number) => void
}) {
  return (
    <div className="mobile-card flex items-center gap-3">
      <Checkbox
        checked={selected}
        onChange={(e) => {
          e.stopPropagation()
          onToggleSelect(item.word_id)
        }}
        onClick={(e) => e.stopPropagation()}
        className="shrink-0"
      />
      <button
        type="button"
        onClick={() => onJump(item.word)}
        className="min-w-0 flex-1 text-left"
      >
        <div className="truncate text-[15px] font-medium text-[var(--apple-text)]">
          {item.word}
        </div>
        <div className="mt-1 text-xs text-[var(--apple-text-secondary)]">
          已生成 {item.gen_count} 次
          {status === 'review' && item.lapses != null && item.lapses > 0 && (
            <span className="ml-2">· 失误 {item.lapses}</span>
          )}
        </div>
      </button>
      {status !== 'mastered' && (
        <div className="hidden shrink-0 md:flex md:items-center md:gap-0">
          <Button type="link" size="small" className="px-1" onClick={(e) => { e.stopPropagation(); onMaster(item.word_id) }}>
            已学会
          </Button>
          <Button type="link" size="small" className="px-1 text-[var(--apple-text-tertiary)]" onClick={(e) => { e.stopPropagation(); onMaster(item.word_id) }}>
            移除
          </Button>
        </div>
      )}
      {status === 'mastered' && (
        <Button type="link" size="small" className="hidden shrink-0 px-1 md:inline" onClick={(e) => { e.stopPropagation(); onReset(item.word_id) }}>
          转入未学习
        </Button>
      )}
      <div className="shrink-0">
        <StatusBadge status={status} item={item} />
      </div>
      <Popconfirm
        title="确认删除？"
        onConfirm={() => onDelete(item.word_id)}
      >
        <Button
          type="text"
          danger
          size="small"
          icon={<DeleteOutlined />}
          className="shrink-0"
        />
      </Popconfirm>
    </div>
  )
})

const TAB_ITEMS: SegmentedItem[] = [
  { key: 'review', label: '待复习' },
  { key: 'new', label: '未学习' },
  { key: 'mastered', label: '已学会' },
]

export default function Home() {
  const [tab, setTab] = useState<WordStatus>('review')
  const [items, setItems] = useState<StatusWord[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [search, setSearch] = useState('')
  const [importOpen, setImportOpen] = useState(false)
  const [genOpen, setGenOpen] = useState(false)
  const [fabOpen, setFabOpen] = useState(false)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const navigate = useNavigate()
  const { user } = useAuth()

  const requireMember = useCallback((): boolean => {
    if (user?.is_member) return true
    Modal.confirm({
      title: '需要会员',
      content: '生成文章功能仅会员可用。当前可前往会员中心领取奖励或开通会员。',
      okText: '前往会员中心',
      cancelText: '取消',
      onOk: () => navigate('/membership'),
    })
    return false
  }, [user, navigate])

  const handleOpenGen = useCallback(() => {
    if (!requireMember()) return
    setGenOpen(true)
  }, [requireMember])

  const fetchByStatus = useCallback(
    async (s: WordStatus, p: number) => {
      setLoading(true)
      try {
        const res = await wordApi.getByStatus(s, p, PAGE_SIZE)
        const data = res.data || {}
        setItems(Array.isArray(data.items) ? data.items : [])
        setTotal(typeof data.total === 'number' ? data.total : 0)
      } catch {
        message.error('获取单词列表失败')
        setItems([])
        setTotal(0)
      } finally {
        setLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    fetchByStatus(tab, page)
  }, [tab, page, fetchByStatus])

  const handleTabChange = useCallback((key: string) => {
    setTab(key as WordStatus)
    setPage(1)
    setSelectedIds(new Set())
  }, [])

  const handleToggleSelect = useCallback((id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }, [])

  const handleSelectAll = useCallback(() => {
    setSelectedIds(new Set(items.map((i) => i.word_id)))
  }, [items])

  const handleClearSelect = useCallback(() => {
    setSelectedIds(new Set())
  }, [])

  const handleBatchDelete = useCallback(async () => {
    if (selectedIds.size === 0) return
    Modal.confirm({
      title: `确认删除选中的 ${selectedIds.size} 个单词？`,
      onOk: async () => {
        try {
          await wordApi.batchDelete(Array.from(selectedIds))
          message.success('删除成功')
          setSelectedIds(new Set())
          fetchByStatus(tab, page)
        } catch {
          message.error('删除失败')
        }
      },
    })
  }, [selectedIds, tab, page, fetchByStatus])

  const handleBatchGen = useCallback(() => {
    if (!requireMember()) return
    if (selectedIds.size === 0) {
      message.warning('请至少选择一个单词')
      return
    }
    setGenOpen(true)
  }, [selectedIds, requireMember])

  const handleMaster = useCallback(
    async (wordId: number) => {
      try {
        await studyApi.batchMaster([wordId])
        message.success('已标记为已学会')
        fetchByStatus(tab, page)
      } catch {
        message.error('操作失败')
      }
    },
    [tab, page, fetchByStatus],
  )

  const handleReset = useCallback(
    async (wordId: number) => {
      try {
        await studyApi.batchReset([wordId])
        message.success('已转入未学习')
        fetchByStatus(tab, page)
      } catch {
        message.error('操作失败')
      }
    },
    [tab, page, fetchByStatus],
  )

  const handleDelete = useCallback(
    async (id: number) => {
      try {
        await wordApi.delete(id)
        message.success('删除成功')
        fetchByStatus(tab, page)
      } catch {
        message.error('删除失败')
      }
    },
    [tab, page, fetchByStatus],
  )

  const handleJump = useCallback(
    (word: string) => {
      navigate(`/dictionary?q=${encodeURIComponent(word)}`)
    },
    [navigate],
  )

  // Client-side filter on search
  const filtered = search.trim()
    ? items.filter((i) =>
        i.word.toLowerCase().includes(search.trim().toLowerCase()),
      )
    : items

  const emptyHint =
    tab === 'review'
      ? '暂无待复习的单词'
      : tab === 'mastered'
        ? '还没有已学会的单词'
        : '暂无未学习的单词，可点击导入'

  return (
    <div className="space-y-4 page-fade-in">
      {/* Desktop Toolbar */}
      <div className="hidden md:flex items-center justify-between gap-4">
        <Space className="flex-wrap">
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setImportOpen(true)}
            className="rounded-xl"
          >
            导入单词
          </Button>
          <Button
            icon={<FileExcelOutlined />}
            onClick={() => setImportOpen(true)}
            className="rounded-xl"
          >
            Excel导入
          </Button>
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            onClick={handleOpenGen}
            className="rounded-xl"
          >
            生成文章
          </Button>
        </Space>
        <Space>
          <Button
            icon={<HistoryOutlined />}
            onClick={() => navigate('/history')}
            className="rounded-xl"
          >
            历史记录
          </Button>
          <Input.Search
            placeholder="搜索单词"
            allowClear
            onSearch={(v) => setSearch(v)}
            onChange={(e) => {
              if (e.target.value === '') setSearch('')
            }}
            className="apple-search w-full md:max-w-xs"
          />
        </Space>
      </div>

      {/* Mobile Search */}
      <div className="md:hidden">
        <Input.Search
          placeholder="搜索单词"
          allowClear
          onSearch={(v) => setSearch(v)}
          onChange={(e) => {
            if (e.target.value === '') setSearch('')
          }}
          className="apple-search"
        />
      </div>

      {/* Segmented Tabs */}
      <SegmentedControl
        items={TAB_ITEMS}
        value={tab}
        onChange={handleTabChange}
      />

      {/* New tab banner */}
      {tab === 'new' && (
        <div className="mb-3 rounded-2xl bg-[var(--apple-blue)]/10 p-3 text-sm text-[var(--apple-blue)]">
          ✨ 系统会自动按每日 20 张额度，把未学习的词排入今日学习计划
        </div>
      )}

      {/* Batch actions bar */}
      {selectedIds.size > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-white p-3 shadow-[var(--apple-shadow-md)]">
          <span className="text-sm font-medium">已选 {selectedIds.size} 个</span>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Button type="link" size="small" onClick={handleSelectAll}>全选本页</Button>
            <Button type="link" size="small" onClick={handleClearSelect}>取消全选</Button>
            <Button size="small" danger onClick={handleBatchDelete}>批量删除</Button>
            <Button
              type="primary"
              size="small"
              icon={<ThunderboltOutlined />}
              onClick={handleBatchGen}
            >
              生成文章
            </Button>
          </div>
        </div>
      )}

      {/* List */}
      {loading ? (
        <div className="rounded-2xl bg-white py-16 text-center shadow-[var(--apple-shadow-md)]">
          <Spin />
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-2xl bg-white py-16 text-center text-[var(--apple-text-secondary)] shadow-[var(--apple-shadow-md)]">
          <div className="mb-2 text-4xl">📚</div>
          <p className="text-sm">{emptyHint}</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-0 md:grid-cols-2 md:gap-4">
          {filtered.map((it) => (
            <WordRow
              key={it.word_id}
              item={it}
              status={tab}
              selected={selectedIds.has(it.word_id)}
              onJump={handleJump}
              onDelete={handleDelete}
              onToggleSelect={handleToggleSelect}
              onMaster={handleMaster}
              onReset={handleReset}
            />
          ))}
        </div>
      )}

      {/* Pagination */}
      {total > PAGE_SIZE && (
        <div className="flex justify-center pt-2">
          <Pagination
            current={page}
            pageSize={PAGE_SIZE}
            total={total}
            size="small"
            showSizeChanger={false}
            onChange={(p) => {
              setPage(p)
              setSelectedIds(new Set())
            }}
          />
        </div>
      )}

      {/* Mobile FAB */}
      <div className="md:hidden">
        {fabOpen && (
          <>
            <div
              className="fixed inset-0 z-[89] bg-black/20"
              onClick={() => setFabOpen(false)}
            />
            <div className="fixed right-5 bottom-[calc(76px+var(--safe-bottom))] z-[91] flex flex-col items-end gap-3">
              <button
                className="flex items-center gap-2 rounded-full bg-white px-4 py-3 text-sm font-medium text-[var(--apple-text)] shadow-lg transition-transform active:scale-95"
                onClick={() => {
                  setImportOpen(true)
                  setFabOpen(false)
                }}
              >
                <PlusOutlined />
                导入单词
              </button>
              <button
                className="flex items-center gap-2 rounded-full bg-[var(--apple-blue)] px-4 py-3 text-sm font-medium text-white shadow-lg transition-transform active:scale-95"
                onClick={() => {
                  setFabOpen(false)
                  handleOpenGen()
                }}
              >
                <ThunderboltOutlined />
                生成文章
              </button>
            </div>
          </>
        )}
        <button className="fab md:hidden" onClick={() => setFabOpen(!fabOpen)}>
          {fabOpen ? (
            <svg
              width="24"
              height="24"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeLinecap="round"
            >
              <line x1="6" y1="6" x2="18" y2="18" />
              <line x1="18" y1="6" x2="6" y2="18" />
            </svg>
          ) : (
            <PlusOutlined />
          )}
        </button>
      </div>

      <WordImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        onSuccess={() => fetchByStatus(tab, page)}
      />
      <ArticleConfigModal
        open={genOpen}
        selectedWords={Array.from(selectedIds)}
        onClose={() => setGenOpen(false)}
        onSuccess={(id) => {
          setSelectedIds(new Set())
          navigate(`/article/${id}`)
        }}
      />
    </div>
  )
}
