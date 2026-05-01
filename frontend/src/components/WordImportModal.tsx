import { useState } from 'react'
import { Modal, Input, Upload, Button, message, Tabs } from 'antd'
import { UploadOutlined } from '@ant-design/icons'
import { wordApi } from '../services/api'

interface Props {
  open: boolean
  onClose: () => void
  onSuccess: () => void
}

export default function WordImportModal({ open, onClose, onSuccess }: Props) {
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(false)

  const handleTextImport = async () => {
    const words = text
      .split(/[\n,，;；]/)
      .map((w) => w.trim())
      .filter((w) => w)
    if (!words.length) {
      message.warning('请输入单词')
      return
    }
    setLoading(true)
    try {
      const res = await wordApi.batchAdd(words)
      message.success(`成功导入 ${res.data.added} 个单词，跳过 ${res.data.skipped} 个重复单词`)
      setText('')
      onSuccess()
      onClose()
    } catch {
      message.error('导入失败')
    } finally {
      setLoading(false)
    }
  }

  const handleFileUpload = async (file: File) => {
    setLoading(true)
    try {
      const res = await wordApi.importExcel(file)
      message.success(`成功导入 ${res.data.added} 个单词，跳过 ${res.data.skipped} 个重复单词`)
      onSuccess()
      onClose()
    } catch {
      message.error('Excel导入失败')
    } finally {
      setLoading(false)
    }
    return false
  }

  return (
    <Modal
      title={<span className="text-lg font-semibold">导入单词</span>}
      open={open}
      onCancel={onClose}
      footer={null}
      style={{ maxWidth: '100vw', top: 20 }}
    >
      <Tabs
        items={[
          {
            key: 'text',
            label: '文本导入',
            children: (
              <div className="space-y-4 pt-2">
                <Input.TextArea
                  rows={8}
                  placeholder="输入单词，用逗号、分号或换行分隔"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  className="rounded-xl"
                />
                <Button
                  type="primary"
                  loading={loading}
                  onClick={handleTextImport}
                  block
                  className="rounded-xl"
                  size="large"
                >
                  导入
                </Button>
              </div>
            ),
          },
          {
            key: 'excel',
            label: 'Excel导入',
            children: (
              <div className="space-y-4 py-6">
                <p className="text-sm text-[var(--apple-text-secondary)]">
                  上传Excel文件，第一列（A列）为单词即可
                </p>
                <Upload beforeUpload={handleFileUpload} accept=".xlsx,.xls" maxCount={1}>
                  <Button
                    icon={<UploadOutlined />}
                    loading={loading}
                    className="rounded-xl"
                    size="large"
                  >
                    选择Excel文件
                  </Button>
                </Upload>
              </div>
            ),
          },
        ]}
      />
    </Modal>
  )
}
