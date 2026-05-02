import { useNavigate } from 'react-router-dom'
import { Card } from 'antd'
import {
  LockOutlined,
  KeyOutlined,
  FileTextOutlined,
  SafetyOutlined,
  DeleteOutlined,
  RightOutlined,
  LeftOutlined,
} from '@ant-design/icons'

interface RowDef {
  key: string
  label: string
  icon: typeof LockOutlined
  path: string
  danger?: boolean
}

const ROWS: RowDef[] = [
  { key: 'change', label: '修改密码', icon: LockOutlined, path: '/profile/security/change-password' },
  { key: 'recover', label: '找回密码', icon: KeyOutlined, path: '/profile/security/recover-password' },
  { key: 'terms', label: '用户协议', icon: FileTextOutlined, path: '/profile/security/terms' },
  { key: 'privacy', label: '隐私政策', icon: SafetyOutlined, path: '/profile/security/privacy' },
  { key: 'delete', label: '注销账户', icon: DeleteOutlined, path: '/profile/security/delete-account', danger: true },
]

export default function SecuritySettings() {
  const navigate = useNavigate()

  return (
    <div className="page-fade-in mx-auto max-w-2xl space-y-4">
      <button
        type="button"
        onClick={() => navigate('/profile')}
        className="flex items-center gap-1 text-sm text-[var(--apple-blue)] hover:opacity-80"
      >
        <LeftOutlined style={{ fontSize: 12 }} />
        <span>返回个人资料</span>
      </button>

      <Card
        title={<span className="text-base font-semibold">隐私与安全</span>}
        style={{ borderRadius: 20 }}
        bodyStyle={{ padding: '8px 16px' }}
      >
        <div className="divide-y divide-[var(--apple-border)]">
          {ROWS.map((row) => {
            const Icon = row.icon
            const color = row.danger ? 'var(--apple-red)' : 'var(--apple-text)'
            return (
              <button
                type="button"
                key={row.key}
                onClick={() => navigate(row.path)}
                className="flex w-full items-center justify-between px-1 py-3 text-left transition-colors hover:bg-[rgba(0,0,0,0.03)]"
              >
                <span className="flex items-center gap-3" style={{ color }}>
                  <Icon style={{ fontSize: 18 }} />
                  <span>{row.label}</span>
                </span>
                <RightOutlined style={{ fontSize: 12, color: 'var(--apple-text-tertiary)' }} />
              </button>
            )
          })}
        </div>
      </Card>
    </div>
  )
}
