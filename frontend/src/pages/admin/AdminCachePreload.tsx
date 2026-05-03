import { useCallback, useState } from 'react'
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
  Alert,
} from 'antd'
import {
  DownloadOutlined,
  PlayCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
} from '@ant-design/icons'
import { api } from '../../lib/api'
import { useCacheJob } from '../../hooks/useCacheJob'

const { Title } = Typography
const { TextArea } = Input

const formatTime = (ts?: number | null) => {
  if (!ts) return '--'
  try {
    return new Date(ts * 1000).toLocaleString()
  } catch {
    return '--'
  }
}

export default function AdminCachePreload() {
  const [cacheWords, setCacheWords] = useState('')
  const [clearing, setClearing] = useState(false)
  const cacheJob = useCacheJob('admin-batch')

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

  const startWithWords = useCallback(
    async (words: string[]) => {
      const result = await cacheJob.start({ scope: 'admin-batch', words })
      if (!result.ok) {
        if (result.conflict) {
          const c = result.conflict
          Modal.warning({
            title: '已有预热任务在运行',
            content: `当前已有任务在跑：${c.scope_label} (${
              (c.skipped || 0) + (c.cached || 0) + (c.failed || 0)
            }/${c.total})。是否先停止再开始？`,
            okText: '先停止再开始',
            okCancel: true,
            onOk: async () => {
              await cacheJob.stop()
              // Wait briefly for the running flag to flip then retry once.
              setTimeout(() => {
                void cacheJob.start({ scope: 'admin-batch', words })
              }, 500)
            },
          })
        } else if (result.error) {
          message.error(`缓存预热失败: ${result.error}`)
        }
      }
    },
    [cacheJob],
  )

  const handleCachePreload = useCallback(async () => {
    const words = cacheWords
      .split(/[\n,，;；]/)
      .map((w) => w.trim())
      .filter((w) => w)

    if (words.length === 0) {
      message.warning('请输入要缓存的单词')
      return
    }
    await startWithWords(words)
  }, [cacheWords, startWithWords])

  const handleStopPreload = useCallback(async () => {
    await cacheJob.stop()
  }, [cacheJob])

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

  const { progress, isRunning, job, failedWords, otherScopeJob } = cacheJob

  const progressPercent =
    progress.total > 0
      ? Math.round((progress.processed / progress.total) * 100)
      : 0

  const showLastSummary =
    job && !isRunning && job.scope === 'admin-batch' && job.finished_at

  const stopDisabled = !isRunning && job?.status !== 'stopping'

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

      {showLastSummary && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16, borderRadius: 12 }}
          message={`上次预热于 ${formatTime(job!.finished_at)} 完成 · 共 ${
            job!.total
          } 词 · 失败 ${job!.failed} 个`}
        />
      )}

      {otherScopeJob && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16, borderRadius: 12 }}
          message={`当前正在预热 ${otherScopeJob.scope_label} (${
            (otherScopeJob.skipped || 0) +
            (otherScopeJob.cached || 0) +
            (otherScopeJob.failed || 0)
          }/${otherScopeJob.total})，请先停止后再开始新任务`}
          action={
            <Button size="small" danger onClick={() => cacheJob.stop()}>
              先停止
            </Button>
          }
        />
      )}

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
            disabled={isRunning}
            className="rounded-xl"
            size="large"
          >
            从单词库导入
          </Button>
          {isRunning ? (
            <Button
              danger
              icon={<CloseCircleOutlined />}
              onClick={handleStopPreload}
              disabled={stopDisabled}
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
            disabled={isRunning}
            loading={clearing}
            className="rounded-xl"
            size="large"
          >
            清空所有缓存
          </Button>
        </Space>

        {progress.total > 0 && (
          <div className="mt-5">
            <Progress
              percent={progressPercent}
              status={isRunning ? 'active' : undefined}
              strokeColor="var(--apple-blue)"
              trailColor="#E5E5EA"
            />
            <p className="mt-2 text-sm text-[var(--apple-text-secondary)]">
              总词数 {progress.total} · 已跳过 {progress.skipped} · 已生成{' '}
              {progress.cached} · 失败 {progress.failed}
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
                <List.Item className="text-sm">
                  <span>{item.phrase}</span>
                  {item.message && (
                    <span className="text-xs text-[var(--apple-text-secondary)]">
                      {item.message}
                    </span>
                  )}
                </List.Item>
              )}
              className="mt-1 rounded-xl"
            />
          </div>
        )}
      </Card>
    </div>
  )
}
