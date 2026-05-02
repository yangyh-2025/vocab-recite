import { useState, useRef, useCallback } from 'react'
import {
  Card,
  Button,
  message,
  Modal,
  Typography,
  Progress,
  Space,
  List,
  Input,
} from 'antd'
import {
  DownloadOutlined,
  PlayCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
} from '@ant-design/icons'
import { api } from '../../lib/api'

const { Title } = Typography
const { TextArea } = Input

export default function AdminCachePreload() {
  const [cacheWords, setCacheWords] = useState('')
  const [cacheLoading, setCacheLoading] = useState(false)
  const [cacheProgress, setCacheProgress] = useState({ total: 0, skipped: 0, cached: 0, failed: 0 })
  const [failedWords, setFailedWords] = useState<string[]>([])
  const [clearing, setClearing] = useState(false)
  const abortControllerRef = useRef<AbortController | null>(null)

  const handleImportFromWords = useCallback(async () => {
    try {
      const res = await api.get('/words')
      const words = (res.data as Array<{ word: string }>).map((w) => w.word)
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
      const response = await fetch('/api/cache/batch-preload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ words }),
        signal: controller.signal,
      })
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

  const handleClearCache = useCallback(() => {
    Modal.confirm({
      title: '确认清空？',
      content:
        '清空 lookup_cache 与 tts_audio_cache，操作不可撤销。用户首次查词会变慢（重新调用 LLM 与 TTS 服务）。',
      okText: '清空',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        setClearing(true)
        try {
          const res = await api.delete<{
            success?: boolean
            deleted_lookup?: number
            deleted_tts?: number
          }>('/api/cache')
          const { deleted_lookup, deleted_tts } = res.data ?? {}
          if (
            typeof deleted_lookup === 'number' ||
            typeof deleted_tts === 'number'
          ) {
            message.success(
              `已清空：查词 ${deleted_lookup ?? 0} 条 · TTS ${deleted_tts ?? 0} 条`,
            )
          } else {
            message.success('查词缓存已清空')
          }
        } catch (err) {
          console.error('clear cache failed', err)
          message.error('清空缓存失败')
        } finally {
          setClearing(false)
        }
      },
    })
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
    <div>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 16,
          flexWrap: 'wrap',
          gap: 12,
        }}
      >
        <Title level={3} style={{ margin: 0 }}>
          缓存预热
        </Title>
      </div>

      <Card
        bordered={false}
        style={{
          borderRadius: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
        }}
        bodyStyle={{ padding: 16 }}
      >
        <p className="mb-4 text-sm text-[var(--apple-text-secondary)]">
          提前为常用词汇生成翻译缓存，划词时可即时加载，无需等待模型响应。
        </p>
        <TextArea
          rows={8}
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
          <Button
            danger
            icon={<DeleteOutlined />}
            onClick={handleClearCache}
            disabled={cacheLoading}
            loading={clearing}
            className="rounded-xl"
            size="large"
          >
            清空所有缓存
          </Button>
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
