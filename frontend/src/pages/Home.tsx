import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Table,
  Button,
  Input,
  Space,
  Card,
  Tag,
  message,
  Popconfirm,
  Collapse,
  Pagination,
  Checkbox,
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

interface Word {
  id: number
  word: string
  gen_count: number
  created_at: string
}

const PAGE_SIZE = 60

export default function Home() {
  const [words, setWords] = useState<Word[]>([])
  const [loading, setLoading] = useState(false)
  const [search, setSearch] = useState('')
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([])
  const [importOpen, setImportOpen] = useState(false)
  const [genOpen, setGenOpen] = useState(false)
  const [groupPageMap, setGroupPageMap] = useState<Record<number, number>>({})
  const navigate = useNavigate()

  const fetchWords = async () => {
    setLoading(true)
    try {
      const res = await wordApi.list({ search, sort: 'gen_count' })
      setWords(res.data)
    } catch {
      message.error('获取单词列表失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchWords()
  }, [search])

  const handleDelete = async (id: number) => {
    try {
      await wordApi.delete(id)
      message.success('删除成功')
      fetchWords()
    } catch {
      message.error('删除失败')
    }
  }

  const handleBatchSelect = (groupWords: Word[], count: number | 'all') => {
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
  }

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

  const columns = [
    { title: '单词', dataIndex: 'word', key: 'word' },
    {
      title: '已生成次数',
      dataIndex: 'gen_count',
      key: 'gen_count',
      render: (v: number) =>
        v > 0 ? <Tag color="blue">{v}</Tag> : <Tag>0</Tag>,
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
  ]

  const getRowSelection = (groupWords: Word[]): TableRowSelection<Word> => ({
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
  })

  const handleGroupPageChange = (genCount: number, page: number) => {
    setGroupPageMap((prev) => ({ ...prev, [genCount]: page }))
  }

  const renderGroupHeader = (genCount: number, groupWords: Word[]) => {
    const count = groupWords.length
    const isZero = genCount === 0
    return (
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '8px',
          width: '100%',
          padding: isZero ? '4px 8px' : undefined,
          background: isZero ? '#f6ffed' : undefined,
          borderRadius: isZero ? '6px' : undefined,
        }}
      >
        <span style={{ fontWeight: 600 }}>
          {isZero ? '0次（未生成）' : `${genCount}次`}
        </span>
        <span style={{ color: '#888', fontSize: 13 }}>{count} 个单词</span>
        <Space
          size="small"
          style={{ marginLeft: 'auto', flexShrink: 0 }}
          onClick={(e) => e.stopPropagation()}
        >
          <Button
            size="small"
            onClick={() => handleBatchSelect(groupWords, 'all')}
          >
            全选
          </Button>
          {count > 30 && (
            <Button
              size="small"
              onClick={() => handleBatchSelect(groupWords, 30)}
            >
              前30
            </Button>
          )}
          {count > 60 && (
            <Button
              size="small"
              onClick={() => handleBatchSelect(groupWords, 60)}
            >
              前60
            </Button>
          )}
        </Space>
      </div>
    )
  }

  const renderMobileCard = (record: Word) => (
    <div
      key={record.id}
      style={{
        padding: '12px 16px',
        borderBottom: '1px solid #f0f0f0',
        display: 'flex',
        alignItems: 'center',
        gap: 12,
      }}
    >
      <Checkbox
        checked={selectedRowKeys.includes(record.id)}
        onChange={(e) => {
          if (e.target.checked) {
            if (selectedRowKeys.length >= 30) {
              message.warning('最多只能选择30个词')
              return
            }
            setSelectedRowKeys((prev) => [...prev, record.id])
          } else {
            setSelectedRowKeys((prev) =>
              prev.filter((k) => k !== record.id)
            )
          }
        }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 500, fontSize: 15 }}>{record.word}</div>
        <div style={{ fontSize: 12, color: '#888', marginTop: 2 }}>
          <Tag>{record.gen_count}次</Tag>
          <span style={{ marginLeft: 8 }}>
            {new Date(record.created_at).toLocaleDateString()}
          </span>
        </div>
      </div>
      <Popconfirm
        title="确认删除？"
        onConfirm={() => handleDelete(record.id)}
      >
        <Button
          type="text"
          danger
          size="small"
          icon={<DeleteOutlined />}
          style={{ flexShrink: 0 }}
        >
          删除
        </Button>
      </Popconfirm>
    </div>
  )

  const collapseItems = groupKeys.map((genCount) => {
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
            {pagedWords.map(renderMobileCard)}
          </div>
          {groupWords.length > PAGE_SIZE && (
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 12 }}>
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
  })

  return (
    <div className="space-y-4">
      <Card loading={loading}>
        <Space className="mb-4 flex-wrap">
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setImportOpen(true)}
          >
            导入单词
          </Button>
          <Button
            icon={<FileExcelOutlined />}
            onClick={() => setImportOpen(true)}
          >
            Excel导入
          </Button>
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            disabled={!selectedRowKeys.length || selectedRowKeys.length > 30}
            onClick={() => setGenOpen(true)}
          >
            生成文章 ({selectedRowKeys.length}/30)
          </Button>
          {selectedRowKeys.length > 30 && (
            <span style={{ color: '#ff4d4f', fontSize: 13 }}>最多选择30个词</span>
          )}
        </Space>
        <Input.Search
          placeholder="搜索单词"
          allowClear
          onSearch={(v) => setSearch(v)}
          className="mb-4 w-full md:max-w-sm"
        />
        {groupKeys.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '40px 0', color: '#888' }}>
            暂无单词
          </div>
        ) : (
          <Collapse
            defaultActiveKey={['0']}
            items={collapseItems}
          />
        )}
      </Card>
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
