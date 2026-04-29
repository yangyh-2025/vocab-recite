import { useState, useEffect } from 'react'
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
} from 'antd'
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

export default function Home() {
  const [words, setWords] = useState<Word[]>([])
  const [loading, setLoading] = useState(false)
  const [search, setSearch] = useState('')
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([])
  const [importOpen, setImportOpen] = useState(false)
  const [genOpen, setGenOpen] = useState(false)
  const navigate = useNavigate()

  const fetchWords = async () => {
    setLoading(true)
    try {
      const res = await wordApi.list({ search, sort: 'id' })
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

  return (
    <div className="space-y-4">
      <Card>
        <Space className="mb-4">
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
            disabled={!selectedRowKeys.length}
            onClick={() => setGenOpen(true)}
          >
            生成文章 ({selectedRowKeys.length})
          </Button>
        </Space>
        <Input.Search
          placeholder="搜索单词"
          allowClear
          onSearch={(v) => setSearch(v)}
          className="mb-4 max-w-sm"
        />
        <Table
          rowKey="id"
          dataSource={words}
          columns={columns}
          loading={loading}
          rowSelection={{
            selectedRowKeys,
            onChange: setSelectedRowKeys,
          }}
          pagination={{ pageSize: 20 }}
        />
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
