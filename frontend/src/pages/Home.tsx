import { useState, useEffect, useMemo, useCallback, memo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Table,
  Button,
  Input,
  Space,
  message,
  Popconfirm,
  Collapse,
  Pagination,
  Checkbox,
  Modal,
} from 'antd'
import type { TableRowSelection } from 'antd/es/table/interface'
import {
  PlusOutlined,
  DeleteOutlined,
  FileExcelOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import { wordApi } from '../services/api'
import WordImportModal from '../components/WordImportModal'
import ArticleConfigModal from '../components/ArticleConfigModal'
import { useAuth } from '../contexts/AuthContext'

interface Word {
  id: number
  word: string
  gen_count: number
  created_at: string
}

const PAGE_SIZE = 60

/* ===== 移动端单词卡片（性能优化：memo） ===== */
const MobileWordCard = memo(function MobileWordCard({
  record,
  checked,
  onToggle,
  onDelete,
}: {
  record: Word
  checked: boolean
  onToggle: (id: number, checked: boolean) => void
  onDelete: (id: number) => void
}) {
  return (
    <div className="mobile-card flex items-center gap-3">
      <Checkbox
        checked={checked}
        onChange={(e) => onToggle(record.id, e.target.checked)}
      />
      <div className="min-w-0 flex-1">
        <div className="text-[15px] font-medium text-[var(--apple-text)]">
          {record.word}
        </div>
        <div className="mt-1 flex items-center gap-2 text-xs text-[var(--apple-text-secondary)]">
          <span className="rounded-md bg-[#F2F2F7] px-2 py-0.5 font-medium">
            {record.gen_count}次
          </span>
          <span>{new Date(record.created_at).toLocaleDateString()}</span>
        </div>
      </div>
      <Popconfirm
        title="确认删除？"
        onConfirm={() => onDelete(record.id)}
      >
        <Button
          type="text"
          danger
          size="small"
          icon={<DeleteOutlined />}
          className="shrink-0"
        >
          删除
        </Button>
      </Popconfirm>
    </div>
  )
})

export default function Home() {
  const [words, setWords] = useState<Word[]>([])
  const [, setLoading] = useState(false)
  const [search, setSearch] = useState('')
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([])
  const [importOpen, setImportOpen] = useState(false)
  const [genOpen, setGenOpen] = useState(false)
  const [groupPageMap, setGroupPageMap] = useState<Record<number, number>>({})
  const [fabOpen, setFabOpen] = useState(false)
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

  const fetchWords = useCallback(async () => {
    setLoading(true)
    try {
      const res = await wordApi.list({ search, sort: 'gen_count' })
      setWords(res.data)
    } catch {
      message.error('获取单词列表失败')
    } finally {
      setLoading(false)
    }
  }, [search])

  useEffect(() => {
    fetchWords()
  }, [fetchWords])

  const handleDelete = useCallback(async (id: number) => {
    try {
      await wordApi.delete(id)
      message.success('删除成功')
      fetchWords()
    } catch {
      message.error('删除失败')
    }
  }, [fetchWords])

  const handleBatchSelect = useCallback((groupWords: Word[], count: number | 'all') => {
    const ids = (count === 'all' ? groupWords : groupWords.slice(0, count))
      .map((w) => w.id)
    setSelectedRowKeys((prev) => {
      const otherKeys = prev.filter((k) => !ids.includes(k as number))
      const combined = [...otherKeys, ...ids]
      if (combined.length > 30) {
        message.warning('最多只能选择30个词，已自动限制')
        return combined.slice(0, 30)
      }
      return combined
    })
  }, [])

  const handleMobileToggle = useCallback((id: number, checked: boolean) => {
    if (checked) {
      setSelectedRowKeys((prev) => {
        if (prev.length >= 30) {
          message.warning('最多只能选择30个词')
          return prev
        }
        return [...prev, id]
      })
    } else {
      setSelectedRowKeys((prev) => prev.filter((k) => k !== id))
    }
  }, [])

  const grouped = useMemo(() => {
    const g: Record<number, Word[]> = {}
    for (const w of words) {
      if (!g[w.gen_count]) g[w.gen_count] = []
      g[w.gen_count].push(w)
    }
    return g
  }, [words])

  const groupKeys = useMemo(() => {
    return Object.keys(grouped)
      .map(Number)
      .sort((a, b) => a - b)
  }, [grouped])

  const columns = useMemo(() => [
    { title: '单词', dataIndex: 'word', key: 'word' },
    {
      title: '已生成次数',
      dataIndex: 'gen_count',
      key: 'gen_count',
      render: (v: number) =>
        v > 0 ? (
          <span className="rounded-md bg-[#F2F2F7] px-2 py-0.5 text-xs font-medium">
            {v}
          </span>
        ) : (
          <span className="rounded-md bg-[#F2F2F7] px-2 py-0.5 text-xs font-medium text-[var(--apple-text-tertiary)]">
            0
          </span>
        ),
    },
    {
      title: '添加时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v: string) => new Date(v).toLocaleString(),
    },
    {
      title: '操作',
      key: 'action',
      render: (_: unknown, record: Word) => (
        <Popconfirm
          title="确认删除？"
          onConfirm={() => handleDelete(record.id)}
        >
          <Button type="text" danger icon={<DeleteOutlined />}>
            删除
          </Button>
        </Popconfirm>
      ),
    },
  ], [handleDelete])

  const getRowSelection = useCallback((groupWords: Word[]): TableRowSelection<Word> => ({
    selectedRowKeys: selectedRowKeys.filter((k) =>
      groupWords.some((w) => w.id === k)
    ),
    onChange: (keys) => {
      if (keys.length > 30) {
        message.warning('最多只能选择30个词')
        keys = keys.slice(0, 30)
      }
      const groupIds = new Set(groupWords.map((w) => w.id))
      const otherKeys = selectedRowKeys.filter((k) => !groupIds.has(k as number))
      setSelectedRowKeys([...otherKeys, ...keys])
    },
  }), [selectedRowKeys])

  const handleGroupPageChange = useCallback((genCount: number, page: number) => {
    setGroupPageMap((prev) => ({ ...prev, [genCount]: page }))
  }, [])

  const renderGroupHeader = useCallback((genCount: number, groupWords: Word[]) => {
    const count = groupWords.length
    const isZero = genCount === 0
    return (
      <div className="flex w-full flex-wrap items-center gap-2">
        <span className="font-semibold text-[var(--apple-text)]">
          {isZero ? '0次（未生成）' : `${genCount}次`}
        </span>
        <span className="text-[13px] text-[var(--apple-text-secondary)]">{count} 个单词</span>
        <Space
          size="small"
          className="ml-auto shrink-0"
          onClick={(e) => e.stopPropagation()}
        >
          <Button
            size="small"
            className="rounded-lg"
            onClick={() => handleBatchSelect(groupWords, 'all')}
          >
            全选
          </Button>
          {count > 30 && (
            <Button
              size="small"
              className="rounded-lg"
              onClick={() => handleBatchSelect(groupWords, 30)}
            >
              前30
            </Button>
          )}
          {count > 60 && (
            <Button
              size="small"
              className="rounded-lg"
              onClick={() => handleBatchSelect(groupWords, 60)}
            >
              前60
            </Button>
          )}
        </Space>
      </div>
    )
  }, [handleBatchSelect])

  const collapseItems = useMemo(() => groupKeys.map((genCount) => {
    const groupWords = grouped[genCount]
    const page = groupPageMap[genCount] || 1
    const start = (page - 1) * PAGE_SIZE
    const pagedWords = groupWords.slice(start, start + PAGE_SIZE)

    return {
      key: String(genCount),
      label: renderGroupHeader(genCount, groupWords),
      children: (
        <>
          {/* Desktop Table */}
          <div className="hidden md:block">
            <Table
              rowKey="id"
              dataSource={pagedWords}
              columns={columns}
              pagination={false}
              size="small"
              rowSelection={getRowSelection(groupWords)}
            />
          </div>
          {/* Mobile Card List */}
          <div className="block md:hidden">
            {pagedWords.map((record) => (
              <MobileWordCard
                key={record.id}
                record={record}
                checked={selectedRowKeys.includes(record.id)}
                onToggle={handleMobileToggle}
                onDelete={handleDelete}
              />
            ))}
          </div>
          {groupWords.length > PAGE_SIZE && (
            <div className="mt-3 flex justify-end">
              <Pagination
                current={page}
                pageSize={PAGE_SIZE}
                total={groupWords.length}
                size="small"
                onChange={(p) => handleGroupPageChange(genCount, p)}
              />
            </div>
          )}
        </>
      ),
    }
  }), [groupKeys, grouped, groupPageMap, columns, getRowSelection, selectedRowKeys, handleMobileToggle, handleDelete, handleGroupPageChange, renderGroupHeader])

  const selectedCount = selectedRowKeys.length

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
            disabled={!selectedCount || selectedCount > 30}
            onClick={handleOpenGen}
            className="rounded-xl"
          >
            生成文章 ({selectedCount}/30)
          </Button>
          {selectedCount > 30 && (
            <span className="text-[13px] text-[var(--apple-red)]">最多选择30个词</span>
          )}
        </Space>
        <Input.Search
          placeholder="搜索单词"
          allowClear
          onSearch={(v) => setSearch(v)}
          onChange={(e) => {
            if (e.target.value === '') setSearch('')
          }}
          className="apple-search w-full md:max-w-xs"
        />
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

      {/* Word Groups */}
      {groupKeys.length === 0 ? (
        <div className="rounded-2xl bg-white py-16 text-center text-[var(--apple-text-secondary)] shadow-[var(--apple-shadow-md)]">
          <div className="mb-2 text-4xl">📚</div>
          <p className="text-sm">暂无单词，点击右下角按钮导入</p>
        </div>
      ) : (
        <Collapse
          defaultActiveKey={['0']}
          items={collapseItems}
        />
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
                onClick={() => { setImportOpen(true); setFabOpen(false) }}
              >
                <PlusOutlined />
                导入单词
              </button>
              <button
                className={`flex items-center gap-2 rounded-full px-4 py-3 text-sm font-medium shadow-lg transition-transform active:scale-95 ${
                  selectedCount > 0 && selectedCount <= 30
                    ? 'bg-[var(--apple-blue)] text-white'
                    : 'bg-white text-[var(--apple-text)]'
                }`}
                onClick={() => {
                  if (selectedCount > 0 && selectedCount <= 30) {
                    setFabOpen(false)
                    if (requireMember()) {
                      setGenOpen(true)
                    }
                  } else {
                    message.info('请先选择1-30个单词')
                    setFabOpen(false)
                  }
                }}
              >
                <ThunderboltOutlined />
                生成文章 ({selectedCount})
              </button>
            </div>
          </>
        )}
        <button
          className="fab md:hidden"
          onClick={() => setFabOpen(!fabOpen)}
        >
          {fabOpen ? (
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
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
        onSuccess={fetchWords}
      />
      <ArticleConfigModal
        open={genOpen}
        selectedWords={selectedRowKeys.map(Number)}
        onClose={() => setGenOpen(false)}
        onSuccess={(id) => navigate(`/article/${id}`)}
      />
    </div>
  )
}
