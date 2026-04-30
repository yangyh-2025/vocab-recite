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
      title="导入单词"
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
              <div className="space-y-4">
                <Input.TextArea
                  rows={8}
                  placeholder="输入单词，用逗号、分号或换行分隔"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                />
                <Button type="primary" loading={loading} onClick={handleTextImport} block>
                  导入
                </Button>
              </div>
            ),
          },
          {
            key: 'excel',
            label: 'Excel导入',
            children: (
              <div className="space-y-4 py-4">
                <p className="text-gray-500">上传Excel文件，第一列（A列）为单词即可</p>
                <Upload beforeUpload={handleFileUpload} accept=".xlsx,.xls" maxCount={1}>
                  <Button icon={<UploadOutlined />} loading={loading}>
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
