import { useState, useRef, useCallback } from 'react'
import { Link, useNavigate } from 'react-router-dom'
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

export default function DictionaryPage() {
  const [query, setQuery] = useState('')
  const [lookupResult, setLookupResult] = useState<LookupResult | null>(null)
  const [wordBankId, setWordBankId] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [hasSearched, setHasSearched] = useState(false)
  const [isFocused, setIsFocused] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const { user } = useAuth()
  const navigate = useNavigate()
  const isAnonymous = !user

  const isActive = isFocused || hasSearched

  const handleQuotaExceeded = useCallback(() => {
    if (isAnonymous) {
      Modal.confirm({
        title: '今日免费查词次数已用完',
        content: '注册账户可享更多额度，注册即送 7 天会员体验。',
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

  const handleSearch = useCallback(() => {
    const phrase = query.trim()
    if (!phrase) return
    setHasSearched(true)
    doLookup(phrase)
    checkWordBank(phrase)
    playTts(phrase)
  }, [query, doLookup, checkWordBank, playTts])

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
        content: '加入单词库需要先登录账户。注册即送 7 天会员体验。',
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

  return (
    <div className="page-fade-in mx-auto max-w-3xl md:max-w-5xl">
      {isAnonymous && (
        <div className="mt-3 rounded-2xl bg-[rgba(255,149,0,0.08)] px-4 py-3 text-center text-sm text-[var(--apple-text)] md:mt-0">
          登录可解锁更多权益（注册送 7 天会员）·{' '}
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

              {/* Two-column layout on desktop */}
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2 md:gap-6">
                {/* Left Column: Definitions + Collocations */}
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
                            <div
                              key={i}
                              className="flex items-center gap-1.5 rounded-lg bg-[#F2F2F7] px-2.5 py-1.5"
                            >
                              <span className="text-sm font-medium text-[var(--apple-text)]">
                                {c.phrase}
                              </span>
                              <span className="text-sm text-[var(--apple-text-secondary)]">
                                {c.meaning}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                </div>

                {/* Right Column: Examples + Note */}
                <div className="space-y-5">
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
                              className="rounded-xl border-l-[3px] border-[var(--apple-blue)] bg-[#F9F9FB] px-4 py-3"
                            >
                              <Text className="block text-sm leading-relaxed text-[var(--apple-text)]">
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
