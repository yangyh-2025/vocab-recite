import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Table, Space, message, Button, Popconfirm } from 'antd'
import { EyeOutlined, DeleteOutlined, BookOutlined } from '@ant-design/icons'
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

  const fetchArticles = useCallback(async () => {
    setLoading(true)
    try {
      const res = await articleApi.list()
      setArticles(res.data)
    } catch {
      message.error('获取历史记录失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchArticles()
  }, [fetchArticles])

  const handleDelete = useCallback(async (ids: number[]) => {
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
  }, [fetchArticles])

  const columns = useMemo(() => [
    {
      title: '标题',
      dataIndex: 'title',
      key: 'title',
      render: (v: string) => (
        <span className="font-medium text-[var(--apple-text)]">{v}</span>
      ),
    },
    {
      title: '题材',
      dataIndex: 'genre',
      key: 'genre',
      render: (v: string) => (
        <span className="rounded-full bg-[rgba(0,122,255,0.08)] px-2.5 py-0.5 text-xs font-medium text-[var(--apple-blue)]">
          {v}
        </span>
      ),
    },
    {
      title: '主题',
      dataIndex: 'theme',
      key: 'theme',
      render: (v: string) => (
        <span className="rounded-full bg-[var(--apple-light-gray)] px-2.5 py-0.5 text-xs font-medium text-[var(--apple-text-secondary)]">
          {v}
        </span>
      ),
    },
    {
      title: '水平',
      dataIndex: 'word_level',
      key: 'word_level',
      render: (v: string) => (
        <span className="rounded-full bg-[var(--apple-light-gray)] px-2.5 py-0.5 text-xs font-medium text-[var(--apple-text-secondary)]">
          {v}
        </span>
      ),
    },
    {
      title: '字数',
      dataIndex: 'word_count',
      key: 'word_count',
      render: (v: number) => (
        <span className="text-sm text-[var(--apple-text-secondary)]">{v}词</span>
      ),
    },
    {
      title: '生成时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v: string) => (
        <span className="text-sm text-[var(--apple-text-secondary)]">
          {new Date(v).toLocaleString()}
        </span>
      ),
    },
    {
      title: '操作',
      key: 'action',
      render: (_: unknown, record: ArticleItem) => (
        <Space>
          <Button
            type="text"
            icon={<EyeOutlined />}
            onClick={() => navigate(`/article/${record.id}`)}
            className="rounded-lg text-[var(--apple-blue)]"
            title="查看"
          />
          <Popconfirm
            title="确认删除"
            description={`确定要删除「${record.title}」吗？`}
            onConfirm={() => handleDelete([record.id])}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
          >
            <Button
              type="text"
              danger
              icon={<DeleteOutlined />}
              className="rounded-lg"
              title="删除"
            />
          </Popconfirm>
        </Space>
      ),
    },
  ], [navigate, handleDelete])

  const rowSelection = {
    selectedRowKeys,
    onChange: (keys: React.Key[]) => setSelectedRowKeys(keys),
  }

  const selectedCount = selectedRowKeys.length

  return (
    <div className="page-fade-in space-y-4">
      <Card
        title={
          <span className="text-lg font-semibold">历史记录</span>
        }
        extra={
          <Space>
            <Button
              icon={<BookOutlined />}
              onClick={() => navigate('/words')}
              className="rounded-xl"
            >
              返回单词库
            </Button>
            {selectedCount > 0 && (
              <Popconfirm
                title="确认批量删除"
                description={`确定要删除选中的 ${selectedCount} 篇文章吗？`}
                onConfirm={() => handleDelete(selectedRowKeys as number[])}
                okText="删除"
                cancelText="取消"
                okButtonProps={{ danger: true, loading: deleting }}
              >
                <Button
                  danger
                  icon={<DeleteOutlined />}
                  loading={deleting}
                  className="rounded-xl"
                >
                  删除选中 ({selectedCount})
                </Button>
              </Popconfirm>
            )}
          </Space>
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
    </div>
  )
}
