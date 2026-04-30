import { useState, useEffect, useRef } from 'react'
import {
  Card,
  Form,
  Input,
  Select,
  Button,
  message,
  Divider,
  Typography,
  Progress,
  Space,
  List,
} from 'antd'
import { SaveOutlined, DownloadOutlined, PlayCircleOutlined, CloseCircleOutlined } from '@ant-design/icons'
import { settingsApi, wordApi, cacheApi } from '../services/api'

const { Title } = Typography
const { TextArea } = Input

export default function Settings() {
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [voices, setVoices] = useState<{ value: string; label: string }[]>([])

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
        const [settingsRes, voicesRes] = await Promise.all([
          settingsApi.get(),
          settingsApi.getTtsVoices(),
        ])
        if (!cancelled) {
          form.setFieldsValue(settingsRes.data)
          setVoices(
            voicesRes.data.map((v: { id: string; name: string }) => ({
              value: v.id,
              label: v.name,
            }))
          )
        }
      } catch {
        if (!cancelled) {
          message.error('获取配置失败')
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }
    fetchSettings()
    return () => { cancelled = true }
  }, [form])

  const handleSave = async () => {
    try {
      const values = await form.validateFields()
      setSaving(true)
      const payload = Object.entries(values).map(([key, value]) => ({
        key,
        value: String(value || ''),
      }))
      await settingsApi.update(payload)
      message.success('配置已保存')
    } catch {
      message.error('保存失败')
    } finally {
      setSaving(false)
    }
  }

  const handleImportFromWords = async () => {
    try {
      const res = await wordApi.list()
      const words = res.data.map((w: { word: string }) => w.word)
      setCacheWords(words.join('\n'))
      message.success(`已导入 ${words.length} 个单词`)
    } catch {
      message.error('导入单词库失败')
    }
  }

  const handleCachePreload = async () => {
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
        message.error(`缓存预热失败: ${e instanceof Error ? e.message : String(e)}`)
      }
    } finally {
      setCacheLoading(false)
      abortControllerRef.current = null
    }
  }

  const handleStopPreload = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }
  }

  const progressPercent =
    cacheProgress.total > 0
      ? Math.round(
          ((cacheProgress.skipped + cacheProgress.cached + cacheProgress.failed) /
            cacheProgress.total) *
            100
        )
      : 0

  return (
    <div className="max-w-2xl mx-auto space-y-4 px-0 md:px-0">
      <Card loading={loading}>
        <Form form={form} layout="vertical">
          <Title level={4}>LLM 配置（文章生成 + 翻译 + TTS加工）</Title>
          <Form.Item
            label="API Key"
            name="llm_api_key"
            rules={[{ required: true, message: '请输入API Key' }]}
          >
            <Input.Password placeholder="sk-..." />
          </Form.Item>
          <Form.Item
            label="Base URL"
            name="llm_base_url"
            rules={[{ required: true, message: '请输入Base URL' }]}
          >
            <Input placeholder="https://api.example.com/v1" />
          </Form.Item>
          <Form.Item
            label="Model"
            name="llm_model"
            rules={[{ required: true, message: '请输入模型名称' }]}
          >
            <Input placeholder="gpt-4o / claude-3-5-sonnet" />
          </Form.Item>

          <Divider />

          <Title level={4}>TTS 配置（音频生成）</Title>
          <p className="text-gray-500 text-sm mb-4">
            留空则使用LLM的API Key和Base URL
          </p>
          <Form.Item label="API Key" name="tts_api_key">
            <Input.Password placeholder="留空则使用LLM的API Key" />
          </Form.Item>
          <Form.Item label="Base URL" name="tts_base_url">
            <Input placeholder="留空则使用LLM的Base URL" />
          </Form.Item>
          <Form.Item label="Model" name="tts_model">
            <Input placeholder="mimo-v2.5-tts" />
          </Form.Item>
          <Form.Item label="音色" name="tts_voice">
            <Select options={voices} placeholder="选择音色" />
          </Form.Item>

          <Form.Item>
            <Button
              type="primary"
              icon={<SaveOutlined />}
              loading={saving}
              onClick={handleSave}
            >
              保存配置
            </Button>
          </Form.Item>
        </Form>
      </Card>

      <Card title="缓存预热">
        <p className="text-gray-500 text-sm mb-4">
          提前为常用词汇生成翻译缓存，划词时可即时加载，无需等待模型响应。
        </p>
        <TextArea
          rows={6}
          placeholder="输入要缓存的单词，每行一个，或用逗号/分号分隔"
          value={cacheWords}
          onChange={(e) => setCacheWords(e.target.value)}
        />
        <Space className="mt-3 flex-wrap">
          <Button
            icon={<DownloadOutlined />}
            onClick={handleImportFromWords}
            disabled={cacheLoading}
          >
            从单词库导入
          </Button>
          {cacheLoading ? (
            <Button
              danger
              icon={<CloseCircleOutlined />}
              onClick={handleStopPreload}
            >
              停止预热
            </Button>
          ) : (
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              onClick={handleCachePreload}
            >
              开始预热缓存
            </Button>
          )}
        </Space>

        {cacheProgress.total > 0 && (
          <div className="mt-4">
            <Progress percent={progressPercent} status={cacheLoading ? 'active' : undefined} />
            <p className="text-sm text-gray-600">
              总词数 {cacheProgress.total} · 已跳过 {cacheProgress.skipped} · 已生成{' '}
              {cacheProgress.cached} · 失败 {cacheProgress.failed}
            </p>
          </div>
        )}

        {failedWords.length > 0 && (
          <div className="mt-3">
            <p className="text-sm text-red-500">以下词汇缓存失败：</p>
            <List
              size="small"
              bordered
              dataSource={failedWords}
              renderItem={(item) => <List.Item>{item}</List.Item>}
              className="mt-1"
            />
          </div>
        )}
      </Card>
    </div>
  )
}
