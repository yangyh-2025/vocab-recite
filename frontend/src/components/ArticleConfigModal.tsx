import { useMemo, useState } from 'react'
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
    } catch {
      message.error('文章生成失败，请检查模型配置')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Modal
      title="生成文章"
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
          style={{ marginBottom: 16 }}
        />
      ) : (
        <Alert
          message={wordCountInfo}
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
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
          <Select options={genres.map((g) => ({ value: g, label: g }))} />
        </Form.Item>
        <Form.Item label="主题" name="theme">
          <Select options={themes.map((t) => ({ value: t, label: t }))} />
        </Form.Item>
        <Form.Item label="单词水平" name="word_level">
          <Select options={levels.map((l) => ({ value: l, label: l }))} />
        </Form.Item>
        <Form.Item>
          <Button type="primary" loading={loading} onClick={handleSubmit} block disabled={tooMany}>
            生成文章
          </Button>
        </Form.Item>
      </Form>
    </Modal>
  )
}
