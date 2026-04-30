import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Table, Tag, Space, message, Button, Popconfirm } from 'antd'
import { EyeOutlined, DeleteOutlined } from '@ant-design/icons'
import { articleApi } from '../services/api'

interface ArticleItem {
  id: number
  title: string
  word_level: string
  genre: string
  theme: string
  word_count: number
  created_at: string
}

export default function History() {
  const [articles, setArticles] = useState<ArticleItem[]>([])
  const [loading, setLoading] = useState(false)
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([])
  const [deleting, setDeleting] = useState(false)
  const navigate = useNavigate()

  const fetchArticles = async () => {
    setLoading(true)
    try {
      const res = await articleApi.list()
      setArticles(res.data)
    } catch {
      message.error('获取历史记录失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchArticles()
  }, [])

  const handleDelete = async (ids: number[]) => {
    if (!ids.length) return
    setDeleting(true)
    try {
      await Promise.all(ids.map((id) => articleApi.delete(id)))
      message.success(`已删除 ${ids.length} 篇文章`)
      setSelectedRowKeys([])
      fetchArticles()
    } catch {
      message.error('删除失败')
    } finally {
      setDeleting(false)
    }
  }

  const columns = [
    { title: '标题', dataIndex: 'title', key: 'title' },
    {
      title: '题材',
      dataIndex: 'genre',
      key: 'genre',
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: '主题',
      dataIndex: 'theme',
      key: 'theme',
      render: (v: string) => <Tag color="green">{v}</Tag>,
    },
    {
      title: '水平',
      dataIndex: 'word_level',
      key: 'word_level',
      render: (v: string) => <Tag color="orange">{v}</Tag>,
    },
    {
      title: '字数',
      dataIndex: 'word_count',
      key: 'word_count',
      render: (v: number) => `${v}词`,
    },
    {
      title: '生成时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v: string) => new Date(v).toLocaleString(),
    },
    {
      title: '操作',
      key: 'action',
      render: (_: unknown, record: ArticleItem) => (
        <Space>
          <Tag
            color="blue"
            className="cursor-pointer"
            icon={<EyeOutlined />}
            onClick={() => navigate(`/article/${record.id}`)}
          >
            查看
          </Tag>
          <Popconfirm
            title="确认删除"
            description={`确定要删除「${record.title}」吗？`}
            onConfirm={() => handleDelete([record.id])}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
          >
            <Tag
              color="red"
              className="cursor-pointer"
              icon={<DeleteOutlined />}
            >
              删除
            </Tag>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const rowSelection = {
    selectedRowKeys,
    onChange: (keys: React.Key[]) => setSelectedRowKeys(keys),
  }

  const selectedCount = selectedRowKeys.length

  return (
    <Card
      title="历史记录"
      extra={
        selectedCount > 0 && (
          <Popconfirm
            title="确认批量删除"
            description={`确定要删除选中的 ${selectedCount} 篇文章吗？`}
            onConfirm={() => handleDelete(selectedRowKeys as number[])}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true, loading: deleting }}
          >
            <Button danger icon={<DeleteOutlined />} loading={deleting}>
              删除选中 ({selectedCount})
            </Button>
          </Popconfirm>
        )
      }
    >
      <Table
        rowKey="id"
        dataSource={articles}
        columns={columns}
        loading={loading}
        pagination={{ pageSize: 15 }}
        scroll={{ x: 'max-content' }}
        rowSelection={rowSelection}
      />
    </Card>
  )
}
