import { useEffect, useState, useCallback } from 'react';
import {
  Card,
  Table,
  Button,
  Space,
  Modal,
  Form,
  Input,
  InputNumber,
  Radio,
  Switch,
  Typography,
  Tag,
  message,
  Tooltip,
  Popconfirm,
} from 'antd';
import {
  PlusOutlined,
  ThunderboltOutlined,
  DownloadOutlined,
  EditOutlined,
  ReloadOutlined,
  DeleteOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { api, API_BASE } from '../../lib/api';
import type {
  ActivationCodeOut,
  ActivationCodeBatchResult,
  ActivationCodeValueType,
} from '../../types/admin';

const { Title, Text } = Typography;
const { TextArea } = Input;

const PAGE_SIZE = 50;

const formatFaceValue = (
  valueType: ActivationCodeValueType | undefined,
  days: number,
  points: number,
): string => {
  if (valueType === 'points') return `${points} 积分`;
  return `${days} 天`;
};

export default function Codes() {
  const [list, setList] = useState<ActivationCodeOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);

  const [activeOnly, setActiveOnly] = useState(false);
  const [batchFilter, setBatchFilter] = useState('');

  const [reusableOpen, setReusableOpen] = useState(false);
  const [batchOpen, setBatchOpen] = useState(false);
  const [batchResult, setBatchResult] = useState<ActivationCodeBatchResult | null>(null);
  const [editTarget, setEditTarget] = useState<ActivationCodeOut | null>(null);

  const [reusableForm] = Form.useForm();
  const [batchForm] = Form.useForm();
  const [editForm] = Form.useForm();

  const fetchList = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, any> = {
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      };
      if (activeOnly) params.active_only = true;
      if (batchFilter.trim()) params.batch_id = batchFilter.trim();
      const res = await api.get<ActivationCodeOut[]>('/api/admin/codes', { params });
      setList(res.data);
      setHasMore(res.data.length === PAGE_SIZE);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [page, activeOnly, batchFilter]);

  useEffect(() => {
    fetchList();
  }, [fetchList]);

  const handleCreateReusable = async () => {
    try {
      const v = await reusableForm.validateFields();
      const valueType: ActivationCodeValueType = v.value_type ?? 'days';
      const body: Record<string, any> = {
        code: String(v.code).trim().toUpperCase(),
        value_type: valueType,
        days: valueType === 'days' ? v.days : 0,
        points: valueType === 'points' ? v.points : 0,
      };
      if (v.max_uses) body.max_uses = v.max_uses;
      if (v.description) body.description = v.description;
      await api.post('/api/admin/codes/reusable', body);
      message.success('创建成功');
      setReusableOpen(false);
      reusableForm.resetFields();
      setPage(1);
      fetchList();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || '创建失败');
    }
  };

  const handleCreateBatch = async () => {
    try {
      const v = await batchForm.validateFields();
      const valueType: ActivationCodeValueType = v.value_type ?? 'days';
      const body: Record<string, any> = {
        quantity: v.quantity,
        value_type: valueType,
        days: valueType === 'days' ? v.days : 0,
        points: valueType === 'points' ? v.points : 0,
      };
      if (v.description) body.description = v.description;
      const res = await api.post<ActivationCodeBatchResult>('/api/admin/codes/batch', body);
      const faceValue = valueType === 'days' ? Number(v.days) : Number(v.points);
      setBatchResult({
        ...res.data,
        value_type: valueType,
        face_value: faceValue,
      });
      setBatchOpen(false);
      batchForm.resetFields();
      message.success(`已生成 ${res.data.codes.length} 个激活码`);
      setPage(1);
      fetchList();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || '生成失败');
    }
  };

  const handleToggleActive = async (row: ActivationCodeOut) => {
    try {
      await api.patch(`/api/admin/codes/${row.id}`, { active: !row.active });
      message.success(row.active ? '已停用' : '已启用');
      fetchList();
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '操作失败');
    }
  };

  const handleEdit = async () => {
    if (!editTarget) return;
    try {
      const v = await editForm.validateFields();
      await api.patch(`/api/admin/codes/${editTarget.id}`, { description: v.description ?? '' });
      message.success('已更新');
      setEditTarget(null);
      editForm.resetFields();
      fetchList();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || '更新失败');
    }
  };

  const handleDelete = async (row: ActivationCodeOut) => {
    try {
      await api.delete(`/api/admin/codes/${row.id}`);
      message.success('已删除');
      fetchList();
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '删除失败');
    }
  };

  const columns: ColumnsType<ActivationCodeOut> = [
    {
      title: '激活码',
      dataIndex: 'code',
      key: 'code',
      render: (v) => (
        <Text code copyable style={{ fontFamily: 'ui-monospace, SFMono-Regular, monospace' }}>
          {v}
        </Text>
      ),
    },
    {
      title: '类型',
      dataIndex: 'type',
      key: 'type',
      render: (v) =>
        v === 'reusable' ? (
          <Tag color="processing">复用</Tag>
        ) : (
          <Tag color="default">一次性</Tag>
        ),
    },
    {
      title: '兑换类型',
      dataIndex: 'value_type',
      key: 'value_type',
      width: 96,
      render: (v: ActivationCodeValueType | undefined) =>
        v === 'points' ? <Tag color="gold">积分</Tag> : <Tag color="blue">会员</Tag>,
    },
    {
      title: '面值',
      key: 'face_value',
      width: 110,
      render: (_, r) => formatFaceValue(r.value_type, r.days ?? 0, r.points ?? 0),
    },
    {
      title: '已用 / 上限',
      key: 'usage',
      render: (_, r) => `${r.used_count} / ${r.max_uses ?? '∞'}`,
    },
    {
      title: '状态',
      dataIndex: 'active',
      key: 'active',
      render: (v) => (v ? <Tag color="success">启用</Tag> : <Tag color="default">停用</Tag>),
    },
    {
      title: '批次',
      dataIndex: 'batch_id',
      key: 'batch_id',
      ellipsis: true,
      render: (v) => v || <Text type="secondary">-</Text>,
    },
    {
      title: '描述',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
      render: (v) => v || <Text type="secondary">-</Text>,
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v) => (v ? new Date(v).toLocaleString('zh-CN') : '-'),
    },
    {
      title: '操作',
      key: 'actions',
      fixed: 'right',
      width: 220,
      render: (_, r) => (
        <Space>
          <Switch
            size="small"
            checked={r.active}
            onChange={() => handleToggleActive(r)}
          />
          <Tooltip title="编辑描述">
            <Button
              size="small"
              icon={<EditOutlined />}
              onClick={() => {
                setEditTarget(r);
                editForm.setFieldsValue({ description: r.description ?? '' });
              }}
            />
          </Tooltip>
          {r.batch_id && (
            <Tooltip title="下载批次 CSV">
              <a
                href={`${API_BASE}/api/admin/codes/batch/${r.batch_id}/export`}
                target="_blank"
                rel="noreferrer"
              >
                <Button size="small" icon={<DownloadOutlined />} />
              </a>
            </Tooltip>
          )}
          <Popconfirm
            title="确认删除该激活码？"
            description="此操作不可恢复，已兑换记录也将被清除。"
            okText="删除"
            okButtonProps={{ danger: true }}
            cancelText="取消"
            onConfirm={() => handleDelete(r)}
          >
            <Button size="small" type="text" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const downloadBatchCsv = (batchId: string) => {
    const a = document.createElement('a');
    a.href = `${API_BASE}/api/admin/codes/batch/${batchId}/export`;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  const renderBatchSummary = (br: ActivationCodeBatchResult): string => {
    const count = br.codes.length;
    const face = br.face_value ?? 0;
    if (br.value_type === 'points') return `${face} 积分 × ${count} 张`;
    return `${face} 天 × ${count} 张`;
  };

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
          激活码管理
        </Title>
        <Space wrap>
          <Button icon={<PlusOutlined />} onClick={() => setReusableOpen(true)}>
            创建固定激活码
          </Button>
          <Button type="primary" icon={<ThunderboltOutlined />} onClick={() => setBatchOpen(true)}>
            批量生成
          </Button>
        </Space>
      </div>

      <Card
        bordered={false}
        style={{
          borderRadius: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
        }}
        bodyStyle={{ padding: 16 }}
      >
        <Space style={{ marginBottom: 16 }} wrap>
          <span>仅启用</span>
          <Switch
            checked={activeOnly}
            onChange={(v) => {
              setActiveOnly(v);
              setPage(1);
            }}
          />
          <Input
            placeholder="批次 ID"
            allowClear
            value={batchFilter}
            onChange={(e) => setBatchFilter(e.target.value)}
            onPressEnter={() => setPage(1)}
            style={{ width: 240 }}
          />
          <Button icon={<ReloadOutlined />} onClick={fetchList}>
            刷新
          </Button>
        </Space>

        <Table
          rowKey="id"
          loading={loading}
          dataSource={list}
          columns={columns}
          pagination={false}
          scroll={{ x: 1200 }}
          size="middle"
        />

        <div
          style={{
            marginTop: 16,
            display: 'flex',
            justifyContent: 'flex-end',
            gap: 8,
            alignItems: 'center',
          }}
        >
          <Button disabled={page <= 1 || loading} onClick={() => setPage((p) => p - 1)}>
            上一页
          </Button>
          <span style={{ minWidth: 60, textAlign: 'center' }}>第 {page} 页</span>
          <Button disabled={!hasMore || loading} onClick={() => setPage((p) => p + 1)}>
            下一页
          </Button>
        </div>
      </Card>

      {/* Reusable code modal */}
      <Modal
        title="创建固定激活码"
        open={reusableOpen}
        onCancel={() => setReusableOpen(false)}
        onOk={handleCreateReusable}
        destroyOnClose
        okText="创建"
      >
        <Form form={reusableForm} layout="vertical" preserve={false}>
          <Form.Item
            label="激活码"
            name="code"
            rules={[
              { required: true, message: '请输入激活码' },
              { min: 3, max: 64, message: '长度 3-64' },
            ]}
            normalize={(v) => (v ?? '').toUpperCase()}
          >
            <Input placeholder="如 WELCOME2026" maxLength={64} />
          </Form.Item>
          <Form.Item name="value_type" label="兑换类型" initialValue="days">
            <Radio.Group
              options={[
                { label: '会员天数', value: 'days' },
                { label: '积分', value: 'points' },
              ]}
              optionType="button"
              buttonStyle="solid"
            />
          </Form.Item>
          <Form.Item
            noStyle
            shouldUpdate={(prev, next) => prev.value_type !== next.value_type}
          >
            {({ getFieldValue }) =>
              getFieldValue('value_type') === 'points' ? (
                <Form.Item
                  label="积分数量"
                  name="points"
                  rules={[{ required: true, message: '请输入积分数量' }]}
                >
                  <InputNumber min={1} max={1000000} style={{ width: '100%' }} />
                </Form.Item>
              ) : (
                <Form.Item
                  label="会员天数"
                  name="days"
                  rules={[{ required: true, message: '请输入天数' }]}
                >
                  <InputNumber min={1} max={10000} style={{ width: '100%' }} />
                </Form.Item>
              )
            }
          </Form.Item>
          <Form.Item label="使用上限（留空为不限）" name="max_uses">
            <InputNumber min={1} max={1000000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input placeholder="选填" />
          </Form.Item>
        </Form>
      </Modal>

      {/* Batch create modal */}
      <Modal
        title="批量生成一次性激活码"
        open={batchOpen}
        onCancel={() => setBatchOpen(false)}
        onOk={handleCreateBatch}
        destroyOnClose
        okText="生成"
      >
        <Form form={batchForm} layout="vertical" preserve={false}>
          <Form.Item name="value_type" label="兑换类型" initialValue="days">
            <Radio.Group
              options={[
                { label: '会员天数', value: 'days' },
                { label: '积分', value: 'points' },
              ]}
              optionType="button"
              buttonStyle="solid"
            />
          </Form.Item>
          <Form.Item
            noStyle
            shouldUpdate={(prev, next) => prev.value_type !== next.value_type}
          >
            {({ getFieldValue }) =>
              getFieldValue('value_type') === 'points' ? (
                <Form.Item
                  label="积分数量"
                  name="points"
                  rules={[{ required: true, message: '请输入积分数量' }]}
                >
                  <InputNumber min={1} max={1000000} style={{ width: '100%' }} />
                </Form.Item>
              ) : (
                <Form.Item
                  label="会员天数"
                  name="days"
                  rules={[{ required: true, message: '请输入天数' }]}
                >
                  <InputNumber min={1} max={10000} style={{ width: '100%' }} />
                </Form.Item>
              )
            }
          </Form.Item>
          <Form.Item
            label="数量"
            name="quantity"
            rules={[{ required: true, message: '请输入数量' }]}
          >
            <InputNumber min={1} max={10000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input placeholder="选填，便于辨识批次" />
          </Form.Item>
        </Form>
      </Modal>

      {/* Batch result modal */}
      <Modal
        title={
          batchResult
            ? `批次生成结果 (${renderBatchSummary(batchResult)})`
            : '批次生成结果'
        }
        open={!!batchResult}
        onCancel={() => setBatchResult(null)}
        footer={[
          <Button key="dl" icon={<DownloadOutlined />} onClick={() => batchResult && downloadBatchCsv(batchResult.batch_id)}>
            下载 CSV
          </Button>,
          <Button key="ok" type="primary" onClick={() => setBatchResult(null)}>
            完成
          </Button>,
        ]}
        width={520}
      >
        {batchResult && (
          <>
            <div style={{ marginBottom: 8 }}>
              <Text type="secondary">批次 ID：</Text>
              <Text code copyable>
                {batchResult.batch_id}
              </Text>
            </div>
            <TextArea
              readOnly
              rows={12}
              value={batchResult.codes
                .map((c) => (typeof c === 'string' ? c : c.code))
                .join('\n')}
              style={{ fontFamily: 'ui-monospace, SFMono-Regular, monospace' }}
            />
          </>
        )}
      </Modal>

      {/* Edit description */}
      <Modal
        title="编辑描述"
        open={!!editTarget}
        onCancel={() => {
          setEditTarget(null);
          editForm.resetFields();
        }}
        onOk={handleEdit}
        destroyOnClose
        okText="保存"
      >
        <Form form={editForm} layout="vertical" preserve={false}>
          <Form.Item label="描述" name="description">
            <Input placeholder="选填" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
