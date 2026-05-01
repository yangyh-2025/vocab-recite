import { useEffect, useState } from 'react';
import { Card, Switch, Typography, message, Spin, Tag } from 'antd';
import { SafetyCertificateOutlined } from '@ant-design/icons';
import { api } from '../../lib/api';
import type { CaptchaSettings } from '../../types/admin';

const { Title, Paragraph } = Typography;

export default function CaptchaConfig() {
  const [enabled, setEnabled] = useState<boolean>(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true);
      try {
        const res = await api.get<CaptchaSettings>('/api/admin/settings/captcha');
        setEnabled(!!res.data?.enabled);
      } catch (err: any) {
        message.error(err?.response?.data?.detail || '加载配置失败');
      } finally {
        setLoading(false);
      }
    };
    fetchData();
  }, []);

  const handleToggle = async (val: boolean) => {
    setSaving(true);
    try {
      await api.put('/api/admin/settings/captcha', { enabled: val });
      setEnabled(val);
      message.success(val ? '已启用图形验证码' : '已关闭图形验证码');
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ maxWidth: 720 }}>
      <Title level={3} style={{ marginTop: 0 }}>
        图形验证码
      </Title>
      <Paragraph type="secondary">
        登录、注册、找回密码、修改邮箱、注销账户等敏感操作需要图形验证码。
      </Paragraph>

      <Spin spinning={loading}>
        <Card
          bordered={false}
          style={{
            borderRadius: 16,
            boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 16,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
              <div
                style={{
                  width: 48,
                  height: 48,
                  borderRadius: 12,
                  background: 'rgba(91,141,239,0.1)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: '#5b8def',
                  fontSize: 22,
                }}
              >
                <SafetyCertificateOutlined />
              </div>
              <div>
                <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 2 }}>
                  启用图形验证码 {enabled ? <Tag color="success">已启用</Tag> : <Tag>已关闭</Tag>}
                </div>
                <div style={{ fontSize: 13, color: '#86868b' }}>
                  关闭后敏感操作不再要求填写验证码，可能降低安全性。
                </div>
              </div>
            </div>
            <Switch checked={enabled} loading={saving} onChange={handleToggle} />
          </div>
        </Card>
      </Spin>
    </div>
  );
}
