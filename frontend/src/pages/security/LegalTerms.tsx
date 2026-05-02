import { SecurityPageShell } from './_shared'

// TODO: replace with formal legal text
const TERMS_PLACEHOLDER = `《用户协议》
TODO: 请替换为正式的用户协议文本。
本协议为占位文本，最终版本将由产品和法务团队补充。

1. 用户行为规范
   - 用户应遵守相关法律法规，不得利用本平台从事任何违法或侵犯他人权益的活动。

2. 服务变更和终止
   - 平台保留在合理通知后调整或终止部分服务的权利。

3. 知识产权
   - 平台内的内容、品牌标识与软件代码归本平台或对应权利人所有。

4. 责任限制
   - 在适用法律允许的范围内，平台不对因不可抗力或第三方因素导致的损失承担责任。

5. 协议修改
   - 协议条款可能会更新，更新后的版本将在平台公告，继续使用即表示同意更新内容。`

export default function LegalTerms() {
  return (
    <SecurityPageShell title="用户协议">
      <div className="max-h-[70vh] overflow-y-auto px-1 text-sm leading-relaxed text-[var(--apple-text-secondary)] whitespace-pre-line">
        {TERMS_PLACEHOLDER}
      </div>
    </SecurityPageShell>
  )
}
