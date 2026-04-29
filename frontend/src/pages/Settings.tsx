import { useState, useEffect } from 'react'
import {
  Card,
  Form,
  Input,
  Select,
  Button,
  message,
  Divider,
  Typography,
} from 'antd'
import { SaveOutlined } from '@ant-design/icons'
import { settingsApi } from '../services/api'

const { Title } = Typography

export default function Settings() {
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [voices, setVoices] = useState<{ value: string; label: string }[]>([])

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

  return (
    <div className="max-w-2xl mx-auto space-y-4">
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
    </div>
  )
}
