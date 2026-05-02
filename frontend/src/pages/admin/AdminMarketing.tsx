import { useEffect, useState } from 'react';
import {
  Card,
  Form,
  Input,
  InputNumber,
  Radio,
  Button,
  Modal,
  Space,
  Spin,
  Typography,
  Tag,
  Alert,
  Statistic,
  Row,
  Col,
  Collapse,
  message,
} from 'antd';
import {
  SendOutlined,
  ReloadOutlined,
  EyeOutlined,
  TeamOutlined,
  CheckCircleTwoTone,
  CloseCircleTwoTone,
  MinusCircleTwoTone,
  ClockCircleOutlined,
} from '@ant-design/icons';
import {
  previewMarketingTargets,
  sendMarketingEmail,
  type AdminMarketingEmailRequest,
  type AdminMarketingEmailResponse,
  type MarketingTarget,
} from '../../lib/api';

const { Title, Paragraph, Text } = Typography;
const { TextArea } = Input;

interface MarketingFormValues {
  subject: string;
  target: MarketingTarget;
  html_body: string;
  text_body?: string;
  throttle_ms: number;
}

const TARGET_LABELS: Record<MarketingTarget, string> = {
  all: '全部用户',
  members: '仅会员',
  non_members: '仅非会员',
};

const HTML_PLACEHOLDER = `<h1>标题</h1>
<p>亲爱的用户：</p>
<p>这里是邮件正文，可以使用 HTML 标签进行排版。</p>
<p>祝学习愉快！<br/>—— 文中背单词团队</p>`;

export default function AdminMarketing() {
  const [form] = Form.useForm<MarketingFormValues>();
  const [previewCount, setPreviewCount] = useState<number | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [previewModalOpen, setPreviewModalOpen] = useState(false);
  const [result, setResult] = useState<AdminMarketingEmailResponse | null>(null);

  const target = Form.useWatch('target', form);
  const htmlBody = Form.useWatch('html_body', form);

  const fetchPreview = async (t: MarketingTarget) => {
    setPreviewLoading(true);
    try {
      const res = await previewMarketingTargets(t);
      setPreviewCount(res.data.total_recipients);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载收件人统计失败');
      setPreviewCount(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  useEffect(() => {
    if (target) {
      fetchPreview(target);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target]);

  const doSend = async (values: MarketingFormValues) => {
    setSending(true);
    setResult(null);
    try {
      const payload: AdminMarketingEmailRequest = {
        subject: values.subject.trim(),
        html_body: values.html_body,
        target: values.target,
        throttle_ms: values.throttle_ms,
      };
      const trimmedText = values.text_body?.trim();
      if (trimmedText) {
        payload.text_body = trimmedText;
      }
      const res = await sendMarketingEmail(payload);
      setResult(res.data);
      message.success(`发送完成：成功 ${res.data.sent}，失败 ${res.data.failed}`);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发送失败');
    } finally {
      setSending(false);
    }
  };

  const handleSendClick = async () => {
    let values: MarketingFormValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    const count = previewCount ?? 0;
    Modal.confirm({
      title: '确认发送营销邮件',
      icon: <SendOutlined style={{ color: '#fa8c16' }} />,
      content: (
        <div>
          <Paragraph style={{ marginBottom: 8 }}>
            确定向 <Text strong style={{ color: '#fa541c' }}>{count}</Text> 个
            <Text strong>「{TARGET_LABELS[values.target]}」</Text>发送邮件吗？
          </Paragraph>
          <Paragraph type="warning" style={{ margin: 0 }}>
            此操作无法撤销，且会真实发送邮件。
          </Paragraph>
        </div>
      ),
      okText: '确认发送',
      okButtonProps: { danger: true, icon: <SendOutlined /> },
      cancelText: '取消',
      onOk: () => doSend(values),
    });
  };

  return (
    <div style={{ maxWidth: 880 }}>
      <Title level={3} style={{ marginTop: 0 }}>
        营销邮件
      </Title>
      <Paragraph type="secondary">
        向用户发送一对一邮件，保护用户隐私（不会群发，不暴露其他用户邮箱）。
      </Paragraph>

      <Card
        bordered={false}
        style={{
          borderRadius: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
        }}
      >
        <Spin spinning={sending} tip="正在发送邮件，请勿关闭页面...">
          <Form
            form={form}
            layout="vertical"
            requiredMark={false}
            initialValues={{
              target: 'all' as MarketingTarget,
              throttle_ms: 200,
              html_body: '',
              subject: '',
            }}
          >
            <Form.Item
              label="邮件主题"
              name="subject"
              rules={[
                { required: true, message: '请输入邮件主题' },
                { max: 200, message: '主题不能超过 200 字符' },
              ]}
            >
              <Input
                placeholder="例如：文中背单词 5 月新功能上线 🎉"
                size="large"
                maxLength={200}
                showCount
              />
            </Form.Item>

            <Form.Item
              label="收件对象"
              name="target"
              rules={[{ required: true, message: '请选择收件对象' }]}
            >
              <Radio.Group buttonStyle="solid" size="large">
                <Radio.Button value="all">全部用户</Radio.Button>
                <Radio.Button value="members">仅会员</Radio.Button>
                <Radio.Button value="non_members">仅非会员</Radio.Button>
              </Radio.Group>
            </Form.Item>

            <Form.Item
              label={
                <Space>
                  <span>HTML 内容</span>
                  <Button
                    size="small"
                    type="link"
                    icon={<EyeOutlined />}
                    onClick={() => setPreviewModalOpen(true)}
                    disabled={!htmlBody?.trim()}
                  >
                    预览邮件
                  </Button>
                </Space>
              }
              name="html_body"
              rules={[{ required: true, message: '请输入 HTML 邮件内容' }]}
            >
              <TextArea
                rows={12}
                placeholder={HTML_PLACEHOLDER}
                style={{
                  fontFamily:
                    'ui-monospace, "JetBrains Mono", "SFMono-Regular", Menlo, monospace',
                  fontSize: 13,
                }}
              />
            </Form.Item>

            <Form.Item
              label="纯文本备份"
              name="text_body"
              tooltip="用于不支持 HTML 的邮件客户端。留空则自动从 HTML 提取。"
            >
              <TextArea
                rows={4}
                placeholder="留空则自动从 HTML 提取纯文本版本"
              />
            </Form.Item>

            <Form.Item
              label="节流间隔"
              name="throttle_ms"
              tooltip="每封邮件之间的延迟，防止 SMTP 限流。"
              rules={[{ required: true, message: '请输入节流间隔' }]}
            >
              <InputNumber
                min={0}
                max={5000}
                step={50}
                size="large"
                style={{ width: 200 }}
                addonAfter="ms"
              />
            </Form.Item>

            <Card
              size="small"
              style={{
                background:
                  'linear-gradient(135deg, rgba(0,122,255,0.06) 0%, rgba(255,149,0,0.06) 100%)',
                border: '1px solid rgba(0,122,255,0.15)',
                borderRadius: 12,
                marginBottom: 16,
              }}
            >
              <Row align="middle" gutter={16}>
                <Col flex="auto">
                  <Space size={12} align="center">
                    <TeamOutlined style={{ fontSize: 22, color: 'var(--apple-blue, #007aff)' }} />
                    <div>
                      <div style={{ fontSize: 12, color: '#86868b' }}>预计收件人</div>
                      <div style={{ fontSize: 22, fontWeight: 600, lineHeight: 1.2 }}>
                        {previewLoading ? (
                          <Spin size="small" />
                        ) : previewCount !== null ? (
                          <span>
                            {previewCount.toLocaleString()}{' '}
                            <Text type="secondary" style={{ fontSize: 13, fontWeight: 400 }}>
                              人
                            </Text>
                          </span>
                        ) : (
                          <Text type="secondary">--</Text>
                        )}
                      </div>
                    </div>
                    {target && (
                      <Tag color="processing" style={{ marginLeft: 4 }}>
                        {TARGET_LABELS[target]}
                      </Tag>
                    )}
                  </Space>
                </Col>
                <Col>
                  <Button
                    icon={<ReloadOutlined />}
                    loading={previewLoading}
                    onClick={() => target && fetchPreview(target)}
                  >
                    刷新统计
                  </Button>
                </Col>
              </Row>
            </Card>

            <Form.Item style={{ marginBottom: 0 }}>
              <Space>
                <Button
                  type="primary"
                  size="large"
                  danger
                  icon={<SendOutlined />}
                  loading={sending}
                  onClick={handleSendClick}
                >
                  发送邮件
                </Button>
                <Button
                  size="large"
                  icon={<EyeOutlined />}
                  onClick={() => setPreviewModalOpen(true)}
                  disabled={!htmlBody?.trim()}
                >
                  预览邮件
                </Button>
              </Space>
            </Form.Item>
          </Form>
        </Spin>
      </Card>

      {result && (
        <Card
          bordered={false}
          style={{
            marginTop: 24,
            borderRadius: 16,
            boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
          }}
        >
          <Alert
            type={result.failed === 0 ? 'success' : 'warning'}
            showIcon
            message={
              result.failed === 0
                ? '发送完成，所有邮件已成功发出'
                : `发送完成，${result.failed} 封邮件失败`
            }
            style={{ marginBottom: 20, borderRadius: 12 }}
          />
          <Row gutter={16}>
            <Col xs={12} sm={6}>
              <Statistic
                title="总收件人"
                value={result.total_recipients}
                prefix={<TeamOutlined />}
              />
            </Col>
            <Col xs={12} sm={6}>
              <Statistic
                title="成功"
                value={result.sent}
                valueStyle={{ color: '#52c41a' }}
                prefix={<CheckCircleTwoTone twoToneColor="#52c41a" />}
              />
            </Col>
            <Col xs={12} sm={6}>
              <Statistic
                title="失败"
                value={result.failed}
                valueStyle={{ color: result.failed > 0 ? '#ff4d4f' : undefined }}
                prefix={<CloseCircleTwoTone twoToneColor="#ff4d4f" />}
              />
            </Col>
            <Col xs={12} sm={6}>
              <Statistic
                title="跳过"
                value={result.skipped}
                prefix={<MinusCircleTwoTone twoToneColor="#bfbfbf" />}
              />
            </Col>
          </Row>
          <div style={{ marginTop: 16, color: '#86868b' }}>
            <Space>
              <ClockCircleOutlined />
              <span>耗时 {result.duration_seconds.toFixed(2)} 秒</span>
            </Space>
          </div>
          {result.failed_emails.length > 0 && (
            <Collapse
              style={{ marginTop: 16 }}
              items={[
                {
                  key: 'failed',
                  label: `失败邮箱列表 (${result.failed_emails.length})`,
                  children: (
                    <div
                      style={{
                        maxHeight: 240,
                        overflow: 'auto',
                        fontFamily:
                          'ui-monospace, "JetBrains Mono", monospace',
                        fontSize: 13,
                      }}
                    >
                      {result.failed_emails.map((e) => (
                        <div key={e} style={{ padding: '2px 0' }}>
                          {e}
                        </div>
                      ))}
                    </div>
                  ),
                },
              ]}
            />
          )}
        </Card>
      )}

      <Modal
        title="邮件预览"
        open={previewModalOpen}
        onCancel={() => setPreviewModalOpen(false)}
        footer={[
          <Button key="close" onClick={() => setPreviewModalOpen(false)}>
            关闭
          </Button>,
        ]}
        width={720}
      >
        <div
          style={{
            border: '1px solid #f0f0f0',
            borderRadius: 8,
            padding: 16,
            background: '#fff',
            maxHeight: '60vh',
            overflow: 'auto',
          }}
          dangerouslySetInnerHTML={{ __html: htmlBody || '' }}
        />
      </Modal>
    </div>
  );
}
