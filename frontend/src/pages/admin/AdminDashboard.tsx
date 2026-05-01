import { useEffect, useState, useCallback } from 'react';
import { Row, Col, Card, Statistic, Spin, Button, Typography, Space, message } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { api } from '../../lib/api';
import type { DashboardMetrics } from '../../types/admin';

const { Title } = Typography;

interface MetricItem {
  key: keyof DashboardMetrics;
  label: string;
  accent?: string;
}

const METRICS: MetricItem[] = [
  { key: 'users_total', label: '总用户数', accent: '#5b8def' },
  { key: 'users_today', label: '今日新增', accent: '#34c759' },
  { key: 'members_active', label: '当前会员', accent: '#ff9500' },
  { key: 'dau', label: '今日 DAU', accent: '#5b8def' },
  { key: 'wau', label: '周活跃 WAU', accent: '#5b8def' },
  { key: 'mau', label: '月活跃 MAU', accent: '#5b8def' },
  { key: 'lookups_today', label: '今日查词', accent: '#af52de' },
  { key: 'articles_today', label: '今日生成文章', accent: '#af52de' },
  { key: 'redemptions_today', label: '今日兑换次数', accent: '#ff3b30' },
  { key: 'redemptions_total', label: '累计兑换', accent: '#ff3b30' },
  { key: 'code_active_total', label: '启用激活码', accent: '#34c759' },
];

export default function AdminDashboard() {
  const [data, setData] = useState<DashboardMetrics | null>(null);
  const [loading, setLoading] = useState(false);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<DashboardMetrics>('/api/admin/dashboard/metrics');
      setData(res.data);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  return (
    <div>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 24,
        }}
      >
        <Title level={3} style={{ margin: 0 }}>
          仪表盘
        </Title>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={fetchData} loading={loading}>
            刷新
          </Button>
        </Space>
      </div>

      <Spin spinning={loading && !data}>
        <Row gutter={[16, 16]}>
          {METRICS.map((m) => (
            <Col key={m.key} xs={12} sm={12} md={8} lg={6} xl={6}>
              <Card
                bordered={false}
                style={{
                  borderRadius: 16,
                  boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
                  height: '100%',
                  background: '#fff',
                }}
                bodyStyle={{ padding: 20 }}
              >
                <Statistic
                  title={
                    <span style={{ color: '#86868b', fontSize: 13, fontWeight: 500 }}>
                      {m.label}
                    </span>
                  }
                  value={data ? data[m.key] : 0}
                  valueStyle={{
                    color: m.accent,
                    fontSize: 28,
                    fontWeight: 600,
                    fontVariantNumeric: 'tabular-nums',
                  }}
                />
              </Card>
            </Col>
          ))}
        </Row>
      </Spin>
    </div>
  );
}
