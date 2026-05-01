import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Modal, Form, Select, Button, message, Alert } from 'antd'
import { articleApi } from '../services/api'

interface Props {
  open: boolean
  selectedWords: number[]
  onClose: () => void
  onSuccess: (articleId: number) => void
}

const genres = ['议论文', '记叙文', '说明文', '散文', '对话']
const themes = ['军事', '科技', '文化', '生活', '校园', '职场', '自然', '历史']
const levels = ['小学', '初中', '高中', '四级', '六级', '考研', '专四', '专八', '雅思', '托福']

function computeWordRange(n: number): [number, number] {
  const target = Math.max(50, n * 8)
  return [Math.round(target * 0.85), Math.round(target * 1.15)]
}

export default function ArticleConfigModal({ open, selectedWords, onClose, onSuccess }: Props) {
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  const wordCountInfo = useMemo(() => {
    const n = selectedWords.length
    const [minW, maxW] = computeWordRange(n)
    return `已选择 ${n} 个词，预计生成 ${minW}-${maxW} 词的文章`
  }, [selectedWords.length])

  const tooMany = selectedWords.length > 30

  const handleSubmit = async () => {
    const values = await form.validateFields()
    if (!selectedWords.length) {
      message.warning('请至少选择一个单词')
      return
    }
    if (tooMany) {
      message.warning('最多只能选择30个词')
      return
    }
    setLoading(true)
    try {
      const res = await articleApi.generate({
        word_ids: selectedWords,
        ...values,
      })
      message.success('文章生成成功')
      form.resetFields()
      onClose()
      onSuccess(res.data.id)
    } catch (err: unknown) {
      const status =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { status?: number } }).response?.status
          : undefined
      if (status === 403) {
        onClose()
        Modal.confirm({
          title: '需要会员',
          content:
            '生成文章功能仅会员可用。当前可前往会员中心领取奖励或开通会员。',
          okText: '前往会员中心',
          cancelText: '取消',
          onOk: () => navigate('/membership'),
        })
      } else {
        console.error('article generate failed', err)
        message.error('文章生成失败，请检查模型配置')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <Modal
      title={<span className="text-lg font-semibold">生成文章</span>}
      open={open}
      onCancel={onClose}
      footer={null}
      style={{ maxWidth: '100vw', top: 20 }}
    >
      {tooMany ? (
        <Alert
          message="最多只能选择30个词"
          description="请减少选中的单词数量后再试。"
          type="warning"
          showIcon
          className="mb-4 rounded-xl"
        />
      ) : (
        <Alert
          message={wordCountInfo}
          type="info"
          showIcon
          className="mb-4 rounded-xl"
        />
      )}
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          genre: '记叙文',
          theme: '生活',
          word_level: '六级',
        }}
      >
        <Form.Item label="题材" name="genre">
          <Select
            options={genres.map((g) => ({ value: g, label: g }))}
            className="rounded-xl"
            size="large"
          />
        </Form.Item>
        <Form.Item label="主题" name="theme">
          <Select
            options={themes.map((t) => ({ value: t, label: t }))}
            className="rounded-xl"
            size="large"
          />
        </Form.Item>
        <Form.Item label="单词水平" name="word_level">
          <Select
            options={levels.map((l) => ({ value: l, label: l }))}
            className="rounded-xl"
            size="large"
          />
        </Form.Item>
        <Form.Item>
          <Button
            type="primary"
            loading={loading}
            onClick={handleSubmit}
            block
            disabled={tooMany}
            className="rounded-xl"
            size="large"
          >
            生成文章
          </Button>
        </Form.Item>
      </Form>
    </Modal>
  )
}
