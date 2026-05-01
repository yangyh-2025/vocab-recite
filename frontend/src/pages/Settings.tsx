import { useState, useEffect, useRef, useCallback } from 'react'
import {
  Card,
  Button,
  message,
  Typography,
  Progress,
  Space,
  List,
  Input,
  Descriptions,
} from 'antd'
import {
  DownloadOutlined,
  PlayCircleOutlined,
  CloseCircleOutlined,
  ExportOutlined,
} from '@ant-design/icons'
import { settingsApi, wordApi, cacheApi } from '../services/api'

const { Title, Paragraph } = Typography
const { TextArea } = Input

interface SettingsView {
  llm_base_url?: string
  llm_model?: string
  tts_base_url?: string
  tts_model?: string
  tts_voice?: string
}

export default function Settings() {
  const [loading, setLoading] = useState(false)
  const [settingsView, setSettingsView] = useState<SettingsView>({})

  const [cacheWords, setCacheWords] = useState('')
  const [cacheLoading, setCacheLoading] = useState(false)
  const [cacheProgress, setCacheProgress] = useState({ total: 0, skipped: 0, cached: 0, failed: 0 })
  const [failedWords, setFailedWords] = useState<string[]>([])
  const abortControllerRef = useRef<AbortController | null>(null)

  useEffect(() => {
    let cancelled = false
    const fetchSettings = async () => {
      setLoading(true)
      try {
        const settingsRes = await settingsApi.get()
        if (!cancelled) {
          const data = settingsRes.data || {}
          setSettingsView({
            llm_base_url: data.llm_base_url,
            llm_model: data.llm_model,
            tts_base_url: data.tts_base_url,
            tts_model: data.tts_model,
            tts_voice: data.tts_voice,
          })
        }
      } catch (err) {
        if (!cancelled) {
          console.error('settings fetch failed', err)
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }
    fetchSettings()
    return () => { cancelled = true }
  }, [])

  const handleImportFromWords = useCallback(async () => {
    try {
      const res = await wordApi.list()
      const words = res.data.map((w: { word: string }) => w.word)
      setCacheWords(words.join('\n'))
      message.success(`已导入 ${words.length} 个单词`)
    } catch (err) {
      console.error('import from words failed', err)
      message.error('导入单词库失败')
    }
  }, [])

  const handleCachePreload = useCallback(async () => {
    const words = cacheWords
      .split(/[\n,，;；]/)
      .map((w) => w.trim())
      .filter((w) => w)

    if (words.length === 0) {
      message.warning('请输入要缓存的单词')
      return
    }

    setCacheLoading(true)
    setCacheProgress({ total: words.length, skipped: 0, cached: 0, failed: 0 })
    setFailedWords([])

    const controller = new AbortController()
    abortControllerRef.current = controller

    try {
      const response = await cacheApi.batchPreload(words, controller.signal)
      const reader = response.body?.getReader()
      const decoder = new TextDecoder()

      if (!reader) {
        throw new Error('无法读取响应流')
      }

      let buffer = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          const trimmed = line.trim()
          if (!trimmed.startsWith('data: ')) continue

          const data = trimmed.slice(6)
          if (!data) continue

          try {
            const event = JSON.parse(data)
            if (event.done) {
              const { summary } = event
              message.success(
                `缓存完成：共 ${summary.total} 个，跳过 ${summary.skipped} 个，生成 ${summary.cached} 个，失败 ${summary.failed} 个`
              )
            } else {
              setCacheProgress((prev) => {
                const next = { ...prev }
                if (event.status === 'skipped') next.skipped += 1
                else if (event.status === 'cached') next.cached += 1
                else if (event.status === 'error') next.failed += 1
                return next
              })
              if (event.status === 'error' && event.phrase) {
                setFailedWords((prev) => [...prev, event.phrase])
              }
            }
          } catch {
            // ignore parse error
          }
        }
      }
    } catch (e) {
      if (e instanceof Error && e.name === 'AbortError') {
        message.info('已停止预热')
      } else {
        console.error('cache preload failed', e)
        message.error(`缓存预热失败: ${e instanceof Error ? e.message : String(e)}`)
      }
    } finally {
      setCacheLoading(false)
      abortControllerRef.current = null
    }
  }, [cacheWords])

  const handleStopPreload = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }
  }, [])

  const handleOpenAdmin = useCallback(() => {
    window.open('/admin/login', '_blank', 'noopener,noreferrer')
  }, [])

  const progressPercent =
    cacheProgress.total > 0
      ? Math.round(
          ((cacheProgress.skipped + cacheProgress.cached + cacheProgress.failed) /
            cacheProgress.total) *
            100
        )
      : 0

  return (
    <div className="page-fade-in mx-auto max-w-2xl space-y-4 px-0 md:px-0">
      {/* Model Config Notice */}
      <Card loading={loading}>
        <Title level={4} className="!mb-3 !text-lg">
          模型配置
        </Title>
        <Paragraph className="!mb-4 text-[14px] text-[var(--apple-text-secondary)]">
          LLM 与 TTS 模型已统一由管理员在管理后台配置。如有需要，请联系管理员调整。
        </Paragraph>

        <Descriptions
          size="small"
          column={1}
          bordered
          className="mb-4"
          items={[
            {
              key: 'llm_base_url',
              label: 'LLM Base URL',
              children: settingsView.llm_base_url || <span className="text-[var(--apple-text-tertiary)]">未配置</span>,
            },
            {
              key: 'llm_model',
              label: 'LLM Model',
              children: settingsView.llm_model || <span className="text-[var(--apple-text-tertiary)]">未配置</span>,
            },
            {
              key: 'tts_base_url',
              label: 'TTS Base URL',
              children: settingsView.tts_base_url || <span className="text-[var(--apple-text-tertiary)]">沿用 LLM</span>,
            },
            {
              key: 'tts_model',
              label: 'TTS Model',
              children: settingsView.tts_model || <span className="text-[var(--apple-text-tertiary)]">未配置</span>,
            },
            {
              key: 'tts_voice',
              label: 'TTS 音色',
              children: settingsView.tts_voice || <span className="text-[var(--apple-text-tertiary)]">默认</span>,
            },
          ]}
        />

        <Button
          icon={<ExportOutlined />}
          onClick={handleOpenAdmin}
          className="rounded-xl"
        >
          前往管理后台
        </Button>
      </Card>

      {/* Cache Preload */}
      <Card title={<span className="text-lg font-semibold">缓存预热</span>}>
        <p className="mb-4 text-sm text-[var(--apple-text-secondary)]">
          提前为常用词汇生成翻译缓存，划词时可即时加载，无需等待模型响应。
        </p>
        <TextArea
          rows={6}
          placeholder="输入要缓存的单词，每行一个，或用逗号/分号分隔"
          value={cacheWords}
          onChange={(e) => setCacheWords(e.target.value)}
          className="rounded-xl"
        />
        <Space className="mt-4 flex-wrap">
          <Button
            icon={<DownloadOutlined />}
            onClick={handleImportFromWords}
            disabled={cacheLoading}
            className="rounded-xl"
            size="large"
          >
            从单词库导入
          </Button>
          {cacheLoading ? (
            <Button
              danger
              icon={<CloseCircleOutlined />}
              onClick={handleStopPreload}
              className="rounded-xl"
              size="large"
            >
              停止预热
            </Button>
          ) : (
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              onClick={handleCachePreload}
              className="rounded-xl"
              size="large"
            >
              开始预热缓存
            </Button>
          )}
        </Space>

        {cacheProgress.total > 0 && (
          <div className="mt-5">
            <Progress
              percent={progressPercent}
              status={cacheLoading ? 'active' : undefined}
              strokeColor="var(--apple-blue)"
              trailColor="#E5E5EA"
            />
            <p className="mt-2 text-sm text-[var(--apple-text-secondary)]">
              总词数 {cacheProgress.total} · 已跳过 {cacheProgress.skipped} · 已生成{' '}
              {cacheProgress.cached} · 失败 {cacheProgress.failed}
            </p>
          </div>
        )}

        {failedWords.length > 0 && (
          <div className="mt-4">
            <p className="mb-2 text-sm text-[var(--apple-red)]">以下词汇缓存失败：</p>
            <List
              size="small"
              bordered
              dataSource={failedWords}
              renderItem={(item) => (
                <List.Item className="text-sm">{item}</List.Item>
              )}
              className="mt-1 rounded-xl"
            />
          </div>
        )}
      </Card>
    </div>
  )
}
