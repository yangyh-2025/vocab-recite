import { useState, useRef, useCallback, useEffect } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Spin, Button, Space, Typography, Input, message, Modal } from 'antd'
import {
  SoundOutlined,
  PlusOutlined,
  CheckOutlined,
  SearchOutlined,
} from '@ant-design/icons'
import { lookupApi, wordApi } from '../services/api'
import type { LookupResult } from '../types'
import { useAuth } from '../contexts/AuthContext'

const { Text } = Typography

const INFLECTION_LABELS: Record<string, string> = {
  third_person: '第三人称单数',
  past_tense: '过去式',
  past_participle: '过去分词',
  present_participle: '现在分词',
  plural: '复数',
  comparative: '比较级',
  superlative: '最高级',
}

const ROOT_TYPE_LABELS: Record<string, string> = {
  prefix: '前缀',
  root: '词根',
  suffix: '后缀',
}

interface ChipProps {
  phrase: string
  label?: React.ReactNode
  onJump: (phrase: string) => void
  variant?: 'default' | 'syn' | 'ant' | 'cognate' | 'root' | 'inflection'
}

function Chip({ phrase, label, onJump, variant = 'default' }: ChipProps) {
  const palette: Record<NonNullable<ChipProps['variant']>, string> = {
    default: 'bg-[#F2F2F7] hover:bg-[rgba(0,122,255,0.1)] hover:text-[var(--apple-blue)]',
    syn: 'bg-[rgba(52,199,89,0.1)] hover:bg-[rgba(52,199,89,0.2)] text-[var(--apple-green)]',
    ant: 'bg-[rgba(255,59,48,0.08)] hover:bg-[rgba(255,59,48,0.18)] text-[var(--apple-red)]',
    cognate: 'bg-[rgba(0,122,255,0.08)] hover:bg-[rgba(0,122,255,0.18)] text-[var(--apple-blue)]',
    root: 'bg-[rgba(175,82,222,0.08)] hover:bg-[rgba(175,82,222,0.18)] text-[#AF52DE]',
    inflection: 'bg-[#F2F2F7] hover:bg-[rgba(0,122,255,0.1)] hover:text-[var(--apple-blue)]',
  }
  return (
    <button
      type="button"
      onClick={() => onJump(phrase)}
      className={`rounded-lg px-2.5 py-1 text-sm font-medium transition-colors ${palette[variant]}`}
    >
      {label ?? phrase}
    </button>
  )
}

export default function DictionaryPage() {
  const [query, setQuery] = useState('')
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [wordBankId, setWordBankId] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [hasSearched, setHasSearched] = useState(false)
  const [isFocused, setIsFocused] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const exampleAudiosRef = useRef<Map<string, HTMLAudioElement>>(new Map())
  const { user } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const isAnonymous = !user

  const isActive = isFocused || hasSearched

  const handleQuotaExceeded = useCallback(() => {
    if (isAnonymous) {
      Modal.confirm({
        title: '今日免费查词次数已用完',
        content: '注册账户可享更多额度，欢迎加入。',
        okText: '立即注册',
        cancelText: '取消',
        onOk: () => navigate('/register'),
      })
    } else {
      message.warning('请稍后再试')
    }
  }, [isAnonymous, navigate])

  const doLookup = useCallback(async (phrase: string) => {
    setLoading(true)
    try {
      const res = await lookupApi.lookup(phrase)
      setLookupResult(res.data)
    } catch (err: unknown) {
      const status =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { status?: number } }).response?.status
          : undefined
      if (status === 429) {
        handleQuotaExceeded()
        setLookupResult(null)
      } else {
        console.error('lookup failed', err)
        message.error('查询失败')
      }
    } finally {
      setLoading(false)
    }
  }, [handleQuotaExceeded])

  const checkWordBank = useCallback(async (phrase: string) => {
    if (isAnonymous) {
      setWordBankId(null)
      return
    }
    try {
      const res = await wordApi.list({ search: phrase })
      const words: Array<{ id: number; word: string }> = res.data
      const matched = words.find(
        (w) => w.word.toLowerCase() === phrase.toLowerCase()
      )
      setWordBankId(matched ? matched.id : null)
    } catch {
      // silently fail
    }
  }, [isAnonymous])

  const playTts = useCallback((phrase: string) => {
    const url = lookupApi.getAudioUrl(phrase)
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.src = ''
    }
    const audio = new Audio(url)
    audioRef.current = audio
    audio.addEventListener('error', () => {
      // Some browsers fire error for 429; we cannot easily detect status here.
      // Lookup endpoint will surface 429 separately, so audio errors are silent.
    })
    audio.play().catch(() => {
      // Ignore autoplay errors
    })
  }, [])

  const playTextAudio = useCallback((text: string) => {
    const trimmed = text.trim()
    if (!trimmed) return
    const url = lookupApi.getTextAudioUrl(trimmed)
    let audio = exampleAudiosRef.current.get(trimmed)
    if (!audio) {
      audio = new Audio(url)
      exampleAudiosRef.current.set(trimmed, audio)
    }
    try {
      audio.currentTime = 0
    } catch {
      // ignore: some streams disallow seek before metadata loads
    }
    audio.play().catch(() => {
      // Ignore autoplay errors
    })
  }, [])

  const runSearch = useCallback(
    (phrase: string) => {
      const trimmed = phrase.trim()
      if (!trimmed) return
      setQuery(trimmed)
      setHasSearched(true)
      doLookup(trimmed)
      checkWordBank(trimmed)
      playTts(trimmed)
    },
    [doLookup, checkWordBank, playTts],
  )

  useEffect(() => {
    const q = searchParams.get('q')
    if (q && q.trim()) {
      runSearch(q.trim())
    }
  }, [searchParams, runSearch])

  const handleSearch = useCallback(() => {
    runSearch(query)
  }, [query, runSearch])

  const jumpToPhrase = useCallback(
    (phrase: string) => {
      const trimmed = phrase.trim()
      if (!trimmed) return
      runSearch(trimmed)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    },
    [runSearch],
  )

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (e.key === 'Enter') {
        handleSearch()
      }
    },
    [handleSearch]
  )

  const handlePlayTts = useCallback(() => {
    const phrase = lookupResult?.phrase || query.trim()
    if (phrase) playTts(phrase)
  }, [lookupResult, query, playTts])

  const handleToggleWordBank = useCallback(async () => {
    const word = lookupResult?.phrase || query.trim()
    if (!word) return

    if (isAnonymous) {
      Modal.confirm({
        title: '需要登录',
        content: '加入单词库需要先登录账户。',
        okText: '立即注册',
        cancelText: '取消',
        onOk: () => navigate('/register'),
      })
      return
    }

    if (wordBankId !== null) {
      try {
        await wordApi.delete(wordBankId)
        message.success(`「${word}」已从单词库删除`)
        setWordBankId(null)
      } catch {
        message.error('删除失败')
      }
    } else {
      try {
        const res = await wordApi.batchAdd([word])
        const { added, skipped } = res.data
        if (added > 0) {
          message.success(`「${word}」已加入单词库`)
        } else if (skipped > 0) {
          message.info(`「${word}」已在单词库中`)
        }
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
  }, [lookupResult, query, wordBankId, isAnonymous, navigate])

  const word = lookupResult?.phrase || query.trim()
  const isInBank = wordBankId !== null

  const inflectionEntries = lookupResult?.inflections
    ? Object.entries(lookupResult.inflections).filter(
        ([, v]) => typeof v === 'string' && v.trim().length > 0,
      )
    : []
  const showInflections =
    lookupResult?.is_base_form !== false && inflectionEntries.length > 0
  const showMorphHint =
    lookupResult?.is_base_form === false &&
    !!lookupResult?.base_form &&
    !!lookupResult?.morph_relation

  return (
    <div className="page-fade-in mx-auto max-w-3xl md:max-w-5xl">
      {isAnonymous && (
        <div className="mt-3 rounded-2xl bg-[rgba(255,149,0,0.08)] px-4 py-3 text-center text-sm text-[var(--apple-text)] md:mt-0">
          登录可解锁更多权益 ·{' '}
          <Link to="/login" className="font-medium text-[var(--apple-blue)]">
            登录
          </Link>{' '}
          /{' '}
          <Link to="/register" className="font-medium text-[var(--apple-blue)]">
            注册
          </Link>
        </div>
      )}
      {/* Header + Search Area */}
      <div
        className={`
          flex flex-col transition-all duration-500 ease-out
          ${isActive ? 'py-6 md:py-8' : 'min-h-[55vh] justify-center md:min-h-[60vh]'}
        `}
      >
        {/* Title - hidden when active */}
        <div
          className={`
            text-center transition-all duration-500
            ${isActive ? 'mb-0 max-h-0 opacity-0 overflow-hidden' : 'mb-8 max-h-40 opacity-100'}
          `}
        >
          <h1 className="text-[44px] font-bold tracking-tight text-[var(--apple-text)] md:text-[56px]">
            AI 查词
          </h1>
          <p className="mt-3 text-base text-[var(--apple-text-secondary)]">
            输入单词，即刻获取 AI 释义
          </p>
        </div>

        {/* Search */}
        <div className={`flex items-center gap-2 transition-all duration-500 ${isActive ? '' : 'mx-auto max-w-xl'}`}>
          <div className="relative flex-1">
            <SearchOutlined className="pointer-events-none absolute left-4 top-1/2 z-10 -translate-y-1/2 text-lg text-[var(--apple-text-tertiary)]" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              onFocus={() => setIsFocused(true)}
              placeholder="输入单词或短语..."
              className="dict-page-search"
              style={{
                height: 52,
                fontSize: 18,
                paddingLeft: 48,
                borderRadius: 16,
              }}
            />
          </div>
          <div
            className={`
              transition-all duration-300 ease-out overflow-hidden shrink-0
              ${isActive ? 'max-w-[100px] opacity-100' : 'max-w-0 opacity-0'}
            `}
          >
            <Button
              type="primary"
              onClick={handleSearch}
              className="h-[52px] rounded-2xl px-5 text-base font-medium"
            >
              查词
            </Button>
          </div>
        </div>
        <div className="mt-2 text-center text-xs text-[var(--apple-text-tertiary)]">
          按回车键查询
        </div>
      </div>

      {/* Results - only show when active */}
      {isActive && (
        <div className="pb-8">
          {!hasSearched ? (
            /* Empty State */
            <div className="flex flex-col items-center justify-center py-12 text-[var(--apple-text-tertiary)]">
              <SearchOutlined style={{ fontSize: 40, opacity: 0.3 }} />
              <p className="mt-3 text-base">输入单词或短语开始查询</p>
            </div>
          ) : loading ? (
            /* Loading State */
            <div className="flex justify-center py-16">
              <Spin size="large" />
            </div>
          ) : lookupResult ? (
            /* Result State */
            <div className="space-y-5">
              {/* Word Header */}
              <div className="flex items-start justify-between gap-4 rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)] md:p-6">
                <div className="min-w-0 flex-1">
                  <h1 className="text-[28px] font-semibold leading-tight tracking-tight text-[var(--apple-text)] md:text-[36px]">
                    {word}
                  </h1>
                  {lookupResult.phonetic && (
                    <span className="mt-1 inline-block text-base italic text-[var(--apple-text-secondary)] md:text-lg">
                      {lookupResult.phonetic}
                    </span>
                  )}
                </div>
                <Space size="small">
                  <Button
                    type="text"
                    shape="circle"
                    icon={<SoundOutlined style={{ fontSize: 20 }} />}
                    onClick={handlePlayTts}
                    title="播放发音"
                    className="flex h-10 w-10 items-center justify-center rounded-full hover:bg-[#F2F2F7]"
                  />
                  <Button
                    type="text"
                    shape="circle"
                    icon={
                      isInBank ? (
                        <CheckOutlined
                          style={{ fontSize: 20, color: 'var(--apple-green)' }}
                        />
                      ) : (
                        <PlusOutlined style={{ fontSize: 20 }} />
                      )
                    }
                    onClick={handleToggleWordBank}
                    title={
                      isInBank ? '已在单词库中，点击删除' : '加入单词库'
                    }
                    className="flex h-10 w-10 items-center justify-center rounded-full hover:bg-[#F2F2F7]"
                  />
                </Space>
              </div>

              {/* Morph hint: 「ran」是「run」的过去式 */}
              {showMorphHint && (
                <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-[rgba(0,122,255,0.06)] px-5 py-3 text-sm text-[var(--apple-text)]">
                  <span>
                    「{word}」是「{lookupResult.base_form}」的{lookupResult.morph_relation}：
                  </span>
                  <Chip
                    phrase={lookupResult.base_form!}
                    onJump={jumpToPhrase}
                    variant="cognate"
                  />
                </div>
              )}

              {/* Two-column layout on desktop */}
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2 md:gap-6">
                {/* Left Column: Definitions + Inflections + Collocations + Roots */}
                <div className="space-y-5">
                  {/* Definitions */}
                  {lookupResult.definitions &&
                    lookupResult.definitions.length > 0 && (
                      <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                        <Text
                          strong
                          className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                        >
                          释义
                        </Text>
                        <div className="space-y-2.5">
                          {lookupResult.definitions.map((d, i) => (
                            <div key={i} className="flex items-start gap-2.5">
                              <span className="mt-0.5 shrink-0 rounded-md bg-[#F2F2F7] px-2 py-0.5 text-xs font-semibold text-[var(--apple-text-secondary)]">
                                {d.pos}
                              </span>
                              <Text className="text-[15px] leading-relaxed">
                                {d.meaning}
                              </Text>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                  {/* Inflections */}
                  {showInflections && (
                    <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                      <Text
                        strong
                        className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                      >
                        词形变化
                      </Text>
                      <div className="flex flex-wrap gap-2">
                        {inflectionEntries.map(([key, value]) => (
                          <Chip
                            key={key}
                            phrase={value as string}
                            onJump={jumpToPhrase}
                            variant="inflection"
                            label={
                              <span className="inline-flex items-center gap-1.5">
                                <span className="text-xs text-[var(--apple-text-tertiary)]">
                                  {INFLECTION_LABELS[key] || key}
                                </span>
                                <span className="font-medium text-[var(--apple-text)]">
                                  {value}
                                </span>
                              </span>
                            }
                          />
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Collocations */}
                  {lookupResult.collocations &&
                    lookupResult.collocations.length > 0 && (
                      <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                        <Text
                          strong
                          className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                        >
                          常用搭配
                        </Text>
                        <div className="flex flex-wrap gap-2">
                          {lookupResult.collocations.map((c, i) => (
                            <Chip
                              key={i}
                              phrase={c.phrase}
                              onJump={jumpToPhrase}
                              label={
                                <span className="inline-flex items-center gap-1.5">
                                  <span className="font-medium text-[var(--apple-text)]">
                                    {c.phrase}
                                  </span>
                                  <span className="text-[var(--apple-text-secondary)]">
                                    {c.meaning}
                                  </span>
                                </span>
                              }
                            />
                          ))}
                        </div>
                      </div>
                    )}

                  {/* Roots */}
                  {lookupResult.roots && lookupResult.roots.length > 0 && (
                    <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                      <Text
                        strong
                        className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                      >
                        词根词缀
                      </Text>
                      <div className="flex flex-wrap gap-2">
                        {lookupResult.roots.map((r, i) => (
                          <Chip
                            key={i}
                            phrase={r.part}
                            onJump={jumpToPhrase}
                            variant="root"
                            label={
                              <span className="inline-flex items-center gap-1.5">
                                <span className="font-semibold">{r.part}</span>
                                <span className="text-xs text-[var(--apple-text-secondary)]">
                                  {ROOT_TYPE_LABELS[r.type] || r.type} · {r.meaning}
                                </span>
                              </span>
                            }
                          />
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Right Column: Synonyms/Antonyms + Cognates + Examples + Note */}
                <div className="space-y-5">
                  {/* Synonyms & Antonyms */}
                  {((lookupResult.synonyms && lookupResult.synonyms.length > 0) ||
                    (lookupResult.antonyms && lookupResult.antonyms.length > 0)) && (
                    <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                      <Text
                        strong
                        className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                      >
                        近义 / 反义
                      </Text>
                      {lookupResult.synonyms && lookupResult.synonyms.length > 0 && (
                        <div className="mb-3">
                          <div className="mb-1.5 text-xs text-[var(--apple-text-secondary)]">
                            近义词
                          </div>
                          <div className="flex flex-wrap gap-2">
                            {lookupResult.synonyms.map((s) => (
                              <Chip
                                key={s}
                                phrase={s}
                                onJump={jumpToPhrase}
                                variant="syn"
                              />
                            ))}
                          </div>
                        </div>
                      )}
                      {lookupResult.antonyms && lookupResult.antonyms.length > 0 && (
                        <div>
                          <div className="mb-1.5 text-xs text-[var(--apple-text-secondary)]">
                            反义词
                          </div>
                          <div className="flex flex-wrap gap-2">
                            {lookupResult.antonyms.map((a) => (
                              <Chip
                                key={a}
                                phrase={a}
                                onJump={jumpToPhrase}
                                variant="ant"
                              />
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Cognates */}
                  {lookupResult.cognates && lookupResult.cognates.length > 0 && (
                    <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                      <Text
                        strong
                        className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                      >
                        同源词
                      </Text>
                      <div className="flex flex-wrap gap-2">
                        {lookupResult.cognates.map((c) => (
                          <Chip
                            key={c}
                            phrase={c}
                            onJump={jumpToPhrase}
                            variant="cognate"
                          />
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Examples */}
                  {lookupResult.examples &&
                    lookupResult.examples.length > 0 && (
                      <div className="rounded-2xl bg-white p-5 shadow-[var(--apple-shadow-md)]">
                        <Text
                          strong
                          className="mb-3 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
                        >
                          例句
                        </Text>
                        <div className="space-y-3">
                          {lookupResult.examples.map((ex, i) => (
                            <div
                              key={i}
                              className="group relative rounded-xl border-l-[3px] border-[var(--apple-blue)] bg-[#F9F9FB] px-4 py-3"
                            >
                              <button
                                type="button"
                                onClick={() => playTextAudio(ex.en)}
                                className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-full text-[var(--apple-text-secondary)] hover:bg-white hover:text-[var(--apple-blue)]"
                                title="播放例句"
                              >
                                <SoundOutlined />
                              </button>
                              <Text className="block pr-8 text-sm leading-relaxed text-[var(--apple-text)]">
                                {ex.en}
                              </Text>
                              <Text className="mt-1 block text-sm leading-relaxed text-[var(--apple-text-secondary)]">
                                {ex.cn}
                              </Text>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                  {/* Note */}
                  {lookupResult.note && (
                    <div className="rounded-2xl bg-[rgba(255,149,0,0.06)] px-5 py-4">
                      <Text className="block text-sm leading-relaxed text-[var(--apple-text)]">
                        {lookupResult.note}
                      </Text>
                    </div>
                  )}
                </div>
              </div>
            </div>
          ) : (
            /* No Result */
            <div className="flex flex-col items-center justify-center py-16 text-[var(--apple-text-tertiary)]">
              <p className="text-base">未找到结果</p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
