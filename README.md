# 文中背单词 - AI辅助背单词

通过AI生成包含目标单词的英文文章，配合中文译文和AI语音朗读，帮助高效记忆单词。

## 功能

- **单词库管理**：手动输入或Excel批量导入单词
- **AI文章生成**：选择单词，一键生成包含这些单词的英文文章
- **多维度配置**：支持设置字数、题材、主题、单词水平
- **高亮标注**：文章中目标单词自动高亮显示
- **AI译文**：自动生成中文译文
- **AI语音**：大模型TTS生成英文朗读音频
- **历史记录**：保存过往文章、译文和音频
- **模型配置**：独立配置LLM和TTS模型参数

## 技术栈

- 前端：React 18 + TypeScript + Vite + Ant Design + Tailwind CSS
- 后端：Python + FastAPI + SQLite
- TTS：OpenAI兼容接口的大模型TTS（如MiMo）

## 环境要求

- Python 3.11+
- Node.js 18+

## 快速开始

### 1. 克隆仓库

```bash
git clone <仓库地址>
cd vocab-recite
```

### 2. 配置Python虚拟环境

```bash
# 创建虚拟环境
python -m venv .venv

# Windows - 激活虚拟环境
.venv\Scripts\activate

# macOS/Linux - 激活虚拟环境
source .venv/bin/activate
```

### 3. 安装后端依赖

确保虚拟环境已激活（命令行前缀显示 `.venv`）：

```bash
cd backend
pip install -r requirements.txt
cd ..
```

### 4. 安装前端依赖

```bash
cd frontend
npm install
cd ..
```

### 5. 启动服务

#### 方式一：一键启动（Windows）

```bash
python start.py
```

#### 方式二：分别启动

需要打开两个终端，并确保后端终端已激活虚拟环境。

**终端1 - 后端：**

```bash
# Windows
.venv\Scripts\activate
cd backend
python -m uvicorn main:app --reload --port 8000

# macOS/Linux
source .venv/bin/activate
cd backend
python -m uvicorn main:app --reload --port 8000
```

**终端2 - 前端：**

```bash
cd frontend
npm run dev
```

访问 http://localhost:5173

## 项目结构

```
vocab-recite/    # 项目目录（兼容旧路径名）
├── backend/              # FastAPI后端
│   ├── main.py           # 应用入口
│   ├── database.py       # SQLite数据库
│   ├── models.py         # Pydantic数据模型
│   ├── requirements.txt  # Python依赖
│   ├── routers/          # API路由
│   │   ├── words.py      # 单词管理
│   │   ├── articles.py   # 文章生成/历史
│   │   └── settings.py   # 配置管理
│   └── services/         # 业务服务
│       ├── llm.py        # LLM调用（文章/翻译/加工）
│       └── tts.py        # TTS音频生成
├── frontend/             # React前端
│   ├── package.json      # Node依赖
│   ├── vite.config.ts    # Vite配置
│   └── src/
│       ├── App.tsx
│       ├── pages/        # 页面组件
│       ├── components/   # 公共组件
│       └── services/     # API封装
├── data/                 # SQLite数据库文件（自动创建）
├── .venv/                # Python虚拟环境（需自行创建）
├── .gitignore            # Git忽略规则
├── start.py              # 一键启动脚本
└── README.md
```

## 使用流程

1. 进入**设置**页面，配置LLM API（文章生成 + 翻译 + TTS加工）
2. 可选：配置独立的TTS API（留空则使用LLM的配置）
3. 选择TTS音色（如Chloe、Mia等）
4. 回到**单词库**页面，导入或添加单词
5. 勾选要学习的单词，点击**生成文章**
6. 在弹窗中配置文章参数，点击生成
7. 等待AI依次生成文章、译文、TTS加工文本和音频
8. 在文章阅读页查看高亮原文、译文，播放AI朗读

## 模型配置说明

### LLM配置（必填）

| 字段 | 说明 |
|------|------|
| API Key | 大模型API密钥 |
| Base URL | API基础地址，如 `https://api.openai.com/v1` |
| Model | 模型名称，如 `gpt-4o`、`claude-3-5-sonnet` |

### TTS配置（可选）

| 字段 | 说明 |
|------|------|
| API Key | 留空则使用LLM的API Key |
| Base URL | 留空则使用LLM的Base URL |
| Model | TTS模型，如 `mimo-v2.5-tts` |
| 音色 | Chloe、Mia、Milo、Dean等 |

## 开发

```bash
# 后端开发（需激活虚拟环境）
cd backend
python -m uvicorn main:app --reload

# 前端开发
cd frontend
npm run dev

# 前端构建
cd frontend
npm run build
```

## 常见问题

**Q: 如何批量导入单词？**
A: 在单词库页面点击"导入单词"，支持文本输入（逗号/换行分隔）或上传Excel文件（A列为单词即可）。

**Q: 文章生成失败怎么办？**
A: 检查设置页面的LLM配置是否正确，确保API Key、Base URL、Model名称填写无误。

**Q: TTS音频生成失败怎么办？**
A: 如果TTS配置留空，则使用LLM配置。如需独立TTS服务，请填写对应的API信息。
