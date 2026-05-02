import { SecurityPageShell } from './_shared'

// TODO: replace with formal legal text
const PRIVACY_PLACEHOLDER = `《隐私政策》
TODO: 请替换为正式的隐私政策文本。
本政策为占位文本，最终版本将由产品和法务团队补充。

1. 信息收集
   - 我们仅收集为提供学习服务所必需的信息，例如邮箱、手机号、学习记录等。

2. 信息使用
   - 收集的信息仅用于身份验证、个性化推荐与服务改进。

3. 信息共享
   - 除法律要求或获得用户明确授权外，我们不会向第三方分享个人信息。

4. 数据安全
   - 我们采用合理的技术与管理措施保护您的个人信息。

5. 用户权利
   - 您可以随时查询、更正或删除自己的个人信息，或注销账户。`

export default function LegalPrivacy() {
  return (
    <SecurityPageShell title="隐私政策">
      <div className="max-h-[70vh] overflow-y-auto px-1 text-sm leading-relaxed text-[var(--apple-text-secondary)] whitespace-pre-line">
        {PRIVACY_PLACEHOLDER}
      </div>
    </SecurityPageShell>
  )
}
