import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Table, Tag, Space, message } from 'antd'
import { EyeOutlined } from '@ant-design/icons'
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
        </Space>
      ),
    },
  ]

  return (
    <Card title="历史记录">
      <Table
        rowKey="id"
        dataSource={articles}
        columns={columns}
        loading={loading}
        pagination={{ pageSize: 15 }}
        scroll={{ x: 'max-content' }}
      />
    </Card>
  )
}
