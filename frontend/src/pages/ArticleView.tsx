import { useState, useEffect, useRef, useCallback } from 'react'
import { useParams } from 'react-router-dom'
import { Card, Spin, message, Tag, Space, Typography, Button, Divider } from 'antd'
import { SoundOutlined, PlusOutlined, CheckOutlined } from '@ant-design/icons'
import { articleApi, lookupApi, wordApi } from '../services/api'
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

interface LookupDefinition {
  pos: string
  meaning: string
}

interface LookupCollocation {
  phrase: string
  meaning: string
}

interface LookupExample {
  en: string
  cn: string
}

interface LookupResult {
  phrase: string
  phonetic: string
  definitions: LookupDefinition[]
  collocations: LookupCollocation[]
  examples: LookupExample[]
  note: string
}

const { Title, Paragraph, Text } = Typography

export default function ArticleView() {
  const { id } = useParams<{ id: string }>()
  const [article, setArticle] = useState<Article | null>(null)
  const [loading, setLoading] = useState(true)

  const [selectedPhrase, setSelectedPhrase] = useState('')
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [lookupLoading, setLookupLoading] = useState(false)
  const [addedWords, setAddedWords] = useState<Set<string>>(new Set())
  const audioRef = useRef<HTMLAudioElement | null>(null)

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

  // Handle text selection lookup + TTS
  useEffect(() => {
    if (!selectedPhrase) {
      setLookupResult(null)
      return
    }

    let cancelled = false

    const doLookup = async () => {
      setLookupLoading(true)
      try {
        const res = await lookupApi.lookup(selectedPhrase)
        if (!cancelled) {
          setLookupResult(res.data)
        }
      } catch {
        if (!cancelled) {
          message.error('查询失败')
        }
      } finally {
        if (!cancelled) {
          setLookupLoading(false)
        }
      }
    }

    const playTts = () => {
      const url = lookupApi.getAudioUrl(selectedPhrase)
      if (audioRef.current) {
        audioRef.current.pause()
        audioRef.current.src = ''
      }
      const audio = new Audio(url)
      audioRef.current = audio
      audio.play().catch(() => {
        // Ignore autoplay errors (browser policy)
      })
    }

    doLookup()
    playTts()

    return () => {
      cancelled = true
    }
  }, [selectedPhrase])

  const handleMouseUp = useCallback(() => {
    const selection = window.getSelection()
    if (!selection) return
    const text = selection.toString().trim()
    if (!text) {
      setSelectedPhrase('')
      return
    }
    // Only allow English letters, spaces, hyphens, apostrophes
    const cleaned = text.replace(/[^a-zA-Z\s\-'']/g, '').trim()
    if (cleaned.length < 1) {
      setSelectedPhrase('')
      return
    }
    setSelectedPhrase(cleaned)
  }, [])

  const playTtsAgain = useCallback(() => {
    if (!selectedPhrase) return
    const url = lookupApi.getAudioUrl(selectedPhrase)
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.src = ''
    }
    const audio = new Audio(url)
    audioRef.current = audio
    audio.play().catch(() => {
      // Ignore autoplay errors
    })
  }, [selectedPhrase])

  const handleAddToWordBank = useCallback(async () => {
    if (!lookupResult) return
    const word = lookupResult.phrase || selectedPhrase
    try {
      const res = await wordApi.batchAdd([word])
      const { added, skipped } = res.data
      if (added > 0) {
        message.success(`「${word}」已加入单词库`)
      } else if (skipped > 0) {
        message.info(`「${word}」已在单词库中`)
      }
      setAddedWords((prev) => new Set(prev).add(word.toLowerCase()))
    } catch {
      message.error('加入单词库失败')
    }
  }, [lookupResult, selectedPhrase])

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
    <div className="flex flex-col lg:flex-row gap-4">
      {/* Left: Article content */}
      <div className="flex-1 space-y-4 min-w-0">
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
          <Paragraph
            className="text-base md:text-lg leading-relaxed whitespace-pre-wrap select-text cursor-text"
            onMouseUp={handleMouseUp}
            onTouchEnd={handleMouseUp}
          >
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

      {/* Right: Dictionary panel */}
      <div className="w-full lg:w-80 shrink-0">
        <Card
          title="AI 词典"
          className="lg:sticky lg:top-4"
          styles={{ body: { padding: '16px' } }}
        >
          {!selectedPhrase && !lookupResult && (
            <div className="text-center text-gray-400 py-8">
              <Text type="secondary">选中单词或短语查看释义</Text>
            </div>
          )}

          {selectedPhrase && lookupLoading && (
            <div className="flex justify-center py-8">
              <Spin />
            </div>
          )}

          {lookupResult && (
            <div className="space-y-4">
              {/* Word header */}
              <div className="flex items-center justify-between">
                <div>
                  <Text strong className="text-lg">
                    {lookupResult.phrase || selectedPhrase}
                  </Text>
                  {lookupResult.phonetic && (
                    <Text type="secondary" className="ml-2">
                      {lookupResult.phonetic}
                    </Text>
                  )}
                </div>
                <Space>
                  <Button
                    type="text"
                    icon={<SoundOutlined />}
                    onClick={playTtsAgain}
                    title="播放发音"
                  />
                  <Button
                    type="text"
                    icon={
                      addedWords.has(
                        (lookupResult.phrase || selectedPhrase).toLowerCase()
                      ) ? (
                        <CheckOutlined />
                      ) : (
                        <PlusOutlined />
                      )
                    }
                    onClick={handleAddToWordBank}
                    disabled={addedWords.has(
                      (lookupResult.phrase || selectedPhrase).toLowerCase()
                    )}
                    title="加入单词库"
                  />
                </Space>
              </div>

              {/* Definitions */}
              {lookupResult.definitions && lookupResult.definitions.length > 0 && (
                <div>
                  <Text strong type="secondary" className="block mb-2">
                    释义
                  </Text>
                  <div className="space-y-1">
                    {lookupResult.definitions.map((d, i) => (
                      <div key={i}>
                        <Tag color="blue">
                          {d.pos}
                        </Tag>
                        <Text>{d.meaning}</Text>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Collocations */}
              {lookupResult.collocations && lookupResult.collocations.length > 0 && (
                <div>
                  <Text strong type="secondary" className="block mb-2">
                    常用搭配
                  </Text>
                  <div className="space-y-1">
                    {lookupResult.collocations.map((c, i) => (
                      <div key={i}>
                        <Text code className="text-xs">
                          {c.phrase}
                        </Text>
                        <Text type="secondary" className="ml-2 text-sm">
                          {c.meaning}
                        </Text>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Examples */}
              {lookupResult.examples && lookupResult.examples.length > 0 && (
                <div>
                  <Text strong type="secondary" className="block mb-2">
                    例句
                  </Text>
                  <div className="space-y-2">
                    {lookupResult.examples.map((ex, i) => (
                      <div key={i}>
                        <Text className="block text-sm">{ex.en}</Text>
                        <Text type="secondary" className="block text-sm">
                          {ex.cn}
                        </Text>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Note */}
              {lookupResult.note && (
                <div>
                  <Divider style={{ margin: '8px 0' }} />
                  <Text type="warning" className="text-sm block">
                    {lookupResult.note}
                  </Text>
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
