import { useEffect, useState } from 'react';
import {
  Card,
  Form,
  Input,
  InputNumber,
  Switch,
  Button,
  message,
  Typography,
  Divider,
  Spin,
  Space,
} from 'antd';
import { SaveOutlined, SendOutlined } from '@ant-design/icons';
import { api } from '../../lib/api';
import type { AdminEmailSettings } from '../../types/admin';

const { Title, Paragraph } = Typography;

interface EmailFormValues {
  smtp_host?: string;
  smtp_port?: number;
  smtp_user?: string;
  smtp_password?: string;
  smtp_from?: string;
  smtp_from_name?: string;
  smtp_use_tls?: boolean;
}

export default function EmailConfig() {
  const [form] = Form.useForm<EmailFormValues>();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testTo, setTestTo] = useState('');
  const [passwordSet, setPasswordSet] = useState(false);

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await api.get<AdminEmailSettings>('/api/admin/settings/email');
      const data = res.data || {};
      setPasswordSet(!!data.smtp_password_set);
      form.setFieldsValue({
        smtp_host: data.smtp_host,
        smtp_port: data.smtp_port ?? 465,
        smtp_user: data.smtp_user,
        smtp_password: '',
        smtp_from: data.smtp_from,
        smtp_from_name: data.smtp_from_name ?? '文中背单词',
        smtp_use_tls: data.smtp_use_tls ?? true,
      });
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载邮件配置失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSave = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      const body: EmailFormValues = { ...values };
      if (!body.smtp_password) {
        delete body.smtp_password;
      }
      await api.put('/api/admin/settings/email', body);
      message.success('保存成功');
      form.setFieldsValue({ smtp_password: '' });
      setPasswordSet(true);
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    if (!testTo) {
      message.warning('请输入收件邮箱');
      return;
    }
    setTesting(true);
    try {
      await api.post('/api/admin/settings/email/test', { to: testTo });
      message.success(`测试邮件已发送到 ${testTo}`);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发送失败');
    } finally {
      setTesting(false);
    }
  };

  return (
    <div style={{ maxWidth: 720 }}>
      <Title level={3} style={{ marginTop: 0 }}>
        邮件 (SMTP) 配置
      </Title>
      <Paragraph type="secondary">用于发送验证码、密码重置、系统通知等邮件。</Paragraph>

      <Card
        bordered={false}
        style={{
          borderRadius: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
        }}
      >
        <Spin spinning={loading}>
          <Form form={form} layout="vertical" requiredMark={false}>
            <Form.Item label="SMTP 服务器" name="smtp_host">
              <Input placeholder="smtp.example.com" size="large" />
            </Form.Item>
            <Form.Item label="端口" name="smtp_port">
              <InputNumber min={1} max={65535} size="large" style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item label="发件账号" name="smtp_user">
              <Input placeholder="noreply@example.com" size="large" />
            </Form.Item>
            <Form.Item label="密码 / 授权码" name="smtp_password">
              <Input.Password
                size="large"
                placeholder={passwordSet ? '已配置（输入新密码以更新）' : '请输入 SMTP 密码或授权码'}
              />
            </Form.Item>
            <Form.Item label="发件人邮箱" name="smtp_from" tooltip="留空将使用发件账号">
              <Input placeholder="留空将使用发件账号" size="large" />
            </Form.Item>
            <Form.Item label="发件人名称" name="smtp_from_name">
              <Input placeholder="文中背单词" size="large" />
            </Form.Item>
            <Form.Item label="启用 TLS" name="smtp_use_tls" valuePropName="checked">
              <Switch />
            </Form.Item>

            <Form.Item style={{ marginBottom: 0 }}>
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

        <Divider />

        <Title level={5} style={{ marginTop: 0 }}>
          测试发送
        </Title>
        <Paragraph type="secondary">使用当前已保存的配置发送一封测试邮件。</Paragraph>
        <Space.Compact style={{ width: '100%', maxWidth: 480 }}>
          <Input
            size="large"
            placeholder="收件邮箱"
            value={testTo}
            onChange={(e) => setTestTo(e.target.value)}
          />
          <Button
            type="primary"
            size="large"
            icon={<SendOutlined />}
            loading={testing}
            onClick={handleTest}
          >
            发送测试邮件
          </Button>
        </Space.Compact>
      </Card>
    </div>
  );
}
