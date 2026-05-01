import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import { useParams } from 'react-router-dom'
import { Card, Spin, message, Space, Typography, Button, Divider } from 'antd'
import { SoundOutlined, PlusOutlined, CheckOutlined } from '@ant-design/icons'
import { articleApi, lookupApi, wordApi } from '../services/api'
import type { LookupResult } from '../types'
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

const { Title, Paragraph, Text } = Typography

/* ===== 词典内容渲染组件 ===== */
function DictionaryContent({
  lookupResult,
  selectedPhrase,
  wordBankId,
  onPlayTts,
  onToggleWordBank,
}: {
  lookupResult: LookupResult | null
  selectedPhrase: string
  wordBankId: number | null
  onPlayTts: () => void
  onToggleWordBank: () => void
}) {
  if (!selectedPhrase) {
    return (
      <div className="py-12 text-center text-[var(--apple-text-tertiary)]">
        <div className="mb-3 text-3xl">📖</div>
        <Text type="secondary">选中单词或短语查看释义</Text>
      </div>
    )
  }

  if (!lookupResult) {
    return (
      <div className="flex justify-center py-12">
        <Spin />
      </div>
    )
  }

  const word = lookupResult.phrase || selectedPhrase
  const isInBank = wordBankId !== null

  return (
    <div className="space-y-5">
      {/* Word header */}
      <div className="flex items-center justify-between">
        <div className="min-w-0 flex-1">
          <Text strong className="text-[22px]">
            {word}
          </Text>
          {lookupResult.phonetic && (
            <Text type="secondary" className="ml-2 text-[var(--apple-text-secondary)]">
              {lookupResult.phonetic}
            </Text>
          )}
        </div>
        <Space>
          <Button
            type="text"
            icon={<SoundOutlined />}
            onClick={onPlayTts}
            title="播放发音"
            className="rounded-xl"
          />
          <Button
            type="text"
            icon={isInBank ? <CheckOutlined /> : <PlusOutlined />}
            onClick={onToggleWordBank}
            title={isInBank ? '已在单词库中，点击删除' : '加入单词库'}
            className={`rounded-xl ${isInBank ? 'text-[var(--apple-green)]' : ''}`}
          />
        </Space>
      </div>

      {/* Definitions */}
      {lookupResult.definitions && lookupResult.definitions.length > 0 && (
        <div>
          <Text strong className="mb-2 block text-xs uppercase tracking-wide text-[var(--apple-text-secondary)]">
            释义
          </Text>
          <div className="space-y-2">
            {lookupResult.definitions.map((d, i) => (
              <div key={i} className="flex items-start gap-2">
                <span className="mt-0.5 shrink-0 rounded-md bg-[#F2F2F7] px-2 py-0.5 text-xs font-medium text-[var(--apple-text-secondary)]">
                  {d.pos}
                </span>
                <Text className="text-[15px]">{d.meaning}</Text>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Collocations */}
      {lookupResult.collocations && lookupResult.collocations.length > 0 && (
        <div>
          <Text strong className="mb-2 block text-xs uppercase tracking-wide text-[var(--apple-text-secondary)]">
            常用搭配
          </Text>
          <div className="space-y-2">
            {lookupResult.collocations.map((c, i) => (
              <div key={i} className="flex items-start gap-2">
                <span className="shrink-0 rounded-md bg-[#F2F2F7] px-2.5 py-1 text-[15px] font-medium text-[var(--apple-text)]">
                  {c.phrase}
                </span>
                <Text type="secondary" className="text-[15px]">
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
          <Text strong className="mb-2 block text-xs uppercase tracking-wide text-[var(--apple-text-secondary)]">
            例句
          </Text>
          <div className="space-y-3">
            {lookupResult.examples.map((ex, i) => (
              <div key={i} className="rounded-xl bg-[#F9F9FB] p-3">
                <Text className="block text-sm leading-relaxed">{ex.en}</Text>
                <Text type="secondary" className="block text-sm leading-relaxed">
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
          <Divider style={{ margin: '12px 0' }} />
          <Text type="warning" className="block text-sm">
            {lookupResult.note}
          </Text>
        </div>
      )}
    </div>
  )
}

export default function ArticleView() {
  const { id } = useParams<{ id: string }>()
  const [article, setArticle] = useState<Article | null>(null)
  const [loading, setLoading] = useState(true)

  const [selectedPhrase, setSelectedPhrase] = useState('')
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [wordBankId, setWordBankId] = useState<number | null>(null)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [isMobile, setIsMobile] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const longPressTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    const checkMobile = () => setIsMobile(window.innerWidth < 768)
    checkMobile()
    window.addEventListener('resize', checkMobile)
    return () => window.removeEventListener('resize', checkMobile)
  }, [])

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

  // Handle text selection lookup + TTS + check word bank
  useEffect(() => {
    if (!selectedPhrase) {
      setLookupResult(null)
      setWordBankId(null)
      return
    }

    let cancelled = false

    const doLookup = async () => {
      try {
        const res = await lookupApi.lookup(selectedPhrase)
        if (!cancelled) {
          setLookupResult(res.data)
        }
      } catch {
        if (!cancelled) {
          message.error('查询失败')
        }
      }
    }

    const checkWordBank = async () => {
      try {
        const res = await wordApi.list({ search: selectedPhrase })
        const words: Array<{ id: number; word: string }> = res.data
        const matched = words.find(
          (w) => w.word.toLowerCase() === selectedPhrase.toLowerCase()
        )
        if (!cancelled) {
          setWordBankId(matched ? matched.id : null)
        }
      } catch {
        // silently fail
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
    checkWordBank()
    playTts()

    return () => {
      cancelled = true
    }
  }, [selectedPhrase])

  // Desktop: mouse selection
  const handleMouseUp = useCallback(() => {
    if (isMobile) return
    const selection = window.getSelection()
    if (!selection) return
    const text = selection.toString().trim()
    if (!text) {
      setSelectedPhrase('')
      return
    }
    const cleaned = text.replace(/[^a-zA-Z\s\-']/g, '').trim()
    if (cleaned.length < 1) {
      setSelectedPhrase('')
      return
    }
    setSelectedPhrase(cleaned)
  }, [isMobile])

  // Mobile: long press
  const handleTouchStart = useCallback((e: React.TouchEvent) => {
    if (!isMobile) return
    const touch = e.touches[0]
    const element = document.elementFromPoint(touch.clientX, touch.clientY)
    if (!element) return

    longPressTimer.current = setTimeout(() => {
      const selection = window.getSelection()
      if (selection && selection.toString().trim()) {
        const text = selection.toString().trim()
        const cleaned = text.replace(/[^a-zA-Z\s\-']/g, '').trim()
        if (cleaned.length >= 1) {
          setSelectedPhrase(cleaned)
          setSheetOpen(true)
        }
      }
    }, 500)
  }, [isMobile])

  const handleTouchEnd = useCallback(() => {
    if (longPressTimer.current) {
      clearTimeout(longPressTimer.current)
      longPressTimer.current = null
    }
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

  const handleToggleWordBank = useCallback(async () => {
    const word = lookupResult?.phrase || selectedPhrase
    if (!word) return

    if (wordBankId !== null) {
      // Delete from word bank
      try {
        await wordApi.delete(wordBankId)
        message.success(`「${word}」已从单词库删除`)
        setWordBankId(null)
      } catch {
        message.error('删除失败')
      }
    } else {
      // Add to word bank
      try {
        const res = await wordApi.batchAdd([word])
        const { added, skipped } = res.data
        if (added > 0) {
          message.success(`「${word}」已加入单词库`)
        } else if (skipped > 0) {
          message.info(`「${word}」已在单词库中`)
        }
        // Re-check to get the new ID
        const listRes = await wordApi.list({ search: word })
        const words: Array<{ id: number; word: string }> = listRes.data
        const matched = words.find(
          (w) => w.word.toLowerCase() === word.toLowerCase()
        )
        if (matched) {
          setWordBankId(matched.id)
        }
      } catch {
        message.error('加入单词库失败')
      }
    }
  }, [lookupResult, selectedPhrase, wordBankId])

  const renderHighlightedContent = useCallback((content: string, words: string[]) => {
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
  }, [])

  const tagStyle = useMemo(() => ({
    pill: 'rounded-full bg-[#F2F2F7] px-3 py-1 text-xs font-medium text-[var(--apple-text-secondary)]',
    blue: 'rounded-full bg-[rgba(0,122,255,0.08)] px-3 py-1 text-xs font-medium text-[var(--apple-blue)]',
  }), [])

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  if (!article) {
    return (
      <div className="rounded-2xl bg-white py-20 text-center text-[var(--apple-text-secondary)] shadow-[var(--apple-shadow-md)]">
        文章不存在
      </div>
    )
  }

  return (
    <div className="page-fade-in flex flex-col gap-4 lg:flex-row">
      {/* Left: Article content */}
      <div className="min-w-0 flex-1 space-y-4">
        {/* Article Header Card */}
        <Card classNames={{ body: 'p-5 md:p-6' }}>
          <Title level={3} className="!mb-3 !text-xl md:!text-2xl">
            {article.title}
          </Title>
          <div className="mb-4 flex flex-wrap gap-2">
            <span className={tagStyle.blue}>{article.genre}</span>
            <span className={tagStyle.pill}>{article.theme}</span>
            <span className={tagStyle.pill}>{article.word_level}</span>
            <span className={tagStyle.pill}>{article.word_count}词</span>
          </div>
          <AudioPlayer src={articleApi.getAudio(article.id)} />
        </Card>

        {/* English Content */}
        <Card
          title={<span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">英文原文</span>}
          classNames={{ body: 'p-5 md:p-6' }}
        >
          <Paragraph
            className="select-text cursor-text whitespace-pre-wrap text-base leading-[1.8] md:text-lg md:leading-[1.9]"
            onMouseUp={handleMouseUp}
            onTouchStart={handleTouchStart}
            onTouchEnd={handleTouchEnd}
          >
            {renderHighlightedContent(article.content, article.words)}
          </Paragraph>
        </Card>

        {/* Chinese Translation */}
        <Card
          title={<span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">中文译文</span>}
          classNames={{ body: 'p-5 md:p-6' }}
        >
          <Paragraph className="whitespace-pre-wrap text-lg leading-[1.9] text-[var(--apple-text-secondary)]">
            {article.translation}
          </Paragraph>
        </Card>

        {/* Target Words */}
        <Card
          title={<span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">重点单词</span>}
          size="small"
          classNames={{ body: 'p-4' }}
        >
          <div className="flex flex-wrap gap-2">
            {article.words.map((w) => (
              <span
                key={w}
                className="cursor-pointer rounded-full bg-[rgba(0,122,255,0.08)] px-3 py-1 text-sm font-medium text-[var(--apple-blue)] transition-colors hover:bg-[rgba(0,122,255,0.15)]"
                onClick={() => {
                  setSelectedPhrase(w)
                  if (isMobile) setSheetOpen(true)
                }}
              >
                {w}
              </span>
            ))}
          </div>
        </Card>
      </div>

      {/* Desktop: Right Sidebar Dictionary */}
      <div className="hidden w-80 shrink-0 lg:block">
        <Card
          title={<span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">AI 词典</span>}
          className="lg:sticky lg:top-20"
          classNames={{ body: 'p-4' }}
        >
          <DictionaryContent
            lookupResult={lookupResult}
            selectedPhrase={selectedPhrase}
            wordBankId={wordBankId}
            onPlayTts={playTtsAgain}
            onToggleWordBank={handleToggleWordBank}
          />
        </Card>
      </div>

      {/* Mobile: Bottom Sheet Dictionary */}
      {isMobile && (
        <>
          <div
            className={`sheet-overlay md:hidden ${sheetOpen ? 'open' : ''}`}
            onClick={() => setSheetOpen(false)}
          />
          <div className={`sheet md:hidden ${sheetOpen ? 'open' : ''}`}>
            <div className="sheet-handle" />
            <div className="mb-3 flex items-center justify-between">
              <span className="text-sm font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">
                AI 词典
              </span>
              <Button
                type="text"
                size="small"
                onClick={() => setSheetOpen(false)}
                className="rounded-lg"
              >
                关闭
              </Button>
            </div>
            <DictionaryContent
              lookupResult={lookupResult}
              selectedPhrase={selectedPhrase}
              wordBankId={wordBankId}
              onPlayTts={playTtsAgain}
              onToggleWordBank={handleToggleWordBank}
            />
          </div>
        </>
      )}
    </div>
  )
}
