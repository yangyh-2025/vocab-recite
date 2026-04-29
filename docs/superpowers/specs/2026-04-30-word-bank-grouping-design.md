# 单词库分组折叠与批量选择设计文档

## 上下文

当前 Home 页使用单一的 Ant Design `Table` 展示所有单词，支持行选择后生成文章。用户希望：
- 按"已生成次数"（`gen_count`）分组展示，0 次组置顶
- 组可折叠/展开
- 支持按组一键批量选择（全选、前 30、前 60）
- 移动端适配优化

## 目标

将单词列表从单一 Table 改造为按 `gen_count` 分组的 Collapse 结构，保留现有生成文章流程，新增批量选择快捷操作，并在移动端提供良好的使用体验。

## 架构

### 数据流

1. 前端请求 `GET /api/words?sort=gen_count`（后端已支持）
2. 前端按 `gen_count` 值分组：`{ 0: [...], 1: [...], 2: [...], ... }`
3. 搜索过滤时：先过滤单词，再重新分组
4. 选择状态：全局 `selectedRowKeys` 数组，跨组保留

### 组件结构

```
Home.tsx
├── 顶部工具栏（导入 / Excel导入 / 生成文章 / 搜索）
├── Collapse（按 gen_count 分组）
│   ├── Panel 0次（默认展开，绿色背景）
│   │   ├── 标题栏：组名 + 数量 + 快捷按钮（全选/前30/前60）
│   │   └── 组内 Table（分页） 或 卡片列表（移动端）
│   ├── Panel 1次（默认折叠）
│   ├── Panel 2次（默认折叠）
│   └── ...
├── WordImportModal
└── ArticleConfigModal
```

## 详细设计

### 分组与排序

- 按 `gen_count` **升序**排列，0 次组自然在最前面
- 0 次组默认**展开**，其他组默认**折叠**
- 0 次组标题栏使用浅绿色背景（`#f6ffed`）作为视觉提示
- 每个 Panel 标题显示：`▼/▶ 生成次数 + 单词数量`

### 快捷批量选择按钮

位于每个 Panel 标题栏右侧：

| 按钮 | 行为 |
|------|------|
| 全选 | 选中该组全部单词的 ID |
| 前30 | 选中该组前 30 个单词的 ID |
| 前60 | 选中该组前 60 个单词的 ID |

**规则：**
- 组内单词数 ≤ 30 时，隐藏"前30"和"前60"按钮
- 组内单词数 ≤ 60 时，隐藏"前60"按钮
- 点击按钮为**追加选择**（不累加去重），不清除其他组的已选状态
- 已选中的单词再次点击快捷按钮无变化（去重后追加）

### 组内分页

- 每组内部使用独立的 `Table` + `Pagination`
- 默认 `pageSize: 20`
- 分页状态按组独立保存（展开/折叠不影响分页状态）

### 搜索过滤

- 搜索输入实时过滤全部单词
- 过滤后重新按 `gen_count` 分组
- 无结果的组不显示 Panel

### 跨组选择状态

- `selectedRowKeys` 仍为全局状态
- 折叠某组后，该组的已选单词仍计入"生成文章"按钮的计数
- 展开某组时，Table 的 `rowSelection` 正确反映已选状态

### 移动端适配（< 768px）

- 检测屏幕宽度，`< 768px` 时使用卡片列表替代 Table
- 卡片内容：复选框 + 单词 + gen_count 标签 + 添加时间 + 删除
- 按钮紧凑化：文字更短，padding 更小
- 面板标题栏允许换行，保持可读性
- 复选框和按钮的点击区域保持 `44x44px` 以上

## 文件变更

| 文件 | 变更类型 | 说明 |
|------|----------|------|
| `frontend/src/pages/Home.tsx` | 修改 | 核心改造：Table → Collapse + 组内 Table/卡片列表 |
| `frontend/src/services/api.ts` | 可能修改 | 搜索参数确认（当前已有 search + sort） |

## 技术实现要点

### 前端分组逻辑

```typescript
// 将单词数组按 gen_count 分组
const grouped = words.reduce((acc, word) => {
  const key = word.gen_count
  if (!acc[key]) acc[key] = []
  acc[key].push(word)
  return acc
}, {} as Record<number, Word[]>)

// 按 gen_count 升序取 key
const groupKeys = Object.keys(grouped)
  .map(Number)
  .sort((a, b) => a - b)
```

### 快捷选择函数

```typescript
const handleBatchSelect = (groupWords: Word[], count: number | 'all') => {
  const ids = (count === 'all' ? groupWords : groupWords.slice(0, count))
    .map(w => w.id)
  setSelectedRowKeys(prev => [...new Set([...prev, ...ids])])
}
```

### 响应式切换

使用 CSS `display` 控制桌面端 Table 和移动端卡片列表的显隐，避免条件渲染导致状态丢失。

```tsx
{/* 桌面端 */}
<div className="hidden md:block">
  <Table ... />
</div>
{/* 移动端 */}
<div className="block md:hidden">
  {/* 卡片列表 */}
</div>
```

## 验证

1. 打开 Home 页，确认单词按生成次数分组，0 次组在最前面且默认展开
2. 点击"全选"按钮，确认该组全部单词被选中，"生成文章"按钮计数正确
3. 点击"前30"按钮，确认只选中该组前 30 个
4. 折叠 0 次组，展开 1 次组，确认选择状态保留
5. 搜索单词，确认过滤后正确重新分组
6. 缩小浏览器到 375px 宽度，确认卡片列表正常显示
7. 选择单词后点击"生成文章"，确认流程正常（向后兼容）
