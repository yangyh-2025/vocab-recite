import { useCallback, useEffect, useState } from 'react'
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
  Statistic,
  Row,
  Col,
  Alert,
  Spin,
} from 'antd'
import {
  ReloadOutlined,
  PlayCircleOutlined,
  StopOutlined,
  SettingOutlined,
  RobotOutlined,
} from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'
import { api } from '../../lib/api'
import type {
  AgentRunOut,
  AgentBudgetResponse,
  AgentJobsCurrentResponse,
} from '../../types/admin'

const { Title } = Typography

export default function AdminAgent() {
  const [runs, setRuns] = useState<AgentRunOut[]>([])
  const [runsLoading, setRunsLoading] = useState(false)
  const [budget, setBudget] = useState<AgentBudgetResponse | null>(null)
  const [budgetLoading, setBudgetLoading] = useState(false)
  const [jobs, setJobs] = useState<AgentJobsCurrentResponse | null>(null)
  const [jobsLoading, setJobsLoading] = useState(false)

  const [budgetModalOpen, setBudgetModalOpen] = useState(false)
  const [budgetForm] = Form.useForm()
  const [budgetSaving, setBudgetSaving] = useState(false)

  const [cancelLoading, setCancelLoading] = useState<Record<string, boolean>>({})
  const [replayLoading, setReplayLoading] = useState<Record<number, boolean>>({})

  const fetchRuns = useCallback(async () => {
    setRunsLoading(true)
    try {
      const res = await api.get<{ runs: AgentRunOut[] }>('/api/admin/agent-runs')
      setRuns(res.data.runs || [])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载运行记录失败')
    } finally {
      setRunsLoading(false)
    }
  }, [])

  const fetchBudget = useCallback(async () => {
    setBudgetLoading(true)
    try {
      const res = await api.get<AgentBudgetResponse>('/api/admin/agent-budget')
      setBudget(res.data)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载预算失败')
    } finally {
      setBudgetLoading(false)
    }
  }, [])

  const fetchJobs = useCallback(async () => {
    setJobsLoading(true)
    try {
      const res = await api.get<AgentJobsCurrentResponse>('/api/admin/agent-jobs/current')
      setJobs(res.data)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载作业状态失败')
    } finally {
      setJobsLoading(false)
    }
  }, [])

  const refreshAll = useCallback(() => {
    void fetchRuns()
    void fetchBudget()
    void fetchJobs()
  }, [fetchRuns, fetchBudget, fetchJobs])

  useEffect(() => {
    refreshAll()
  }, [refreshAll])

  const handleCancelJob = async (userId: number, planDate: string) => {
    const key = `${userId}-${planDate}`
    setCancelLoading((prev) => ({ ...prev, [key]: true }))
    try {
      await api.post('/api/admin/agent-jobs/cancel', { user_id: userId, plan_date: planDate })
      message.success('任务已取消')
      refreshAll()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '取消失败')
    } finally {
      setCancelLoading((prev) => ({ ...prev, [key]: false }))
    }
  }

  const handleReplay = async (runId: number) => {
    setReplayLoading((prev) => ({ ...prev, [runId]: true }))
    try {
      await api.post(`/api/admin/agent-runs/${runId}/replay`)
      message.success('已加入重播队列')
      refreshAll()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '重播失败')
    } finally {
      setReplayLoading((prev) => ({ ...prev, [runId]: false }))
    }
  }

  const handleUpdateBudget = async (values: { llm_limit?: number; tts_limit?: number }) => {
    setBudgetSaving(true)
    try {
      const res = await api.put('/api/admin/agent-budget', {
        llm_limit: values.llm_limit,
        tts_limit: values.tts_limit,
      })
      setBudget((prev) =>
        prev
          ? { ...prev, platform: res.data.budget }
          : { stat_date: res.data.budget?.stat_date || '', platform: res.data.budget, top_spenders: [] },
      )
      message.success('预算已更新')
      setBudgetModalOpen(false)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '更新失败')
    } finally {
      setBudgetSaving(false)
    }
  }

  const platform = budget?.platform
  const totalQueue = jobs ? Object.values(jobs.queue_lengths).reduce((a, b) => a + b, 0) : 0

  const statusTag = (status: string) => {
    const colorMap: Record<string, string> = {
      queued: 'default',
      running: 'processing',
      complete: 'success',
      failed: 'error',
      cancelled: 'warning',
    }
    const labelMap: Record<string, string> = {
      queued: '排队中',
      running: '运行中',
      complete: '完成',
      failed: '失败',
      cancelled: '已取消',
    }
    return <Tag color={colorMap[status] || 'default'}>{labelMap[status] || status}</Tag>
  }

  const degradedTag = (degraded: number, reason?: string | null) => {
    if (degraded === 0) return null
    const labels: Record<number, string> = {
      1: '复读',
      2: '无音频',
      3: '仅单词',
    }
    return (
      <Tag color="orange">
        {labels[degraded] || `降级(${degraded})`}
        {reason ? ` · ${reason}` : ''}
      </Tag>
    )
  }

  const runColumns: ColumnsType<AgentRunOut> = [
    { title: 'ID', dataIndex: 'id', width: 60 },
    { title: '用户', dataIndex: 'username', render: (_, r) => r.username || `UID:${r.user_id}`, width: 120 },
    { title: '日期', dataIndex: 'plan_date', width: 110 },
    { title: '状态', dataIndex: 'status', render: (s) => statusTag(s), width: 90 },
    { title: '优先级', dataIndex: 'priority', width: 80 },
    {
      title: '词就绪',
      dataIndex: 'words_ready_at',
      render: (v) => (v ? '✓' : '—'),
      width: 70,
      align: 'center',
    },
    {
      title: '文就绪',
      dataIndex: 'article_ready_at',
      render: (v) => (v ? '✓' : '—'),
      width: 70,
      align: 'center',
    },
    {
      title: '音就绪',
      dataIndex: 'audio_ready_at',
      render: (v) => (v ? '✓' : '—'),
      width: 70,
      align: 'center',
    },
    { title: 'LLM tokens', dataIndex: 'llm_tokens', width: 100, align: 'right' },
    { title: 'TTS chars', dataIndex: 'tts_chars', width: 100, align: 'right' },
    {
      title: '降级',
      dataIndex: 'degraded',
      render: (d, r) => degradedTag(d, r.degrade_reason),
      width: 140,
    },
    {
      title: '错误',
      dataIndex: 'error',
      render: (v) => (v ? <span className="text-xs text-red-500">{v}</span> : '—'),
      ellipsis: true,
    },
    {
      title: '操作',
      key: 'actions',
      fixed: 'right',
      width: 160,
      render: (_, r) => {
        const cancelKey = `${r.user_id}-${r.plan_date}`
        return (
          <Space size="small">
            <Button
              size="small"
              icon={<PlayCircleOutlined />}
              onClick={() => handleReplay(r.id)}
              loading={replayLoading[r.id]}
            >
              重播
            </Button>
            {r.status === 'running' || r.status === 'queued' ? (
              <Popconfirm
                title="取消任务？"
                onConfirm={() => handleCancelJob(r.user_id, r.plan_date)}
              >
                <Button
                  size="small"
                  danger
                  icon={<StopOutlined />}
                  loading={cancelLoading[cancelKey]}
                >
                  取消
                </Button>
              </Popconfirm>
            ) : null}
          </Space>
        )
      },
    },
  ]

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
          <RobotOutlined /> Agent V3 管理
        </Title>
        <Space>
          <Button icon={<SettingOutlined />} onClick={() => setBudgetModalOpen(true)}>
            调整预算
          </Button>
          <Button icon={<ReloadOutlined />} onClick={refreshAll}>
            刷新
          </Button>
        </Space>
      </div>

      {/* Stats cards */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} md={6}>
          <Card
            bordered={false}
            style={{
              borderRadius: 16,
              boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
            }}
          >
            <Statistic
              title="LLM tokens 今日"
              value={platform?.llm_tokens ?? 0}
              suffix={`/ ${platform?.llm_limit?.toLocaleString() ?? '-'}`}
              loading={budgetLoading}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card
            bordered={false}
            style={{
              borderRadius: 16,
              boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
            }}
          >
            <Statistic
              title="TTS chars 今日"
              value={platform?.tts_chars ?? 0}
              suffix={`/ ${platform?.tts_limit?.toLocaleString() ?? '-'}`}
              loading={budgetLoading}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card
            bordered={false}
            style={{
              borderRadius: 16,
              boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
            }}
          >
            <Statistic
              title="运行 / 失败"
              value={platform?.run_count ?? 0}
              suffix={`/ ${platform?.fail_count ?? 0}`}
              loading={budgetLoading}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card
            bordered={false}
            style={{
              borderRadius: 16,
              boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
            }}
          >
            <Statistic
              title="队列 / 进行中"
              value={totalQueue}
              suffix={`/ ${jobs?.in_flight?.length ?? 0}`}
              loading={jobsLoading}
            />
          </Card>
        </Col>
      </Row>

      {/* Top spenders */}
      {budget && budget.top_spenders.length > 0 && (
        <Card
          bordered={false}
          title="今日 Top 消耗用户"
          style={{
            borderRadius: 16,
            boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
            marginBottom: 16,
          }}
          bodyStyle={{ padding: 16 }}
        >
          <Table
            size="small"
            pagination={false}
            dataSource={budget.top_spenders}
            rowKey="user_id"
            columns={[
              { title: 'UID', dataIndex: 'user_id', width: 80 },
              { title: '用户名', dataIndex: 'username', render: (v) => v || '-' },
              { title: 'LLM tokens', dataIndex: 'llm_tokens', align: 'right' },
              { title: 'TTS chars', dataIndex: 'tts_chars', align: 'right' },
              { title: '运行次数', dataIndex: 'run_count', align: 'right' },
              {
                title: '消耗分',
                dataIndex: 'spend_score',
                align: 'right',
                render: (v: number) => v.toFixed(2),
              },
            ]}
          />
        </Card>
      )}

      {/* In-flight jobs */}
      {jobs && jobs.in_flight.length > 0 && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16, borderRadius: 12 }}
          message={`当前有 ${jobs.in_flight.length} 个作业正在处理`}
          description={
            <Space size="small" wrap>
              {jobs.in_flight.map((j) => (
                <Tag key={j.job_id || `${j.user_id}-${j.plan_date}`}>
                  UID:{j.user_id} · {j.plan_date} · {j.status}
                </Tag>
              ))}
            </Space>
          }
        />
      )}

      {/* Runs table */}
      <Card
        bordered={false}
        title="运行记录（最近 200 条）"
        style={{
          borderRadius: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04)',
        }}
        bodyStyle={{ padding: 16 }}
      >
        <Table
          size="small"
          rowKey="id"
          loading={runsLoading}
          columns={runColumns}
          dataSource={runs}
          pagination={false}
          scroll={{ x: 1200 }}
        />
      </Card>

      {/* Budget modal */}
      <Modal
        title="调整平台预算"
        open={budgetModalOpen}
        onCancel={() => {
          setBudgetModalOpen(false)
          budgetForm.resetFields()
        }}
        onOk={() => budgetForm.submit()}
        confirmLoading={budgetSaving}
        destroyOnClose
      >
        <Form
          form={budgetForm}
          layout="vertical"
          onFinish={handleUpdateBudget}
          preserve={false}
          initialValues={{
            llm_limit: platform?.llm_limit ?? 5000000,
            tts_limit: platform?.tts_limit ?? 2000000,
          }}
        >
          <Form.Item
            label="LLM tokens 日限额"
            name="llm_limit"
            rules={[{ required: true, message: '请输入限额' }]}
          >
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            label="TTS chars 日限额"
            name="tts_limit"
            rules={[{ required: true, message: '请输入限额' }]}
          >
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
