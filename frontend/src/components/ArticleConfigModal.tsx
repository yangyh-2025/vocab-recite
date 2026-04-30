import { useState } from 'react'
import { Modal, Form, Select, Button, message } from 'antd'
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
const wordCounts = [100, 200, 300, 400, 500, 800, 1000]

export default function ArticleConfigModal({ open, selectedWords, onClose, onSuccess }: Props) {
  const [form] = Form.useForm()
  const [loading, setLoading] = useState(false)

  const handleSubmit = async () => {
    const values = await form.validateFields()
    if (!selectedWords.length) {
      message.warning('请至少选择一个单词')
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
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          word_count: 300,
          genre: '记叙文',
          theme: '生活',
          word_level: '六级',
        }}
      >
        <Form.Item label="目标字数" name="word_count">
          <Select options={wordCounts.map((c) => ({ value: c, label: `${c}词` }))} />
        </Form.Item>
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
          <Button type="primary" loading={loading} onClick={handleSubmit} block>
            生成文章
          </Button>
        </Form.Item>
      </Form>
    </Modal>
  )
}
