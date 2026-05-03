import { useCallback, useEffect, useState } from 'react'
import {
  Button,
  Card,
  Drawer,
  Form,
  Input,
  InputNumber,
  List,
  message,
  Modal,
  Popconfirm,
  Progress,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  Upload,
  Alert,
} from 'antd'
import type { UploadFile } from 'antd/es/upload/interface'
import {
  CloudDownloadOutlined,
  DeleteOutlined,
  EditOutlined,
  FileExcelOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  StopOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons'
import { adminWordBookApi } from '../../services/api'
import type { WordBook, WordBookEntry } from '../../types'
import { useCacheJob } from '../../hooks/useCacheJob'

const { Title, Text } = Typography
const { TextArea } = Input

interface BookFormValues {
  name: string
  description?: string
  cover_emoji?: string
  sort_order?: number
}

export default function AdminWordBooks() {
  const [books, setBooks] = useState<WordBook[]>([])
  const [loading, setLoading] = useState(true)
  const [createOpen, setCreateOpen] = useState(false)
  const [editing, setEditing] = useState<WordBook | null>(null)
  const [entriesBook, setEntriesBook] = useState<WordBook | null>(null)
  const [entries, setEntries] = useState<WordBookEntry[]>([])
  const [entriesLoading, setEntriesLoading] = useState(false)
  const [addWords, setAddWords] = useState('')
  const [addingWords, setAddingWords] = useState(false)
  const [importing, setImporting] = useState(false)
  const [preheatBook, setPreheatBook] = useState<WordBook | null>(null)
  const [createForm] = Form.useForm<BookFormValues>()
  const [editForm] = Form.useForm<BookFormValues>()

  const preheatScope = preheatBook ? `wordbook-${preheatBook.id}` : undefined
  const cacheJob = useCacheJob(preheatScope)

  const fetchBooks = useCallback(async () => {
    setLoading(true)
    try {
      const res = await adminWordBookApi.list()
      setBooks(res.data)
    } catch {
      message.error('加载词书列表失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchBooks()
  }, [fetchBooks])

  const reloadEntries = useCallback(async (bookId: number) => {
    setEntriesLoading(true)
    try {
      const res = await adminWordBookApi.listEntries(bookId)
      setEntries(res.data)
    } catch {
      message.error('加载词条失败')
    } finally {
      setEntriesLoading(false)
    }
  }, [])

  const openEntries = useCallback(
    async (book: WordBook) => {
      setEntriesBook(book)
      setAddWords('')
      await reloadEntries(book.id)
    },
    [reloadEntries],
  )

  const closeEntries = () => {
    setEntriesBook(null)
    setEntries([])
    setAddWords('')
  }

  const handleCreate = async (values: BookFormValues) => {
    try {
      await adminWordBookApi.create({
        name: values.name.trim(),
        description: values.description?.trim() || undefined,
        cover_emoji: values.cover_emoji?.trim() || undefined,
        sort_order: values.sort_order ?? 0,
      })
      message.success('创建成功')
      setCreateOpen(false)
      createForm.resetFields()
      fetchBooks()
    } catch (err: unknown) {
      const detail =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined
      message.error(detail || '创建失败')
    }
  }

  const openEdit = (book: WordBook) => {
    setEditing(book)
    editForm.setFieldsValue({
      name: book.name,
      description: book.description || undefined,
      cover_emoji: book.cover_emoji || undefined,
      sort_order: book.sort_order,
    })
  }

  const handleEdit = async (values: BookFormValues) => {
    if (!editing) return
    try {
      await adminWordBookApi.update(editing.id, {
        name: values.name?.trim(),
        description: values.description?.trim() || '',
        cover_emoji: values.cover_emoji?.trim() || undefined,
        sort_order: values.sort_order,
      })
      message.success('已更新')
      setEditing(null)
      fetchBooks()
    } catch (err: unknown) {
      const detail =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined
      message.error(detail || '更新失败')
    }
  }

  const handleToggleActive = async (book: WordBook, value: boolean) => {
    try {
      await adminWordBookApi.update(book.id, { is_active: value })
      message.success(value ? '已上架' : '已下架')
      fetchBooks()
    } catch {
      message.error('操作失败')
    }
  }

  const handleDelete = async (book: WordBook) => {
    try {
      await adminWordBookApi.delete(book.id)
      message.success('已删除')
      fetchBooks()
    } catch {
      message.error('删除失败')
    }
  }

  const handleAddWords = async () => {
    if (!entriesBook) return
    const words = addWords
      .split(/[\n,，;；]/)
      .map((w) => w.trim().toLowerCase())
      .filter(Boolean)
    if (words.length === 0) {
      message.warning('请输入要添加的单词')
      return
    }
    setAddingWords(true)
    try {
      const res = await adminWordBookApi.addEntries(entriesBook.id, words)
      message.success(`新增 ${res.data.added} 个，跳过 ${res.data.skipped} 个`)
      setAddWords('')
      await reloadEntries(entriesBook.id)
      fetchBooks()
    } catch {
      message.error('批量添加失败')
    } finally {
      setAddingWords(false)
    }
  }

  const handleImport = async (file: UploadFile) => {
    if (!entriesBook) return false
    const realFile = file as unknown as File
    setImporting(true)
    try {
      const res = await adminWordBookApi.importExcel(entriesBook.id, realFile)
      message.success(`导入完成：新增 ${res.data.added}，跳过 ${res.data.skipped}`)
      await reloadEntries(entriesBook.id)
      fetchBooks()
    } catch (err: unknown) {
      const detail =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined
      message.error(detail || '导入失败')
    } finally {
      setImporting(false)
    }
    return false
  }

  const handleDeleteEntry = async (entry: WordBookEntry) => {
    if (!entriesBook) return
    try {
      await adminWordBookApi.deleteEntry(entriesBook.id, entry.id)
      await reloadEntries(entriesBook.id)
      fetchBooks()
    } catch {
      message.error('删除失败')
    }
  }

  const startPreheat = useCallback(
    async (book: WordBook) => {
      const result = await cacheJob.start({
        scope: 'wordbook',
        book_id: book.id,
      })
      if (!result.ok) {
        if (result.conflict) {
          const c = result.conflict
          Modal.warning({
            title: '已有预热任务在运行',
            content: `当前已有任务在跑：${c.scope_label} (${
              (c.skipped || 0) + (c.cached || 0) + (c.failed || 0)
            }/${c.total})。是否先停止再开始？`,
            okText: '先停止再开始',
            okCancel: true,
            onOk: async () => {
              await cacheJob.stop()
              setTimeout(() => {
                void cacheJob.start({ scope: 'wordbook', book_id: book.id })
              }, 500)
            },
          })
        } else if (result.error) {
          message.error(`预热失败：${result.error}`)
        }
      }
    },
    [cacheJob],
  )

  const openPreheat = (book: WordBook) => {
    setPreheatBook(book)
  }

  const closePreheat = () => {
    setPreheatBook(null)
  }

  const stopPreheat = async () => {
    await cacheJob.stop()
  }

  const { progress, isRunning, job, failedWords, otherScopeJob } = cacheJob

  const preheatPercent =
    progress.total > 0
      ? Math.round((progress.processed / progress.total) * 100)
      : 0

  const columns = [
    {
      title: '词书',
      dataIndex: 'name',
      key: 'name',
      render: (_: unknown, record: WordBook) => (
        <Space>
          <span className="text-xl">{record.cover_emoji || '📘'}</span>
          <div>
            <div className="font-medium text-[var(--apple-text)]">{record.name}</div>
            {record.description && (
              <div className="text-xs text-[var(--apple-text-secondary)]">
                {record.description}
              </div>
            )}
          </div>
        </Space>
      ),
    },
    {
      title: '词数',
      dataIndex: 'word_count',
      key: 'word_count',
      width: 90,
      render: (v: number) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: '排序',
      dataIndex: 'sort_order',
      key: 'sort_order',
      width: 80,
    },
    {
      title: '状态',
      dataIndex: 'is_active',
      key: 'is_active',
      width: 100,
      render: (_: boolean, record: WordBook) => (
        <Switch
          size="small"
          checked={record.is_active}
          onChange={(v) => handleToggleActive(record, v)}
        />
      ),
    },
    {
      title: '操作',
      key: 'action',
      render: (_: unknown, record: WordBook) => (
        <Space wrap>
          <Button
            type="text"
            size="small"
            icon={<UnorderedListOutlined />}
            onClick={() => openEntries(record)}
          >
            管理词条
          </Button>
          <Button
            type="text"
            size="small"
            icon={<CloudDownloadOutlined />}
            onClick={() => openPreheat(record)}
          >
            预热缓存
          </Button>
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            onClick={() => openEdit(record)}
          >
            编辑
          </Button>
          <Popconfirm title={`删除「${record.name}」？`} onConfirm={() => handleDelete(record)}>
            <Button type="text" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const stopDisabled = !isRunning && job?.status !== 'stopping'

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Title level={3} style={{ margin: 0 }}>
          词书管理
        </Title>
        <Button
          type="primary"
          icon={<PlusOutlined />}
          onClick={() => setCreateOpen(true)}
          className="rounded-xl"
        >
          新建词书
        </Button>
      </div>

      <Card
        bordered={false}
        style={{ borderRadius: 16, boxShadow: '0 1px 3px rgba(0,0,0,0.04)' }}
      >
        <Table
          rowKey="id"
          columns={columns}
          dataSource={books}
          loading={loading}
          pagination={false}
          size="middle"
        />
      </Card>

      {/* Create modal */}
      <Modal
        title="新建词书"
        open={createOpen}
        onCancel={() => {
          setCreateOpen(false)
          createForm.resetFields()
        }}
        onOk={() => createForm.submit()}
        okText="创建"
        destroyOnClose
      >
        <Form
          form={createForm}
          layout="vertical"
          onFinish={handleCreate}
          preserve={false}
          initialValues={{ cover_emoji: '📘', sort_order: 0 }}
        >
          <Form.Item
            label="名称"
            name="name"
            rules={[{ required: true, message: '请输入词书名称' }]}
          >
            <Input placeholder="如：高考核心 3500 词" />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input placeholder="简短介绍（可选）" />
          </Form.Item>
          <Form.Item label="封面图标" name="cover_emoji">
            <Input placeholder="一个 emoji，如 📘" maxLength={4} />
          </Form.Item>
          <Form.Item label="排序" name="sort_order">
            <InputNumber min={0} max={9999} />
          </Form.Item>
        </Form>
      </Modal>

      {/* Edit modal */}
      <Modal
        title={editing ? `编辑「${editing.name}」` : '编辑词书'}
        open={!!editing}
        onCancel={() => setEditing(null)}
        onOk={() => editForm.submit()}
        okText="保存"
        destroyOnClose
      >
        <Form form={editForm} layout="vertical" onFinish={handleEdit} preserve={false}>
          <Form.Item label="名称" name="name" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input />
          </Form.Item>
          <Form.Item label="封面图标" name="cover_emoji">
            <Input maxLength={4} />
          </Form.Item>
          <Form.Item label="排序" name="sort_order">
            <InputNumber min={0} max={9999} />
          </Form.Item>
        </Form>
      </Modal>

      {/* Entries drawer */}
      <Drawer
        title={entriesBook ? `「${entriesBook.name}」词条` : '词条'}
        open={!!entriesBook}
        onClose={closeEntries}
        width={620}
      >
        {entriesBook && (
          <div className="space-y-4">
            <Card size="small" bordered={false} style={{ background: '#F9F9FB' }}>
              <div className="mb-2 text-sm font-medium">批量添加</div>
              <TextArea
                rows={4}
                placeholder="每行一个，或用逗号 / 分号分隔"
                value={addWords}
                onChange={(e) => setAddWords(e.target.value)}
              />
              <Space className="mt-3">
                <Button
                  type="primary"
                  loading={addingWords}
                  onClick={handleAddWords}
                  icon={<PlusOutlined />}
                >
                  添加单词
                </Button>
                <Upload
                  accept=".xlsx,.xls"
                  showUploadList={false}
                  beforeUpload={(file) => handleImport(file as unknown as UploadFile)}
                >
                  <Button loading={importing} icon={<FileExcelOutlined />}>
                    Excel 导入
                  </Button>
                </Upload>
              </Space>
            </Card>

            <div>
              <div className="mb-2 flex items-center justify-between">
                <Text strong>已收录 {entries.length} 个</Text>
                <Button size="small" onClick={() => reloadEntries(entriesBook.id)}>
                  刷新
                </Button>
              </div>
              <List
                size="small"
                bordered
                loading={entriesLoading}
                dataSource={entries}
                style={{ maxHeight: 480, overflow: 'auto' }}
                renderItem={(entry) => (
                  <List.Item
                    actions={[
                      <Popconfirm
                        key="del"
                        title="删除该词条？"
                        onConfirm={() => handleDeleteEntry(entry)}
                      >
                        <Button type="text" size="small" danger icon={<DeleteOutlined />} />
                      </Popconfirm>,
                    ]}
                  >
                    <span className="text-sm">{entry.word}</span>
                  </List.Item>
                )}
              />
            </div>
          </div>
        )}
      </Drawer>

      {/* Preheat modal */}
      <Modal
        title={
          preheatBook ? (
            <Space>
              <span>预热「{preheatBook.name}」缓存</span>
              <Tooltip title="关闭窗口不会停止预热，可重新打开继续查看">
                <Tag color="blue">后台运行</Tag>
              </Tooltip>
            </Space>
          ) : (
            '预热缓存'
          )
        }
        open={!!preheatBook}
        onCancel={closePreheat}
        footer={
          <Space>
            {isRunning ? (
              <Button
                danger
                icon={<StopOutlined />}
                onClick={stopPreheat}
                disabled={stopDisabled}
              >
                停止预热
              </Button>
            ) : (
              <Button
                type="primary"
                icon={<PlayCircleOutlined />}
                onClick={() => preheatBook && startPreheat(preheatBook)}
                disabled={!!otherScopeJob}
              >
                {job && job.scope === preheatScope ? '重新预热' : '开始预热'}
              </Button>
            )}
            <Button onClick={closePreheat}>关闭</Button>
          </Space>
        }
        width={600}
      >
        {preheatBook && (
          <>
            {otherScopeJob && (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 12, borderRadius: 8 }}
                message={`当前正在预热 ${otherScopeJob.scope_label} (${
                  (otherScopeJob.skipped || 0) +
                  (otherScopeJob.cached || 0) +
                  (otherScopeJob.failed || 0)
                }/${otherScopeJob.total})`}
                action={
                  <Space>
                    <Button size="small" danger onClick={() => cacheJob.stop()}>
                      先停止
                    </Button>
                    <Button size="small" onClick={closePreheat}>
                      关闭
                    </Button>
                  </Space>
                }
              />
            )}
            <Progress
              percent={preheatPercent}
              status={isRunning ? 'active' : undefined}
              strokeColor="var(--apple-blue)"
              trailColor="#E5E5EA"
            />
            <div className="mt-2 text-sm text-[var(--apple-text-secondary)]">
              共 {progress.total} 个 · 跳过 {progress.skipped} · 新缓存{' '}
              {progress.cached} · 失败 {progress.failed}
            </div>
            {job &&
              !isRunning &&
              job.scope === preheatScope &&
              job.finished_at && (
                <div className="mt-2 text-xs text-[var(--apple-text-secondary)]">
                  完成时间：{new Date(job.finished_at * 1000).toLocaleString()}
                </div>
              )}
            {failedWords.length > 0 && (
              <div className="mt-3">
                <Text type="danger" className="mb-1 block text-sm">
                  失败词条 ({failedWords.length})
                </Text>
                <List
                  size="small"
                  bordered
                  dataSource={failedWords.slice(-50)}
                  style={{ maxHeight: 200, overflow: 'auto' }}
                  renderItem={(item) => (
                    <List.Item className="text-sm">
                      <span>{item.phrase}</span>
                      {item.message && (
                        <span className="text-xs text-[var(--apple-text-secondary)]">
                          {item.message}
                        </span>
                      )}
                    </List.Item>
                  )}
                />
              </div>
            )}
            <div className="mt-3 text-xs text-[var(--apple-text-secondary)]">
              提示：关闭窗口不会停止预热，可重新打开继续查看进度。
            </div>
          </>
        )}
      </Modal>
    </div>
  )
}
