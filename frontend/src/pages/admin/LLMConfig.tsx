import { useEffect, useState } from 'react';
import {
  Card,
  Form,
  Input,
  Select,
  Button,
  message,
  Typography,
  Divider,
  Spin,
} from 'antd';
import { SaveOutlined } from '@ant-design/icons';
import { api } from '../../lib/api';
import { TTS_VOICES, type AdminLLMSettings } from '../../types/admin';

const { Title, Paragraph } = Typography;

export default function LLMConfig() {
  const [form] = Form.useForm<AdminLLMSettings>();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true);
      try {
        const res = await api.get<AdminLLMSettings>('/api/admin/settings/llm');
        form.setFieldsValue(res.data || {});
      } catch (err: any) {
        message.error(err?.response?.data?.detail || '加载配置失败');
      } finally {
        setLoading(false);
      }
    };
    fetchData();
  }, [form]);

  const handleSave = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      await api.put('/api/admin/settings/llm', values);
      message.success('保存成功');
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ maxWidth: 720 }}>
      <Title level={3} style={{ marginTop: 0 }}>
        LLM / TTS 配置
      </Title>
      <Paragraph type="secondary">
        配置全局生效的语言模型与语音合成服务，用于文章生成、翻译以及音频朗读。
      </Paragraph>

      <Card
        bordered={false}
        style={{
          borderRadius: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
        }}
      >
        <Spin spinning={loading}>
          <Form form={form} layout="vertical" requiredMark={false}>
            <Title level={5} style={{ marginTop: 0 }}>
              LLM 配置
            </Title>
            <Form.Item
              label="API Key"
              name="llm_api_key"
              rules={[{ required: true, message: '请输入 API Key' }]}
            >
              <Input.Password placeholder="sk-..." size="large" />
            </Form.Item>
            <Form.Item
              label="Base URL"
              name="llm_base_url"
              rules={[{ required: true, message: '请输入 Base URL' }]}
            >
              <Input placeholder="https://api.example.com/v1" size="large" />
            </Form.Item>
            <Form.Item
              label="Model"
              name="llm_model"
              rules={[{ required: true, message: '请输入模型名称' }]}
            >
              <Input placeholder="gpt-4o / claude-3-5-sonnet" size="large" />
            </Form.Item>

            <Divider />

            <Title level={5}>TTS 配置</Title>
            <Paragraph type="secondary" style={{ marginTop: -8 }}>
              留空将复用上方 LLM 的 API Key 与 Base URL。
            </Paragraph>
            <Form.Item label="API Key" name="tts_api_key">
              <Input.Password placeholder="留空则使用 LLM 配置" size="large" />
            </Form.Item>
            <Form.Item label="Base URL" name="tts_base_url">
              <Input placeholder="留空则使用 LLM 配置" size="large" />
            </Form.Item>
            <Form.Item label="Model" name="tts_model">
              <Input placeholder="mimo-v2.5-tts" size="large" />
            </Form.Item>
            <Form.Item label="音色" name="tts_voice">
              <Select
                size="large"
                placeholder="选择 TTS 音色"
                options={TTS_VOICES.map((v) => ({
                  value: v.id,
                  label: `${v.name} (${v.lang}/${v.gender})`,
                }))}
              />
            </Form.Item>

            <Form.Item style={{ marginBottom: 0, marginTop: 8 }}>
              <Button
                type="primary"
                size="large"
                icon={<SaveOutlined />}
                loading={saving}
                onClick={handleSave}
              >
                保存配置
              </Button>
            </Form.Item>
          </Form>
        </Spin>
      </Card>
    </div>
  );
}
