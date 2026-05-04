import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Card,
  Spin,
  message,
  Space,
  Typography,
  Button,
  Divider,
  Tag,
} from 'antd'
import {
  SoundOutlined,
  PlusOutlined,
  CheckOutlined,
  LikeOutlined,
  DislikeOutlined,
  ReloadOutlined,
  LeftOutlined,
} from '@ant-design/icons'
import { todayApi, lookupApi, wordApi } from '../services/api'
import { playWordAudio as cachedPlayWordAudio } from '../services/audioCache'
import type { LookupResult } from '../types'
import AudioPlayer from '../components/AudioPlayer'
import { useIsMobile } from '../hooks/useIsMobile'
import { useTodayStream } from '../hooks/useTodayStream'
import { useAuth } from '../contexts/AuthContext'

const { Title, Paragraph, Text } = Typography

interface TodayArticle {
  plan_date: string
  title: string
  content: string
  translation: string
  words: string[]
  word_level: string
  genre: string
  theme: string
  tts_voice?: string | null
  audio_path?: string | null
  audio_pending: boolean
  thumb_up?: 0 | 1 | null
  feedback_text?: string | null
  degraded?: number
  word_count?: number
}

/* ===== Dictionary panel (mirrors ArticleView.tsx) ===== */
function DictionaryContent({
  lookupResult,
  selectedPhrase,
  inUserBook,
  onPlayTts,
  onToggleWordBank,
}: {
  lookupResult: LookupResult | null
  selectedPhrase: string
  inUserBook: boolean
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
  const isInBank = inUserBook
  return (
    <div className="space-y-5">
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

      {lookupResult.definitions && lookupResult.definitions.length > 0 && (
        <div>
          <Text
            strong
            className="mb-2 block text-xs uppercase tracking-wide text-[var(--apple-text-secondary)]"
          >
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

      {lookupResult.collocations && lookupResult.collocations.length > 0 && (
        <div>
          <Text
            strong
            className="mb-2 block text-xs uppercase tracking-wide text-[var(--apple-text-secondary)]"
          >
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

      {lookupResult.examples && lookupResult.examples.length > 0 && (
        <div>
          <Text
            strong
            className="mb-2 block text-xs uppercase tracking-wide text-[var(--apple-text-secondary)]"
          >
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

export default function StudyArticleToday() {
  const navigate = useNavigate()
  const { user } = useAuth()

  const [article, setArticle] = useState<TodayArticle | null>(null)
  const [loading, setLoading] = useState(true)
  const [expired, setExpired] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  const [selectedPhrase, setSelectedPhrase] = useState('')
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [inUserBook, setInUserBook] = useState<boolean>(false)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [thumb, setThumb] = useState<0 | 1 | null>(null)
  const [submittingThumb, setSubmittingThumb] = useState(false)
  const [regenerating, setRegenerating] = useState(false)

  const isMobile = useIsMobile()
  const longPressTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const finishedReportedRef = useRef(false)
  const today = useTodayStream()
  const lastRunIdRef = useRef<number | null>(null)
  const prevAudioReadyRef = useRef(false)
  const prevArticleReadyRef = useRef(false)

  const fetchArticle = useCallback(async () => {
    setLoading(true)
    setExpired(false)
    try {
      const res = await todayApi.article()
      const data = res.data as TodayArticle
      setArticle(data)
      setThumb(data.thumb_up === 0 || data.thumb_up === 1 ? data.thumb_up : null)
      // log open event
      try {
        await todayApi.event({ event_type: 'article_open' })
      } catch {
        /* silent */
      }
    } catch (err: unknown) {
      const status =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { status?: number } }).response?.status
          : undefined
      if (status === 410) {
        setExpired(true)
      } else if (status === 404) {
        message.info('今日文章尚未生成完成')
      } else {
        message.error('获取文章失败')
      }
      setArticle(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void fetchArticle()
  }, [fetchArticle])

  // Refetch when the SSE pipeline reports new audio is ready while the local
  // article snapshot still has no audio_path. Prevents the page from getting
  // stuck on "音频生成中" when warmer_tts finishes after the initial fetch.
  useEffect(() => {
    if (!article) return
    const becameReady = today.audioReady && !prevAudioReadyRef.current
    prevAudioReadyRef.current = today.audioReady
    if (becameReady && !article.audio_path) {
      void fetchArticle()
    }
  }, [today.audioReady, article, fetchArticle])

  // Refetch when the run id changes (e.g. user pressed 换一篇 — orchestrator
  // creates a new run that overwrites the article body).
  useEffect(() => {
    const runId = today.run?.id ?? null
    const prev = lastRunIdRef.current
    if (prev !== null && runId !== null && runId !== prev) {
      void fetchArticle()
    }
    lastRunIdRef.current = runId
  }, [today.run?.id, fetchArticle])

  // Refetch when the SSE pipeline reports the article is ready. This catches
  // the "regenerate" case where the old article was cleared and we need to
  // pull the new draft once it lands.
  useEffect(() => {
    if (!article) return
    const becameReady = today.articleReady && !prevArticleReadyRef.current
    prevArticleReadyRef.current = today.articleReady
    if (becameReady) {
      void fetchArticle()
    }
  }, [today.articleReady, article, fetchArticle])

  // selection -> lookup
  useEffect(() => {
    if (!selectedPhrase) {
      setLookupResult(null)
      setInUserBook(false)
      return
    }
    let cancelled = false
    const doLookup = async () => {
      try {
        const res = await lookupApi.lookup(selectedPhrase)
        if (cancelled) return
        const data = res.data as LookupResult & { in_user_book?: boolean }
        setLookupResult(data)
        setInUserBook(data.in_user_book === true)
      } catch {
        if (!cancelled) message.error('查询失败')
      }
    }
    void cachedPlayWordAudio(selectedPhrase)
    void doLookup()
    // log lookup event
    void todayApi
      .event({ word: selectedPhrase, event_type: 'lookup' })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [selectedPhrase])

  const handleMouseUp = useCallback(() => {
    if (isMobile) return
    const sel = window.getSelection()
    if (!sel) return
    const text = sel.toString().trim()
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

  const handleTouchStart = useCallback(
    (e: React.TouchEvent) => {
      if (!isMobile) return
      const t = e.touches[0]
      const el = document.elementFromPoint(t.clientX, t.clientY)
      if (!el) return
      longPressTimer.current = setTimeout(() => {
        const sel = window.getSelection()
        if (sel && sel.toString().trim()) {
          const cleaned = sel
            .toString()
            .trim()
            .replace(/[^a-zA-Z\s\-']/g, '')
            .trim()
          if (cleaned.length >= 1) {
            setSelectedPhrase(cleaned)
            setSheetOpen(true)
          }
        }
      }, 500)
    },
    [isMobile],
  )

  const handleTouchEnd = useCallback(() => {
    if (longPressTimer.current) {
      clearTimeout(longPressTimer.current)
      longPressTimer.current = null
    }
  }, [])

  const playTtsAgain = useCallback(() => {
    if (!selectedPhrase) return
    void cachedPlayWordAudio(selectedPhrase)
  }, [selectedPhrase])

  const handleToggleWordBank = useCallback(async () => {
    const word = lookupResult?.phrase || selectedPhrase
    if (!word) return
    if (inUserBook) {
      try {
        const listRes = await wordApi.list({ search: word })
        const list: Array<{ id: number; word: string }> = listRes.data
        const matched = list.find(
          (w) => w.word.toLowerCase() === word.toLowerCase(),
        )
        if (!matched) {
          // Already gone server-side; just sync UI.
          setInUserBook(false)
          return
        }
        await wordApi.delete(matched.id)
        message.success(`「${word}」已从单词库删除`)
        setInUserBook(false)
      } catch {
        message.error('删除失败')
      }
    } else {
      try {
        const res = await wordApi.batchAdd([word])
        const { added, skipped } = res.data
        if (added > 0) message.success(`「${word}」已加入单词库`)
        else if (skipped > 0) message.info(`「${word}」已在单词库中`)
        setInUserBook(true)
      } catch {
        message.error('加入单词库失败')
      }
    }
  }, [lookupResult, selectedPhrase, inUserBook])

  const renderHighlightedContent = useCallback((content: string, words: string[]) => {
    if (!words.length) return content
    const lowerWords = words.map((w) => w.toLowerCase())
    const regex = new RegExp(
      `(\\b)(${lowerWords
        .map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
        .join('|')})(\\b)`,
      'gi',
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

  const handleRefresh = useCallback(async () => {
    setRefreshing(true)
    try {
      await todayApi.prepare()
      message.success('已重新生成今日学习包，请稍候…')
      await fetchArticle()
    } catch {
      message.error('刷新失败')
    } finally {
      setRefreshing(false)
    }
  }, [fetchArticle])

  const handleThumb = useCallback(
    async (value: 0 | 1) => {
      setSubmittingThumb(true)
      try {
        await todayApi.feedback({ thumb_up: value })
        setThumb(value)
        await todayApi
          .event({ event_type: value === 1 ? 'article_thumb_up' : 'article_thumb_down' })
          .catch(() => {})
        message.success(value === 1 ? '已反馈：满意' : '已反馈：不满意')
      } catch {
        message.error('反馈失败')
      } finally {
        setSubmittingThumb(false)
      }
    },
    [],
  )

  const handleRegenerate = useCallback(async () => {
    setRegenerating(true)
    try {
      await todayApi.regenerate()
      message.success('正在重新生成文章…')
      // Clear local article so the UI switches to "generating" immediately
      // instead of showing stale content while the orchestrator works.
      setArticle(null)
      setThumb(null)
      prevArticleReadyRef.current = false
    } catch (err: unknown) {
      const status =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { status?: number } }).response?.status
          : undefined
      if (status === 402) {
        message.error('积分不足 (需要 100)')
      } else if (status === 429) {
        message.error('操作过于频繁，请稍后再试')
      } else {
        message.error('换篇失败')
      }
    } finally {
      setRegenerating(false)
    }
  }, [fetchArticle])

  // Track scroll-to-bottom -> article_finish
  useEffect(() => {
    if (!article || finishedReportedRef.current) return
    const onScroll = () => {
      const reached =
        window.innerHeight + window.scrollY >= document.body.offsetHeight - 80
      if (reached && !finishedReportedRef.current) {
        finishedReportedRef.current = true
        void todayApi.event({ event_type: 'article_finish' }).catch(() => {})
      }
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [article])

  const tagStyle = useMemo(
    () => ({
      pill:
        'rounded-full bg-[#F2F2F7] px-3 py-1 text-xs font-medium text-[var(--apple-text-secondary)]',
      blue:
        'rounded-full bg-[rgba(0,122,255,0.08)] px-3 py-1 text-xs font-medium text-[var(--apple-blue)]',
    }),
    [],
  )

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spin size="large" />
      </div>
    )
  }

  if (expired) {
    return (
      <div className="page-fade-in mx-auto max-w-2xl">
        <Card classNames={{ body: 'p-6 md:p-8' }}>
          <div className="flex flex-col items-center gap-4 py-8 text-center">
            <div className="text-5xl">🌅</div>
            <Title level={4} className="!mb-0">
              今日学习包已过期
            </Title>
            <Text type="secondary" className="max-w-sm">
              新的计划稍后生成，点击下方按钮立即触发新的今日学习包。
            </Text>
            <Space>
              <Button onClick={() => navigate('/study')} icon={<LeftOutlined />}>
                返回背词页
              </Button>
              <Button
                type="primary"
                icon={<ReloadOutlined />}
                loading={refreshing}
                onClick={handleRefresh}
                className="rounded-xl"
              >
                刷新
              </Button>
            </Space>
          </div>
        </Card>
      </div>
    )
  }

  if (!article) {
    if (today.streamingContent) {
      return (
        <div className="page-fade-in mx-auto max-w-2xl">
          <Card classNames={{ body: 'p-5 md:p-6' }}>
            <div className="mb-4 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">
                  正在生成今日文章
                </span>
                {today.streamingActive && (
                  <span className="relative flex h-2 w-2">
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--apple-blue)] opacity-75" />
                    <span className="relative inline-flex h-2 w-2 rounded-full bg-[var(--apple-blue)]" />
                  </span>
                )}
              </div>
              <Button
                type="text"
                size="small"
                icon={<LeftOutlined />}
                onClick={() => navigate('/study')}
                className="shrink-0 rounded-lg text-[var(--apple-text-secondary)]"
              >
                返回
              </Button>
            </div>
            <Paragraph className="whitespace-pre-wrap text-base leading-[1.8] md:text-lg md:leading-[1.9]">
              {today.streamingContent}
              {today.streamingActive && (
                <span className="ml-0.5 inline-block animate-pulse text-[var(--apple-blue)]">
                  ▍
                </span>
              )}
            </Paragraph>
          </Card>
        </div>
      )
    }
    return (
      <div className="page-fade-in mx-auto max-w-2xl">
        <Card classNames={{ body: 'p-6' }}>
          <div className="flex flex-col items-center gap-3 py-12 text-center">
            <div className="text-3xl">⌛</div>
            <Text type="secondary">今日文章尚未生成完成，请稍候…</Text>
            <Button onClick={() => navigate('/study')} icon={<LeftOutlined />}>
              返回背词页
            </Button>
          </div>
        </Card>
      </div>
    )
  }

  const audioSrc = article.audio_path ? todayApi.audioUrl() : null

  return (
    <div className="page-fade-in flex flex-col gap-4 lg:flex-row">
      {/* Left: article */}
      <div className="min-w-0 flex-1 space-y-4">
        {/* Header card */}
        <Card classNames={{ body: 'p-5 md:p-6' }}>
          <div className="mb-3 flex items-start justify-between gap-3">
            <Title level={3} className="!mb-0 !text-xl md:!text-2xl">
              {article.title}
            </Title>
            <Button
              type="text"
              size="small"
              icon={<LeftOutlined />}
              onClick={() => navigate('/study')}
              className="shrink-0 rounded-lg text-[var(--apple-text-secondary)]"
            >
              返回
            </Button>
          </div>

          <div className="mb-4 flex flex-wrap gap-2">
            <span className={tagStyle.blue}>{article.genre}</span>
            <span className={tagStyle.pill}>{article.theme}</span>
            <span className={tagStyle.pill}>{article.word_level}</span>
            {article.word_count ? (
              <span className={tagStyle.pill}>{article.word_count}词</span>
            ) : null}
            {article.degraded === 1 && (
              <Tag color="orange" className="!m-0 rounded-full">
                复读
              </Tag>
            )}
          </div>

          {audioSrc ? (
            <AudioPlayer src={audioSrc} />
          ) : (
            <div className="flex items-center gap-2 rounded-xl bg-[var(--apple-light-gray)] px-4 py-3 text-sm text-[var(--apple-text-secondary)]">
              <SoundOutlined />
              <span>音频生成中，稍后再来听吧</span>
            </div>
          )}

          {/* Feedback row */}
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[rgba(0,0,0,0.04)] pt-4">
            <Text type="secondary" className="text-xs">
              这篇文章你觉得如何？
            </Text>
            <Button
              size="small"
              type={thumb === 1 ? 'primary' : 'default'}
              icon={<LikeOutlined />}
              loading={submittingThumb && thumb !== 1}
              onClick={() => handleThumb(1)}
              className="rounded-lg"
            >
              满意
            </Button>
            <Button
              size="small"
              type={thumb === 0 ? 'primary' : 'default'}
              danger={thumb === 0}
              icon={<DislikeOutlined />}
              loading={submittingThumb && thumb !== 0}
              onClick={() => handleThumb(0)}
              className="rounded-lg"
            >
              不太满意
            </Button>
            <Button
              size="small"
              icon={<ReloadOutlined />}
              loading={regenerating}
              onClick={handleRegenerate}
              className="ml-auto rounded-lg"
            >
              换一篇
            </Button>
          </div>
        </Card>

        <Card
          title={
            <span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">
              英文原文
            </span>
          }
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

        <Card
          title={
            <span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">
              中文译文
            </span>
          }
          classNames={{ body: 'p-5 md:p-6' }}
        >
          <Paragraph className="whitespace-pre-wrap text-lg leading-[1.9] text-[var(--apple-text-secondary)]">
            {article.translation}
          </Paragraph>
        </Card>

        <Card
          title={
            <span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">
              重点单词
            </span>
          }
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

      {/* Desktop: sidebar */}
      <div className="hidden w-80 shrink-0 lg:block">
        <Card
          title={
            <span className="text-xs font-semibold uppercase tracking-wide text-[var(--apple-text-secondary)]">
              AI 词典
            </span>
          }
          className="lg:sticky lg:top-20"
          classNames={{ body: 'p-4' }}
        >
          <DictionaryContent
            lookupResult={lookupResult}
            selectedPhrase={selectedPhrase}
            inUserBook={inUserBook}
            onPlayTts={playTtsAgain}
            onToggleWordBank={handleToggleWordBank}
          />
        </Card>
      </div>

      {/* Mobile: bottom sheet */}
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
              inUserBook={inUserBook}
              onPlayTts={playTtsAgain}
              onToggleWordBank={handleToggleWordBank}
            />
          </div>
        </>
      )}
    </div>
  )
}
