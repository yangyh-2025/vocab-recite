import { useState, useEffect } from 'react'
import { useParams } from 'react-router-dom'
import { Card, Spin, message, Tag, Space, Typography } from 'antd'
import { articleApi } from '../services/api'
import AudioPlayer from '../components/AudioPlayer'

interface Article {
  id: number
  title: string
  content: string
  translation: string
  words: string[]
  word_level: string
  genre: string
  theme: string
  word_count: number
  tts_voice: string
  created_at: string
}

const { Title, Paragraph } = Typography

export default function ArticleView() {
  const { id } = useParams<{ id: string }>()
  const [article, setArticle] = useState<Article | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    const fetchArticle = async () => {
      if (!id) return
      setLoading(true)
      try {
        const res = await articleApi.get(Number(id))
        if (!controller.signal.aborted) {
          setArticle(res.data)
        }
      } catch {
        if (!controller.signal.aborted) {
          message.error('获取文章失败')
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }
    fetchArticle()
    return () => controller.abort()
  }, [id])

  const renderHighlightedContent = (content: string, words: string[]) => {
    if (!words.length) return content
    const lowerWords = words.map((w) => w.toLowerCase())
    const regex = new RegExp(
      `(\\b)(${lowerWords.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})(\\b)`,
      'gi'
    )
    const parts = content.split(regex)
    return parts.map((part, i) => {
      if (lowerWords.includes(part.toLowerCase())) {
        return (
          <span key={i} className="highlight-word">
            {part}
          </span>
        )
      }
      return part
    })
  }

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  if (!article) {
    return <div className="text-center py-20 text-gray-500">文章不存在</div>
  }

  return (
    <div className="space-y-4">
      <Card>
        <Title level={3}>{article.title}</Title>
        <Space className="mb-4">
          <Tag color="blue">{article.genre}</Tag>
          <Tag color="green">{article.theme}</Tag>
          <Tag color="orange">{article.word_level}</Tag>
          <Tag>{article.word_count}词</Tag>
        </Space>
        <AudioPlayer src={articleApi.getAudio(article.id)} />
      </Card>

      <Card title="英文原文">
        <Paragraph className="text-lg leading-relaxed whitespace-pre-wrap">
          {renderHighlightedContent(article.content, article.words)}
        </Paragraph>
      </Card>

      <Card title="中文译文">
        <Paragraph className="text-lg leading-relaxed whitespace-pre-wrap text-gray-700">
          {article.translation}
        </Paragraph>
      </Card>

      <Card title="重点单词" size="small">
        <Space wrap>
          {article.words.map((w) => (
            <Tag key={w} color="gold">
              {w}
            </Tag>
          ))}
        </Space>
      </Card>
    </div>
  )
}
