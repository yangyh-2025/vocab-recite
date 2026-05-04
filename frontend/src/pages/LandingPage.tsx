import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Button } from 'antd'
import {
  ReadOutlined,
  BookOutlined,
  SearchOutlined,
  FileTextOutlined,
  ArrowRightOutlined,
  RobotOutlined,
  BranchesOutlined,
  SyncOutlined,
  ClusterOutlined,
  RocketOutlined,
  CheckCircleOutlined,
  ArrowDownOutlined,
  HourglassOutlined,
  BulbOutlined,
  SoundOutlined,
  PlayCircleOutlined,
  PauseCircleOutlined,
  SafetyOutlined,
  HeartOutlined,
  CompassOutlined,
  ThunderboltOutlined,
  ClockCircleOutlined,
} from '@ant-design/icons'
import { useAuth } from '../contexts/AuthContext'
import LandingNav from '../components/LandingNav'

function useScrollReveal(threshold = 0.12) {
  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('revealed')
          }
        })
      },
      { threshold }
    )
    document.querySelectorAll('.reveal-on-scroll').forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [])
}

const workflow = [
  {
    icon: BookOutlined,
    title: '选择词书',
    desc: '从丰富的词库中选择你的目标',
    color: '#007AFF',
  },
  {
    icon: RobotOutlined,
    title: 'AI 分析',
    desc: '记忆算法 Agent 分析你的遗忘曲线',
    color: '#5856D6',
  },
  {
    icon: FileTextOutlined,
    title: '生成文章',
    desc: '文章生成 Agent 创作专属语境文章',
    color: '#34C759',
  },
  {
    icon: ReadOutlined,
    title: '文中学习',
    desc: '在真实语境中自然理解和记忆单词',
    color: '#FF9500',
  },
  {
    icon: SyncOutlined,
    title: '智能复习',
    desc: '在最佳时间点推送复习内容',
    color: '#00C7BE',
  },
]

const comparisons = [
  { traditional: '孤立背诵单词表', ai: '在文章中自然遇见单词', icon: BookOutlined },
  { traditional: '死记硬背，很快遗忘', ai: '语境记忆，深度绑定', icon: BulbOutlined },
  { traditional: '统一的复习节奏', ai: '个性化遗忘曲线驱动', icon: SyncOutlined },
  { traditional: '查词典只看释义', ai: '搭配、辨析、语域全掌握', icon: SearchOutlined },
]

function AudioDemoPlayer() {
  const audioRef = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [progress, setProgress] = useState(0)
  const [duration, setDuration] = useState(0)
  const [currentTime, setCurrentTime] = useState(0)

  const DEMO_AUDIO_URL = '/demo-article-audio.wav'

  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return
    const onTimeUpdate = () => {
      if (audio.duration && isFinite(audio.duration)) {
        setProgress((audio.currentTime / audio.duration) * 100)
        setCurrentTime(audio.currentTime)
      }
    }
    const onLoaded = () => {
      if (isFinite(audio.duration)) setDuration(audio.duration)
    }
    const onEnded = () => setPlaying(false)
    audio.addEventListener('timeupdate', onTimeUpdate)
    audio.addEventListener('loadedmetadata', onLoaded)
    audio.addEventListener('ended', onEnded)
    return () => {
      audio.removeEventListener('timeupdate', onTimeUpdate)
      audio.removeEventListener('loadedmetadata', onLoaded)
      audio.removeEventListener('ended', onEnded)
    }
  }, [])

  const toggle = () => {
    const audio = audioRef.current
    if (!audio) return
    if (playing) {
      audio.pause()
    } else {
      audio.play().catch(() => setPlaying(false))
    }
    setPlaying(!playing)
  }

  const formatTime = (s: number) => {
    if (!s || !isFinite(s) || isNaN(s)) return '0:00'
    const m = Math.floor(s / 60)
    const sec = Math.floor(s % 60)
    return `${m}:${sec.toString().padStart(2, '0')}`
  }

  return (
    <div className="audio-player mb-5">
      <audio ref={audioRef} src={DEMO_AUDIO_URL} preload="metadata" />
      <button className="audio-player-btn" onClick={toggle} aria-label={playing ? '暂停' : '播放'}>
        {playing ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
      </button>
      <div className="flex-1">
        <div className="flex items-center justify-between mb-1.5">
          <span className="text-sm font-medium text-[var(--apple-text)]">纯正美式发音演示</span>
          <span className="audio-demo-label">
            <SoundOutlined />
            纯正美式发音 · 语速自然 · 可逐句跟读
          </span>
        </div>
        <div className="audio-progress-bar" style={{ height: 4 }}>
          <div className="audio-progress-fill" style={{ width: `${progress}%` }} />
        </div>
        <div className="flex justify-end mt-1">
          <span className="audio-time">{formatTime(currentTime)} / {formatTime(duration)}</span>
        </div>
      </div>
    </div>
  )
}

function WorkflowStep({ step, index, isLast }: { step: typeof workflow[0]; index: number; isLast: boolean }) {
  return (
    <div className="flex flex-col items-center relative">
      <div
        className="flex h-16 w-16 items-center justify-center rounded-2xl mb-3"
        style={{
          background: `${step.color}12`,
          border: `1.5px solid ${step.color}25`,
        }}
      >
        <step.icon style={{ fontSize: 24, color: step.color }} />
      </div>
      <h4 className="text-sm font-semibold text-[var(--apple-text)]">{step.title}</h4>
      <p className="mt-1 text-xs text-[var(--apple-text-secondary)] text-center max-w-[140px]">{step.desc}</p>

      {!isLast && (
        <div className="hidden md:flex absolute left-full top-8 -translate-y-1/2 items-center" style={{ width: 'calc(100% - 4rem)' }}>
          <div className="h-px flex-1" style={{ background: `linear-gradient(90deg, ${step.color}40, ${workflow[index + 1].color}40)` }} />
          <ArrowRightOutlined style={{ fontSize: 12, color: `${step.color}60`, marginLeft: 4 }} />
        </div>
      )}
      {!isLast && (
        <div className="flex md:hidden mt-2 mb-1">
          <ArrowDownOutlined style={{ fontSize: 14, color: `${step.color}50` }} />
        </div>
      )}
    </div>
  )
}

function AgentNetwork() {
  const [logIndex, setLogIndex] = useState(0)

  const logs = [
    'Orchestrator 派发今日任务 → 3个分析Agent并行启动',
    'EventAggregator 完成 · 构建用户画像DNA',
    'PickerReview 完成 · 选出12个待复习词',
    'NewWordPromoter 完成 · 推荐8个新词',
    'ArticleAuthor 创作中 · 生成语境文章...',
    'LintGuard 质检通过 · 单词覆盖率94%',
    'TTSWarmer 合成中 · 生成纯正美式发音...',
    'BudgetGuard 预算提交 · 今日学习包就绪',
    'Scheduler 定时归档 · 等待明日06:30',
  ]

  useEffect(() => {
    const interval = setInterval(() => {
      setLogIndex((prev) => (prev + 1) % logs.length)
    }, 2500)
    return () => clearInterval(interval)
  }, [])

  // 分阶段定义
  const phases = [
    {
      title: '调度层',
      nodes: [
        { name: 'Orchestrator', label: '全局调度 · 并发5', color: '#007AFF', x: 300 },
      ],
    },
    {
      title: '分析层 · 并行处理',
      nodes: [
        { name: 'EventAggregator', label: '学习事件聚合', color: '#5856D6', x: 130 },
        { name: 'PickerReview', label: 'SM-2智能选词', color: '#007AFF', x: 300 },
        { name: 'NewWordPromoter', label: '新词推荐', color: '#FF9500', x: 470 },
      ],
    },
    {
      title: '生产层 · 流水线执行',
      nodes: [
        { name: 'ArticleAuthor', label: 'LLM原创文章', color: '#34C759', x: 130 },
        { name: 'LintGuard', label: '质量检查', color: '#00C7BE', x: 300 },
        { name: 'PersonalityProfiler', label: '个性画像', color: '#AF52DE', x: 470 },
      ],
    },
    {
      title: '交付层 · 品质输出',
      nodes: [
        { name: 'TTSWarmer', label: '纯正美式发音', color: '#FF2D55', x: 130 },
        { name: 'BudgetGuard', label: '预算守卫 · 7次熔断', color: '#FF3B30', x: 300 },
        { name: 'Scheduler', label: '四级时钟调度', color: '#5AC8FA', x: 470 },
      ],
    },
  ]

  const rowYs = [48, 170, 292, 414]
  const nodeH = 60
  const nodeW = 160

  // 构建连线：每个节点连到下一层所有节点（表示协作关系）
  const connections = []
  for (let p = 0; p < phases.length - 1; p++) {
    phases[p].nodes.forEach((fromNode, fi) => {
      phases[p + 1].nodes.forEach((toNode, ti) => {
        connections.push({
          from: { x: fromNode.x, y: rowYs[p] + nodeH / 2 },
          to: { x: toNode.x, y: rowYs[p + 1] - nodeH / 2 },
          color: fromNode.color,
          delay: fi * 0.3 + ti * 0.15,
        })
      })
    })
  }

  return (
    <div className="relative w-full max-w-[620px] mx-auto">
      {/* 背景微妙渐变 */}
      <div
        className="absolute inset-0 rounded-3xl pointer-events-none"
        style={{
          background: 'radial-gradient(ellipse 70% 60% at 50% 40%, rgba(0,122,255,0.03) 0%, transparent 70%)',
        }}
      />

      <svg viewBox="0 0 600 540" className="w-full h-auto relative z-10">
        <defs>
          <filter id="softGlow">
            <feGaussianBlur stdDeviation="2" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* 阶段标题背景条 + 连线 */}
        {phases.map((phase, pi) => (
          <g key={`phase-${pi}`}>
            {/* 阶段分隔虚线（除了第一行） */}
            {pi > 0 && (
              <line
                x1="60"
                y1={rowYs[pi] - 24}
                x2="540"
                y2={rowYs[pi] - 24}
                stroke="rgba(0,122,255,0.08)"
                strokeWidth="1"
                strokeDasharray="6 4"
              />
            )}
            {/* 阶段标题 */}
            <text
              x="300"
              y={rowYs[pi] - 32}
              textAnchor="middle"
              fill="#86868B"
              fontSize="14"
              fontWeight="600"
              letterSpacing="1"
            >
              {phase.title.toUpperCase()}
            </text>
          </g>
        ))}

        {/* 连线 */}
        {connections.map((conn, ci) => {
          const midY = (conn.from.y + conn.to.y) / 2
          // 贝塞尔曲线路径
          const path = `M${conn.from.x},${conn.from.y} C${conn.from.x},${midY} ${conn.to.x},${midY} ${conn.to.x},${conn.to.y}`
          return (
            <g key={`conn-${ci}`}>
              {/* 基线 */}
              <path
                d={path}
                fill="none"
                stroke={`${conn.color}10`}
                strokeWidth="1"
              />
              {/* 流动虚线 */}
              <path
                d={path}
                fill="none"
                stroke={`${conn.color}18`}
                strokeWidth="1.5"
                strokeDasharray="4 4"
                className="flow-line"
                style={{ animationDelay: `${conn.delay}s` }}
              />
              {/* 数据包：单向流动 */}
              <circle r="2.5" fill={conn.color} opacity="0.85">
                <animateMotion
                  dur="2.5s"
                  repeatCount="indefinite"
                  path={path}
                  begin={`${conn.delay}s`}
                />
              </circle>
            </g>
          )
        })}

        {/* 节点 */}
        {phases.map((phase, pi) =>
          phase.nodes.map((node, ni) => {
            const nx = node.x - nodeW / 2
            const ny = rowYs[pi] - nodeH / 2
            const isActive = (logIndex % 4) === pi
            return (
              <g key={`node-${pi}-${ni}`}>
                {/* 节点卡片背景 */}
                <rect
                  x={nx}
                  y={ny}
                  width={nodeW}
                  height={nodeH}
                  rx="10"
                  fill={isActive ? `${node.color}08` : 'var(--apple-card-bg)'}
                  stroke={isActive ? `${node.color}40` : 'var(--apple-border)'}
                  strokeWidth={isActive ? '1.5' : '1'}
                  style={{
                    filter: isActive ? `drop-shadow(0 2px 8px ${node.color}20)` : 'none',
                    transition: 'all 0.5s ease',
                  }}
                />
                {/* 状态指示条（左侧） */}
                <rect
                  x={nx + 1}
                  y={ny + 14}
                  width="3"
                  height="32"
                  rx="1.5"
                  fill={node.color}
                  opacity={isActive ? 1 : 0.5}
                  style={{ transition: 'opacity 0.5s ease' }}
                />
                {/* 彩色小圆点 */}
                <circle
                  cx={nx + 18}
                  cy={ny + 26}
                  r="4"
                  fill={node.color}
                  opacity={isActive ? 1 : 0.6}
                  style={{ transition: 'opacity 0.5s ease' }}
                />
                {/* 名称 */}
                <text
                  x={nx + 30}
                  y={ny + 26}
                  fill="var(--apple-text)"
                  fontSize="15"
                  fontWeight="700"
                >
                  {node.name}
                </text>
                {/* 标签 */}
                <text
                  x={nx + 30}
                  y={ny + 44}
                  fill="#86868B"
                  fontSize="13"
                >
                  {node.label}
                </text>
              </g>
            )
          })
        )}
      </svg>

      {/* 实时日志 */}
      <div
        className="mt-2 mx-auto max-w-sm rounded-xl p-3.5"
        style={{
          background: 'var(--apple-card-bg)',
          border: '1px solid var(--apple-border)',
          boxShadow: 'var(--apple-shadow)',
        }}
      >
        <div className="flex items-center gap-2 mb-2">
          <div className="relative w-2 h-2">
            <div className="absolute inset-0 rounded-full bg-[var(--apple-green)]" />
            <div className="absolute inset-0 rounded-full bg-[var(--apple-green)] animate-ping opacity-60" />
          </div>
          <span className="text-xs font-bold text-[var(--apple-text-secondary)] uppercase tracking-widest">
            实时协同日志
          </span>
        </div>
        <div className="font-mono text-sm text-[var(--apple-text-secondary)] leading-relaxed space-y-1">
          {[
            logs[(logIndex - 2 + logs.length) % logs.length],
            logs[(logIndex - 1 + logs.length) % logs.length],
            logs[logIndex],
          ].map((log, i) => (
            <div key={i} className={i < 2 ? 'opacity-40' : ''}>
              <span className="text-[var(--apple-text-tertiary)] mr-1.5">
                {String(new Date().getHours()).padStart(2,'0')}:{String(new Date().getMinutes()).padStart(2,'0')}:{String(new Date().getSeconds()).padStart(2,'0')}
              </span>
              {log}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}


export default function LandingPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  useScrollReveal()

  useEffect(() => {
    if (user) {
      navigate('/study', { replace: true })
    }
  }, [user, navigate])

  if (user) return null

  return (
    <div className="min-h-screen bg-[var(--apple-bg)]">
      <LandingNav />

      {/* ===== Hero ===== */}
      <section className="relative flex min-h-[92vh] flex-col items-center justify-center overflow-hidden px-4"
        style={{ background: 'linear-gradient(180deg, #F8F6F3 0%, #F0EDE8 30%, #F5F5F7 70%, var(--apple-bg) 100%)' }}
      >
        {/* Blob 装饰 */}
        <div className="pointer-events-none absolute inset-0 overflow-hidden">
          <div className="blob-1 absolute -left-20 -top-20 h-[500px] w-[500px] opacity-40 blur-[100px]"
            style={{ background: 'linear-gradient(135deg, rgba(0,122,255,0.15), rgba(88,86,214,0.08))' }}
          />
          <div className="blob-2 absolute -right-32 top-1/3 h-[400px] w-[400px] opacity-30 blur-[90px]"
            style={{ background: 'linear-gradient(135deg, rgba(52,199,89,0.12), rgba(0,199,190,0.08))' }}
          />
          <div className="blob-3 absolute bottom-20 left-1/3 h-[350px] w-[350px] opacity-25 blur-[80px]"
            style={{ background: 'linear-gradient(135deg, rgba(255,149,0,0.1), rgba(175,82,222,0.06))' }}
          />
        </div>

        {/* 文字装饰背景 */}
        <div className="pointer-events-none absolute inset-0 overflow-hidden select-none">
          <span className="text-drift absolute left-[5%] top-[15%] text-[120px] font-bold leading-none tracking-tighter text-[var(--apple-text)]"
            style={{ opacity: 0.025 }}>
            CONTEXT
          </span>
          <span className="text-drift-reverse absolute right-[8%] top-[25%] text-[100px] font-bold leading-none tracking-tighter text-[var(--apple-text)]"
            style={{ opacity: 0.02 }}>
            WORDS
          </span>
          <span className="text-drift absolute left-[15%] bottom-[20%] text-[90px] font-bold leading-none tracking-tighter text-[var(--apple-text)]"
            style={{ opacity: 0.02 }}>
            ARTICLE
          </span>
          <span className="text-drift-reverse absolute right-[12%] bottom-[30%] text-[80px] font-bold leading-none tracking-tighter text-[var(--apple-text)]"
            style={{ opacity: 0.015 }}>
            READ
          </span>
        </div>

        <div className="relative z-10 max-w-4xl text-center page-fade-in">
          {/* 标签 */}
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-[var(--apple-border)] bg-[var(--apple-card-bg)]/80 px-4 py-2 text-sm font-medium text-[var(--apple-text-secondary)] backdrop-blur-sm">
            <ClusterOutlined />
            10+ AI 智能体集群 · 语境化学习
          </div>

          <h1 className="text-4xl font-bold tracking-tight text-[var(--apple-text)] sm:text-5xl md:text-6xl lg:text-[68px] leading-[1.1]">
            在文章中
            <br />
            <span className="text-[var(--apple-blue)]">自然记住</span>
            每一个单词
          </h1>

          <p className="mx-auto mt-6 max-w-2xl text-base text-[var(--apple-text-secondary)] sm:text-lg md:text-xl leading-relaxed">
            不是死记硬背，而是让 AI 为你写一篇文章——
            <br className="hidden sm:block" />
            你正在学习的单词，会恰到好处地出现在故事里。
          </p>

          <div className="mt-10 flex flex-col items-center gap-4 sm:flex-row sm:justify-center">
            <Link to="/register">
              <Button
                type="primary"
                size="large"
                className="!h-14 rounded-2xl px-10 text-base font-semibold"
                style={{
                  background: 'linear-gradient(135deg, #007AFF 0%, #0051D5 100%)',
                  border: 'none',
                  boxShadow: '0 4px 20px rgba(0, 122, 255, 0.25)',
                }}
              >
                <RocketOutlined className="mr-2" />
                免费开始体验
              </Button>
            </Link>
            <Link
              to="/login"
              className="flex items-center gap-1 text-sm font-medium text-[var(--apple-text-secondary)] transition-colors hover:text-[var(--apple-blue)]"
            >
              已有账号？立即登录
              <ArrowRightOutlined style={{ fontSize: 12 }} />
            </Link>
          </div>
        </div>

        {/* 底部渐变过渡 */}
        <div className="absolute bottom-0 left-0 right-0 h-32"
          style={{ background: 'linear-gradient(to top, var(--apple-bg), transparent)' }}
        />
      </section>

      {/* ===== 学习流程 ===== */}
      <section className="px-4 py-24 md:px-6 md:py-32">
        <div className="mx-auto max-w-6xl">
          <div className="mb-16 text-center reveal-on-scroll">
            <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-[rgba(0,122,255,0.08)] px-4 py-1.5 text-xs font-semibold text-[var(--apple-blue)]">
              <BranchesOutlined />
              学习流程
            </div>
            <h2 className="text-3xl font-bold text-[var(--apple-text)] sm:text-4xl md:text-5xl">
              从单词到文章，<span className="text-[var(--apple-blue)]">一气呵成</span>
            </h2>
            <p className="mx-auto mt-4 max-w-2xl text-[var(--apple-text-secondary)]">
              10+ AI Agent 串联起完整的学习闭环，你只需要专注阅读
            </p>
          </div>

          <div className="reveal-on-scroll flex flex-col items-center md:flex-row md:justify-between md:gap-4">
            {workflow.map((step, i) => (
              <WorkflowStep key={step.title} step={step} index={i} isLast={i === workflow.length - 1} />
            ))}
          </div>
        </div>
      </section>

      {/* ===== 文中背单词核心展示 ===== */}
      <section className="px-4 pb-20 md:px-6 md:pb-28">
        <div className="mx-auto max-w-6xl">
          <div className="mb-12 text-center reveal-on-scroll">
            <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-[rgba(0,122,255,0.08)] px-4 py-1.5 text-xs font-semibold text-[var(--apple-blue)]">
              <BookOutlined />
              核心差异化
            </div>
            <h2 className="text-3xl font-bold text-[var(--apple-text)] sm:text-4xl md:text-5xl">
              为什么「<span className="text-[var(--apple-blue)]">文中背单词</span>」更有效？
            </h2>
          </div>

          {/* 对比区 */}
          <div className="reveal-on-scroll mb-16 grid gap-4 md:grid-cols-2">
            {/* 传统方式 */}
            <div className="rounded-3xl bg-[var(--apple-card-bg)] p-8" style={{ boxShadow: 'var(--apple-shadow-md)' }}>
              <div className="mb-6 flex items-center gap-2 text-[var(--apple-text-tertiary)]">
                <HourglassOutlined />
                <span className="text-sm font-semibold uppercase tracking-wider">传统背单词</span>
              </div>
              <div className="space-y-4">
                {comparisons.map((item) => (
                  <div key={item.traditional} className="flex items-start gap-3">
                    <span className="mt-0.5 text-[var(--apple-text-tertiary)]">—</span>
                    <span className="text-[var(--apple-text-secondary)]">{item.traditional}</span>
                  </div>
                ))}
              </div>
            </div>

            {/* AI 方式 */}
            <div className="rounded-3xl p-8" style={{
              background: 'linear-gradient(135deg, rgba(0,122,255,0.06) 0%, rgba(52,199,89,0.04) 100%)',
              boxShadow: '0 4px 24px rgba(0, 122, 255, 0.08)',
              border: '1px solid rgba(0, 122, 255, 0.12)',
            }}>
              <div className="mb-6 flex items-center gap-2 text-[var(--apple-blue)]">
                <RobotOutlined />
                <span className="text-sm font-semibold uppercase tracking-wider">文中背单词</span>
              </div>
              <div className="space-y-4">
                {comparisons.map((item) => (
                  <div key={item.ai} className="flex items-start gap-3">
                    <CheckCircleOutlined className="mt-0.5 shrink-0" style={{ color: 'var(--apple-green)' }} />
                    <span className="font-medium text-[var(--apple-text)]">{item.ai}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* 示例文章展示 */}
          <div className="reveal-on-scroll rounded-3xl bg-[var(--apple-card-bg)] p-6 sm:p-10" style={{ boxShadow: 'var(--apple-shadow-lg)' }}>
            <div className="mb-6 flex items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-[var(--apple-text)]">AI 生成的专属文章示例</h3>
                <p className="mt-1 text-sm text-[var(--apple-text-secondary)]">基于你的词库，每天一篇，单词自然嵌入语境</p>
              </div>
              <div className="hidden sm:flex items-center gap-2 rounded-full bg-[rgba(0,122,255,0.08)] px-3 py-1 text-xs font-medium text-[var(--apple-blue)]">
                <FileTextOutlined />
                今日文章
              </div>
            </div>

            <AudioDemoPlayer />

            <div className="rounded-2xl bg-[var(--apple-bg)] p-5 sm:p-7 text-[15px] leading-[1.8] text-[var(--apple-text)]">
              <p>
                The old librarian had a peculiar <span className="highlight-word">habit</span> of arranging books not by subject, but by the <span className="highlight-word">emotions</span> they evoked. Visitors often felt <span className="highlight-word">perplexed</span> at first, yet gradually discovered an <span className="highlight-word">uncanny</span> connection between their moods and the volumes they were drawn to.
              </p>
              <p className="mt-3">
                One rainy afternoon, a young writer <span className="highlight-word">stumbled upon</span> a corner labeled "Restless Curiosity." There, between weathered covers, she found the very story that would <span className="highlight-word">transform</span> her career. The <span className="highlight-word">serendipity</span> of the moment was not lost on her.
              </p>
              <p className="mt-3">
                As she <span className="highlight-word">delved</span> deeper into the pages, she realized that the protagonist shared her own <span className="highlight-word">propensity</span> for wandering through forgotten alleys and talking to strangers. The author's <span className="highlight-word">prose</span> was elegant yet unpretentious, each sentence <span className="highlight-word">meticulously</span> crafted to carry both meaning and melody.
              </p>
              <p className="mt-3">
                Hours passed like minutes. The rain <span className="highlight-word">subsided</span>, but she barely noticed. When she finally looked up, the library was bathed in the golden light of late afternoon, and she knew—with a <span className="highlight-word">profound</span> certainty—that her own writing would never be the same. Some encounters change everything.
              </p>
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              {['habit', 'emotions', 'perplexed', 'uncanny', 'stumbled upon', 'transform', 'serendipity', 'delved', 'propensity', 'prose', 'meticulously', 'subsided', 'profound'].map((word) => (
                <span key={word} className="rounded-lg bg-[rgba(0,122,255,0.08)] px-2.5 py-1 text-xs font-medium text-[var(--apple-blue)]">
                  {word}
                </span>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* ===== Agent 集群 ===== */}
      <section className="px-4 pb-20 md:px-6 md:pb-28 overflow-hidden">
        <div className="mx-auto max-w-6xl">
          <div className="mb-10 text-center reveal-on-scroll">
            <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-[rgba(0,122,255,0.08)] px-4 py-1.5 text-xs font-semibold text-[var(--apple-blue)]">
              <ClusterOutlined />
              技术架构
            </div>
            <h2 className="text-3xl font-bold text-[var(--apple-text)] sm:text-4xl md:text-5xl">
              <span className="gradient-text">Agent 集群</span> · 实时协同引擎
            </h2>
            <p className="mx-auto mt-3 max-w-2xl text-[var(--apple-text-secondary)]">
              10+ 智能体 · 三级优先级队列 · 全流程自动化 · 永不宕机
            </p>
          </div>

          <div className="reveal-on-scroll flex flex-col items-center">
            <AgentNetwork />
          </div>
        </div>
      </section>


      {/* ===== Agent 为用户带来的好处 ===== */}
      <section className="px-4 py-24 md:px-6 md:py-32">
        <div className="mx-auto max-w-6xl">
          {/* 标题区 */}
          <div className="mb-16 text-center reveal-on-scroll">
            <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-[rgba(0,122,255,0.08)] px-4 py-1.5 text-xs font-semibold text-[var(--apple-blue)]">
              <BulbOutlined />
              核心优势
            </div>
            <h2 className="text-3xl font-bold text-[var(--apple-text)] sm:text-4xl md:text-5xl">
              AI Agent 不只是辅助
              <br />
              而是<span className="text-[var(--apple-blue)]">重新定义背单词</span>
            </h2>
          </div>

          {/* 3 张大场景卡片 */}
          <div className="grid gap-6 lg:grid-cols-3">
            {/* 卡片 1：语境记忆 */}
            <div
              className="reveal-on-scroll group relative overflow-hidden rounded-3xl border border-[var(--apple-border)] bg-[var(--apple-card-bg)] p-8 transition-all duration-500 hover:-translate-y-2 hover:shadow-xl"
              style={{ boxShadow: 'var(--apple-shadow)' }}
            >
              {/* 顶部光条 */}
              <div className="absolute left-0 top-0 h-[2px] w-full scale-x-0 bg-gradient-to-r from-transparent via-[var(--apple-blue)] to-transparent transition-transform duration-500 group-hover:scale-x-100" />

              <div className="mb-6 inline-flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-[#007AFF] to-[#5856D6] text-2xl text-white shadow-lg shadow-blue-500/20">
                <FileTextOutlined />
              </div>

              <h3 className="mb-3 text-2xl font-bold text-[var(--apple-text)]">
                为你写一篇文章
              </h3>

              <p className="mb-6 text-[15px] leading-relaxed text-[var(--apple-text-secondary)]">
                不是随机抽词表，而是 AI 根据你的词汇边界，实时编写一篇专属于你的文章——目标单词全部自然融入语境，像读故事一样记住它们。
              </p>

              <div className="flex flex-wrap gap-2">
                <span className="rounded-full bg-[rgba(0,122,255,0.08)] px-3 py-1 text-xs font-medium text-[var(--apple-blue)]">
                  ArticleAuthor
                </span>
                <span className="rounded-full bg-[rgba(88,86,214,0.08)] px-3 py-1 text-xs font-medium text-[#5856D6]">
                  LintGuard
                </span>
              </div>
            </div>

            {/* 卡片 2：精准复习 */}
            <div
              className="reveal-on-scroll group relative overflow-hidden rounded-3xl border border-[var(--apple-border)] bg-[var(--apple-card-bg)] p-8 transition-all duration-500 hover:-translate-y-2 hover:shadow-xl"
              style={{ boxShadow: 'var(--apple-shadow)' }}
            >
              <div className="absolute left-0 top-0 h-[2px] w-full scale-x-0 bg-gradient-to-r from-transparent via-[#AF52DE] to-transparent transition-transform duration-500 group-hover:scale-x-100" />

              <div className="mb-6 inline-flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-[#AF52DE] to-[#FF2D55] text-2xl text-white shadow-lg shadow-purple-500/20">
                <SyncOutlined />
              </div>

              <h3 className="mb-3 text-2xl font-bold text-[var(--apple-text)]">
                在遗忘临界点复习
              </h3>

              <p className="mb-6 text-[15px] leading-relaxed text-[var(--apple-text-secondary)]">
                不是盲目刷题，而是 SM-2 算法追踪每一个单词的记忆曲线——快要忘记时精准出现，已掌握的不再打扰，每一分钟都花在刀刃上。
              </p>

              <div className="flex flex-wrap gap-2">
                <span className="rounded-full bg-[rgba(175,82,222,0.08)] px-3 py-1 text-xs font-medium text-[#AF52DE]">
                  EventAggregator
                </span>
                <span className="rounded-full bg-[rgba(255,45,85,0.08)] px-3 py-1 text-xs font-medium text-[#FF2D55]">
                  PickerReview
                </span>
              </div>
            </div>

            {/* 卡片 3：纯正发音 */}
            <div
              className="reveal-on-scroll group relative overflow-hidden rounded-3xl border border-[var(--apple-border)] bg-[var(--apple-card-bg)] p-8 transition-all duration-500 hover:-translate-y-2 hover:shadow-xl"
              style={{ boxShadow: 'var(--apple-shadow)' }}
            >
              <div className="absolute left-0 top-0 h-[2px] w-full scale-x-0 bg-gradient-to-r from-transparent via-[#00C7BE] to-transparent transition-transform duration-500 group-hover:scale-x-100" />

              <div className="mb-6 inline-flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-[#00C7BE] to-[#34C759] text-2xl text-white shadow-lg shadow-teal-500/20">
                <SoundOutlined />
              </div>

              <h3 className="mb-3 text-2xl font-bold text-[var(--apple-text)]">
                纯正发音逐句跟读
              </h3>

              <p className="mb-6 text-[15px] leading-relaxed text-[var(--apple-text-secondary)]">
                不是只看文字，每篇文章都配有纯正美式发音 AI 朗读——支持逐句播放、反复跟读，听力与口语同步提升。
              </p>

              <div className="flex flex-wrap gap-2">
                <span className="rounded-full bg-[rgba(0,199,190,0.08)] px-3 py-1 text-xs font-medium text-[#00C7BE]">
                  TTSWarmer
                </span>
                <span className="rounded-full bg-[rgba(52,199,89,0.08)] px-3 py-1 text-xs font-medium text-[#34C759]">
                  mimo-v2.5-tts
                </span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ===== CTA ===== */}
      <section className="px-4 pb-20 md:px-6 md:pb-28">
        <div className="mx-auto max-w-6xl">
          <div
            className="reveal-on-scroll relative overflow-hidden rounded-3xl px-6 py-16 text-center md:py-24"
            style={{
              background: 'linear-gradient(135deg, #0f172a 0%, #1e1b4b 40%, #312e81 70%, #1e1b4b 100%)',
            }}
          >
            {/* 背景装饰 - 网格点阵 */}
            <div className="pointer-events-none absolute inset-0 opacity-20"
              style={{
                backgroundImage: 'radial-gradient(circle at 1px 1px, rgba(255,255,255,0.15) 1px, transparent 0)',
                backgroundSize: '32px 32px',
              }}
            />

            {/* 光晕装饰 */}
            <div className="pointer-events-none absolute inset-0 overflow-hidden">
              <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[500px] h-[500px] rounded-full opacity-20 blur-[100px]"
                style={{ background: 'radial-gradient(circle, rgba(99,102,241,0.4), transparent 70%)' }}
              />
              <div className="absolute top-0 right-1/4 w-[300px] h-[300px] rounded-full opacity-15 blur-[80px]"
                style={{ background: 'radial-gradient(circle, rgba(0,122,255,0.3), transparent 70%)' }}
              />
            </div>

            <div className="relative z-10">
              <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white/70 backdrop-blur-sm">
                <ClusterOutlined />
                10+ AI Agent 正在等待为你服务
              </div>

              <h2 className="text-3xl font-bold text-white sm:text-4xl md:text-5xl">
                开始你的
                <br />
                <span className="bg-gradient-to-r from-[#60a5fa] to-[#a78bfa] bg-clip-text text-transparent">语境化学习</span>之旅
              </h2>

              <p className="mx-auto mt-4 max-w-md text-base text-white/60">
                体验 10+ AI 智能体集群驱动的全新学习方式，让背单词成为一种享受
              </p>

              <div className="mt-8 flex flex-col items-center gap-4 sm:flex-row sm:justify-center">
                <Link to="/register">
                  <Button
                    size="large"
                    className="!h-14 rounded-2xl px-10 text-base font-semibold"
                    style={{
                      background: 'linear-gradient(135deg, #3b82f6 0%, #6366f1 100%)',
                      color: '#fff',
                      border: 'none',
                      boxShadow: '0 4px 24px rgba(99, 102, 241, 0.4)',
                    }}
                  >
                    <RocketOutlined className="mr-2" />
                    立即免费注册
                  </Button>
                </Link>
              </div>

              <p className="mt-4 text-xs text-white/40">
                无需信用卡 · 免费体验全部 AI 功能
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* ===== Footer ===== */}
      <footer className="border-t border-[var(--apple-border)] px-4 py-8 md:px-6">
        <div className="mx-auto max-w-6xl">
          <div className="flex flex-col items-center gap-4 text-center sm:flex-row sm:justify-between">
            <div className="flex items-center gap-2">
              <img src="/logo.png" alt="" className="h-5 w-auto opacity-60" />
              <span className="text-sm text-[var(--apple-text-tertiary)]">
                文中背单词
              </span>
            </div>
            <div className="flex items-center gap-4 text-xs text-[var(--apple-text-tertiary)]">
              <Link to="/terms" className="hover:text-[var(--apple-text-secondary)] transition-colors">
                用户协议
              </Link>
              <span className="text-[var(--apple-border)]">|</span>
              <Link to="/privacy" className="hover:text-[var(--apple-text-secondary)] transition-colors">
                隐私政策
              </Link>
            </div>
            <p className="text-xs text-[var(--apple-text-tertiary)]">
              © 2025 文中背单词
            </p>
          </div>
        </div>
      </footer>
    </div>
  )
}
