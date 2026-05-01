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
  Typography,
  Tag,
  message,
  Popconfirm,
} from 'antd';
import {
  SearchOutlined,
  GiftOutlined,
  KeyOutlined,
  StopOutlined,
  CheckCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { api } from '../../lib/api';
import type { AdminUserOut } from '../../types/admin';

const { Title, Text } = Typography;

const PAGE_SIZE = 50;

type ModalKind = 'grant' | 'reset' | null;

export default function Users() {
  const [list, setList] = useState<AdminUserOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [q, setQ] = useState('');
  const [appliedQ, setAppliedQ] = useState('');

  const [modalKind, setModalKind] = useState<ModalKind>(null);
  const [target, setTarget] = useState<AdminUserOut | null>(null);
  const [form] = Form.useForm();

  const fetchList = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, any> = {
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      };
      if (appliedQ.trim()) params.q = appliedQ.trim();
      const res = await api.get<AdminUserOut[]>('/api/admin/users', { params });
      setList(res.data);
      setHasMore(res.data.length === PAGE_SIZE);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [page, appliedQ]);

  useEffect(() => {
    fetchList();
  }, [fetchList]);

  const triggerSearch = () => {
    setPage(1);
    setAppliedQ(q);
  };

  const openModal = (kind: ModalKind, user: AdminUserOut) => {
    setTarget(user);
    setModalKind(kind);
    form.resetFields();
  };

  const closeModal = () => {
    setModalKind(null);
    setTarget(null);
    form.resetFields();
  };

  const handleModalOk = async () => {
    if (!target || !modalKind) return;
    try {
      const v = await form.validateFields();
      if (modalKind === 'grant') {
        await api.post('/api/admin/users/grant', {
          user_id: target.id,
          days: v.days,
          note: v.note || undefined,
        });
        message.success(`已为 ${target.username} 赠送 ${v.days} 天会员`);
      } else if (modalKind === 'reset') {
        await api.post('/api/admin/users/reset-password', {
          user_id: target.id,
          new_password: v.new_password,
        });
        message.success(`已重置 ${target.username} 的密码`);
      }
      closeModal();
      fetchList();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || '操作失败');
    }
  };

  const handleBan = async (user: AdminUserOut, ban: boolean) => {
    try {
      await api.post(`/api/admin/users/${ban ? 'ban' : 'unban'}`, { user_id: user.id });
      message.success(ban ? '已封禁' : '已解封');
      fetchList();
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '操作失败');
    }
  };

  const renderStatus = (u: AdminUserOut) => {
    if (u.deleted_at) return <Tag color="error">已封禁</Tag>;
    return <Tag color="success">正常</Tag>;
  };

  const columns: ColumnsType<AdminUserOut> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 70 },
    {
      title: '用户名',
      dataIndex: 'username',
      key: 'username',
      render: (v) => <Text strong>{v}</Text>,
    },
    {
      title: '邮箱',
      dataIndex: 'email',
      key: 'email',
      ellipsis: true,
      render: (v) => v || <Text type="secondary">-</Text>,
    },
    {
      title: '手机号',
      dataIndex: 'phone',
      key: 'phone',
      render: (v) => v || <Text type="secondary">-</Text>,
    },
    {
      title: '会员到期',
      dataIndex: 'member_until',
      key: 'member_until',
      render: (v) =>
        v ? (
          <Text>{new Date(v).toLocaleDateString('zh-CN')}</Text>
        ) : (
          <Text type="secondary">未开通</Text>
        ),
    },
    {
      title: '状态',
      key: 'status',
      render: (_, r) => renderStatus(r),
    },
    {
      title: '注册时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v) => (v ? new Date(v).toLocaleDateString('zh-CN') : '-'),
    },
    {
      title: '操作',
      key: 'actions',
      fixed: 'right',
      width: 280,
      render: (_, r) => {
        const banned = !!r.deleted_at;
        return (
          <Space wrap>
            <Button
              size="small"
              icon={<GiftOutlined />}
              onClick={() => openModal('grant', r)}
            >
              赠送天数
            </Button>
            <Button
              size="small"
              icon={<KeyOutlined />}
              onClick={() => openModal('reset', r)}
            >
              重置密码
            </Button>
            <Popconfirm
              title={banned ? '确认解封该用户？' : '确认封禁该用户？'}
              okText="确认"
              cancelText="取消"
              onConfirm={() => handleBan(r, !banned)}
            >
              <Button
                size="small"
                type="text"
                danger={!banned}
                icon={banned ? <CheckCircleOutlined /> : <StopOutlined />}
              >
                {banned ? '解封' : '封禁'}
              </Button>
            </Popconfirm>
          </Space>
        );
      },
    },
  ];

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
          用户管理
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
        <Space style={{ marginBottom: 16 }} wrap>
          <Input
            placeholder="搜索用户名 / 邮箱 / 手机号"
            allowClear
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onPressEnter={triggerSearch}
            style={{ width: 280 }}
            prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
          />
          <Button type="primary" icon={<SearchOutlined />} onClick={triggerSearch}>
            搜索
          </Button>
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
          scroll={{ x: 1100 }}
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

      <Modal
        title={
          modalKind === 'grant'
            ? `赠送会员天数 - ${target?.username ?? ''}`
            : `重置密码 - ${target?.username ?? ''}`
        }
        open={!!modalKind}
        onCancel={closeModal}
        onOk={handleModalOk}
        destroyOnClose
        okText="提交"
      >
        <Form form={form} layout="vertical" preserve={false}>
          {modalKind === 'grant' && (
            <>
              <Form.Item
                label="天数"
                name="days"
                rules={[{ required: true, message: '请输入天数' }]}
              >
                <InputNumber min={1} max={10000} style={{ width: '100%' }} />
              </Form.Item>
              <Form.Item label="备注" name="note">
                <Input placeholder="选填" />
              </Form.Item>
            </>
          )}
          {modalKind === 'reset' && (
            <Form.Item
              label="新密码"
              name="new_password"
              rules={[
                { required: true, message: '请输入新密码' },
                { min: 6, message: '至少 6 位' },
              ]}
            >
              <Input.Password placeholder="新密码" />
            </Form.Item>
          )}
        </Form>
      </Modal>
    </div>
  );
}
