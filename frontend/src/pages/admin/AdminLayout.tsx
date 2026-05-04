import { useState } from 'react'
import { Layout, Menu, Button, Space, Modal, Form, Input, message } from 'antd'
import {
  DashboardOutlined,
  ApiOutlined,
  MailOutlined,
  SafetyOutlined,
  KeyOutlined,
  TeamOutlined,
  LogoutOutlined,
  LockOutlined,
  CloudDownloadOutlined,
  ReadOutlined,
  SendOutlined,
  RobotOutlined,
} from '@ant-design/icons'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAdminAuth } from '../../contexts/AdminAuthContext'
import { api } from '../../lib/api'

const { Sider, Header, Content } = Layout

const menuItems = [
  { key: '/admin', icon: <DashboardOutlined />, label: '仪表盘' },
  { key: '/admin/agent', icon: <RobotOutlined />, label: 'Agent 管理' },
  { key: '/admin/llm', icon: <ApiOutlined />, label: 'LLM 模型' },
  { key: '/admin/email', icon: <MailOutlined />, label: '邮件配置' },
  { key: '/admin/marketing', icon: <SendOutlined />, label: '营销邮件' },
  { key: '/admin/captcha', icon: <SafetyOutlined />, label: '验证码' },
  { key: '/admin/word-books', icon: <ReadOutlined />, label: '词书管理' },
  { key: '/admin/cache', icon: <CloudDownloadOutlined />, label: '缓存预热' },
  { key: '/admin/codes', icon: <KeyOutlined />, label: '激活码' },
  { key: '/admin/users', icon: <TeamOutlined />, label: '用户管理' },
]

interface PasswordFormValues {
  old_password: string
  new_password: string
  confirm_password: string
}

export default function AdminLayout() {
  const { admin, logout } = useAdminAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [pwdOpen, setPwdOpen] = useState(false)
  const [pwdLoading, setPwdLoading] = useState(false)
  const [pwdForm] = Form.useForm<PasswordFormValues>()

  const handleLogout = async () => {
    await logout()
    navigate('/admin/login', { replace: true })
  }

  const handleChangePassword = async (values: PasswordFormValues) => {
    setPwdLoading(true)
    try {
      await api.post('/api/admin/change-password', {
        old_password: values.old_password,
        new_password: values.new_password,
      })
      setPwdOpen(false)
      pwdForm.resetFields()
      Modal.info({
        title: '密码已修改',
        content: '管理员密码已更改，请使用新密码重新登录。',
        onOk: async () => {
          await logout()
          navigate('/admin/login', { replace: true })
        },
      })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '修改失败')
    } finally {
      setPwdLoading(false)
    }
  }

  const selectedKey =
    menuItems
      .map((m) => m.key)
      .filter((k) => location.pathname === k || location.pathname.startsWith(k + '/'))
      .sort((a, b) => b.length - a.length)[0] || '/admin'

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider theme="light" breakpoint="lg" collapsedWidth="0">
        <div style={{ height: 56, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 600 }}>
          管理后台
        </div>
        <Menu
          mode="inline"
          selectedKeys={[selectedKey]}
          items={menuItems.map((m) => ({ ...m, onClick: () => navigate(m.key) }))}
        />
      </Sider>
      <Layout>
        <Header style={{ background: '#fff', display: 'flex', justifyContent: 'flex-end', alignItems: 'center', padding: '0 24px' }}>
          <Space>
            <span>{admin?.username ?? ''}</span>
            <Button icon={<LockOutlined />} onClick={() => setPwdOpen(true)}>
              修改密码
            </Button>
            <Button icon={<LogoutOutlined />} onClick={handleLogout}>
              退出
            </Button>
          </Space>
        </Header>
        <Content style={{ padding: 24 }}>
          <Outlet />
        </Content>
      </Layout>

      <Modal
        title="修改管理员密码"
        open={pwdOpen}
        onCancel={() => {
          setPwdOpen(false)
          pwdForm.resetFields()
        }}
        onOk={() => pwdForm.submit()}
        confirmLoading={pwdLoading}
        okText="确认修改"
        destroyOnClose
      >
        <Form
          form={pwdForm}
          layout="vertical"
          onFinish={handleChangePassword}
          preserve={false}
        >
          <Form.Item
            label="原密码"
            name="old_password"
            rules={[{ required: true, message: '请输入原密码' }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            label="新密码"
            name="new_password"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 8, message: '新密码至少 8 位' },
            ]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            label="确认新密码"
            name="confirm_password"
            dependencies={['new_password']}
            rules={[
              { required: true, message: '请再次输入新密码' },
              ({ getFieldValue }) => ({
                validator(_, v) {
                  if (!v || getFieldValue('new_password') === v) return Promise.resolve()
                  return Promise.reject(new Error('两次输入的密码不一致'))
                },
              }),
            ]}
          >
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>
    </Layout>
  )
}
