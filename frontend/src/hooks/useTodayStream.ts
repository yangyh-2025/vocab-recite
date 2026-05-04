import { useCallback, useEffect, useRef, useState } from 'react'
import { todayApi } from '../services/api'

// ===== Types =====

export interface TodayRun {
  id: number
  user_id: number
  plan_date: string
  status:
    | 'queued'
    | 'preparing'
    | 'words_ready'
    | 'article_ready'
    | 'complete'
    | 'failed'
    | 'expired'
  priority?: 'instant' | 'plan_change' | 'cron'
  degraded?: number
  degrade_reason?: string | null
  error?: string | null
  words_completed?: number
  words_total?: number
  article_read?: boolean
}

export interface TodayState {
  run: TodayRun | null
  wordsReady: boolean
  articleReady: boolean
  audioReady: boolean
  status: TodayRun['status'] | 'idle'
  error: string | null
  blocked: boolean
  blockReason: string | null
  loading: boolean
  // Live preview of the article body as it streams from the LLM. Empty until
  // the first ``article_chunk`` arrives; cleared automatically when a fresh
  // run starts or a terminal status is reached. ``streamingActive`` is true
  // between the first chunk and the ``article_ready`` event so the UI can
  // distinguish "still arriving" from "stale buffer".
  streamingContent: string
  streamingActive: boolean
  refresh: () => Promise<void>
}

export interface TodayStreamEvent {
  type:
    | 'words_ready'
    | 'article_ready'
    | 'audio_ready'
    | 'complete'
    | 'failed'
    | 'blocked'
    | 'progress'
    | 'state'
    | 'article_chunk'
  run_id?: number
  user_id?: number
  plan_date?: string
  data?: Record<string, unknown>
}

const STATUS_ORDER: Record<string, number> = {
  queued: 0,
  preparing: 1,
  words_ready: 2,
  article_ready: 3,
  audio_ready: 4,
  complete: 5,
  expired: 90,
  failed: 99,
  blocked: 99,
}

const TERMINAL_STATUSES = new Set(['failed', 'blocked', 'expired'])

interface ApiStateResponse {
  run: TodayRun | null
  words_ready: boolean
  article_ready: boolean
  audio_ready: boolean
  status: TodayRun['status'] | null
  degraded?: number
  error?: string | null
}

// ===== Constants =====

const BACKOFF_MS = [1000, 2000, 5000, 10000, 30000]
const MAX_RETRIES = 5
const STREAM_URL = '/api/study/today/stream'

// ===== Hook =====

export function useTodayStream(): TodayState {
  const [run, setRun] = useState<TodayRun | null>(null)
  const [wordsReady, setWordsReady] = useState(false)
  const [articleReady, setArticleReady] = useState(false)
  const [audioReady, setAudioReady] = useState(false)
  const [status, setStatus] = useState<TodayRun['status'] | 'idle'>('idle')
  const [error, setError] = useState<string | null>(null)
  const [blocked, setBlocked] = useState(false)
  const [blockReason, setBlockReason] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [streamingContent, setStreamingContent] = useState<string>('')
  const [streamingActive, setStreamingActive] = useState(false)

  const esRef = useRef<EventSource | null>(null)
  const retryRef = useRef(0)
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const closedRef = useRef(false)
  const streamingRunIdRef = useRef<number | null>(null)

  const applyStateSnapshot = useCallback((snap: ApiStateResponse) => {
    setRun(snap.run)
    setWordsReady(Boolean(snap.words_ready))
    setArticleReady(Boolean(snap.article_ready))
    setAudioReady(Boolean(snap.audio_ready))
    setStatus(snap.status || (snap.run ? snap.run.status : 'idle'))
    if (snap.error) setError(snap.error)
  }, [])

  // Monotonic status transition: late SSE events (e.g. article_ready arriving
  // after complete) must not clobber a more advanced state. Terminal statuses
  // override unconditionally.
  const advanceStatus = useCallback((next: TodayRun['status']) => {
    setStatus((prev) => {
      if (TERMINAL_STATUSES.has(next)) return next
      const prevRank = prev === 'idle' ? -1 : STATUS_ORDER[prev] ?? -1
      const nextRank = STATUS_ORDER[next] ?? -1
      return nextRank >= prevRank ? next : prev
    })
  }, [])

  const fetchInitial = useCallback(async () => {
    try {
      const res = await todayApi.state()
      applyStateSnapshot(res.data as ApiStateResponse)
    } catch (err) {
      console.error('today/state fetch failed', err)
    } finally {
      setLoading(false)
    }
  }, [applyStateSnapshot])

  const refresh = useCallback(async () => {
    setError(null)
    setBlocked(false)
    setBlockReason(null)
    try {
      await todayApi.prepare()
    } catch (err) {
      console.error('today/prepare failed', err)
    }
    await fetchInitial()
  }, [fetchInitial])

  const handleEvent = useCallback((ev: TodayStreamEvent) => {
    switch (ev.type) {
      case 'state': {
        // Replayed snapshot from ring buffer on (re)connect — keeps refresh
        // from flashing 'idle' when the run is already complete.
        const data = (ev.data && typeof ev.data === 'object'
          ? (ev.data as Record<string, unknown>)
          : {}) as Record<string, unknown>
        const snapStatus =
          typeof data.status === 'string' ? (data.status as TodayRun['status']) : null
        if (snapStatus) advanceStatus(snapStatus)
        const rank = snapStatus ? STATUS_ORDER[snapStatus] ?? -1 : -1
        const wr = Boolean(data.words_ready) || rank >= STATUS_ORDER.words_ready
        const ar = Boolean(data.article_ready) || rank >= STATUS_ORDER.article_ready
        const aur = Boolean(data.audio_ready) || rank >= STATUS_ORDER.audio_ready
        if (wr) setWordsReady(true)
        if (ar) setArticleReady(true)
        if (aur) setAudioReady(true)
        if (typeof ev.run_id === 'number') {
          setRun((prev) => {
            const base: TodayRun = prev ?? {
              id: ev.run_id as number,
              user_id: ev.user_id ?? 0,
              plan_date: ev.plan_date ?? '',
              status: snapStatus ?? 'queued',
            }
            return {
              ...base,
              id: ev.run_id as number,
              user_id: ev.user_id ?? base.user_id,
              plan_date: ev.plan_date ?? base.plan_date,
              status: snapStatus ?? base.status,
              degraded:
                typeof data.degraded === 'number' ? data.degraded : base.degraded,
            }
          })
        }
        break
      }
      case 'article_chunk': {
        const data =
          ev.data && typeof ev.data === 'object'
            ? (ev.data as Record<string, unknown>)
            : {}
        const chunk = typeof data.chunk === 'string' ? data.chunk : ''
        if (!chunk) break
        const incomingRunId = typeof ev.run_id === 'number' ? ev.run_id : null
        if (
          incomingRunId !== null &&
          streamingRunIdRef.current !== null &&
          streamingRunIdRef.current !== incomingRunId
        ) {
          // New run started — drop the prior buffer so the preview tracks
          // the run currently emitting chunks.
          streamingRunIdRef.current = incomingRunId
          setStreamingContent(chunk)
        } else {
          if (incomingRunId !== null) streamingRunIdRef.current = incomingRunId
          setStreamingContent((prev) => prev + chunk)
        }
        setStreamingActive(true)
        break
      }
      case 'words_ready':
        setWordsReady(true)
        advanceStatus('words_ready')
        break
      case 'article_ready':
        setArticleReady(true)
        advanceStatus('article_ready')
        // Article has been persisted — REST will replace the streaming
        // preview shortly. Keep the buffer around for the brief gap so
        // the UI does not flash, but stop the live indicator.
        setStreamingActive(false)
        break
      case 'audio_ready':
        setAudioReady(true)
        break
      case 'complete':
        advanceStatus('complete')
        setWordsReady(true)
        setArticleReady(true)
        setStreamingActive(false)
        if (ev.data && typeof ev.data === 'object') {
          const data = ev.data as Record<string, unknown>
          if (data.audio_ready) setAudioReady(true)
        }
        break
      case 'failed': {
        advanceStatus('failed')
        setStreamingActive(false)
        setStreamingContent('')
        const reason =
          ev.data && typeof ev.data === 'object'
            ? (ev.data as Record<string, unknown>).error
            : null
        setError(typeof reason === 'string' ? reason : '今日学习包生成失败')
        break
      }
      case 'blocked': {
        setBlocked(true)
        setStreamingActive(false)
        setStreamingContent('')
        const reason =
          ev.data && typeof ev.data === 'object'
            ? (ev.data as Record<string, unknown>).reason
            : null
        setBlockReason(typeof reason === 'string' ? reason : '今日额度已用尽')
        break
      }
      case 'progress':
        setRun((prev) => {
          if (!prev || !ev.data) return prev
          const data = ev.data as Record<string, unknown>
          return {
            ...prev,
            words_completed:
              typeof data.words_completed === 'number'
                ? data.words_completed
                : prev.words_completed,
            words_total:
              typeof data.words_total === 'number' ? data.words_total : prev.words_total,
            article_read:
              typeof data.article_read === 'boolean'
                ? data.article_read
                : prev.article_read,
          }
        })
        break
    }
  }, [advanceStatus])

  const cleanup = useCallback(() => {
    if (esRef.current) {
      esRef.current.close()
      esRef.current = null
    }
    if (retryTimerRef.current) {
      clearTimeout(retryTimerRef.current)
      retryTimerRef.current = null
    }
  }, [])

  const connect = useCallback(() => {
    if (closedRef.current) return
    cleanup()

    let es: EventSource
    try {
      es = new EventSource(STREAM_URL, { withCredentials: true })
    } catch (err) {
      console.error('EventSource init failed', err)
      return
    }
    esRef.current = es

    es.onopen = () => {
      retryRef.current = 0
    }

    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as TodayStreamEvent
        handleEvent(parsed)
      } catch {
        // ignore malformed payloads / heartbeats
      }
    }

    es.onerror = () => {
      if (closedRef.current) return
      es.close()
      esRef.current = null
      if (retryRef.current >= MAX_RETRIES) {
        setError('实时连接已断开，请刷新页面重试')
        return
      }
      const delay = BACKOFF_MS[Math.min(retryRef.current, BACKOFF_MS.length - 1)]
      retryRef.current += 1
      retryTimerRef.current = setTimeout(() => {
        // Reconnect path only — pull a fresh /state in case key events were
        // missed while the socket was down (ring buffer covers most, but not
        // all, EventSource gaps).
        void fetchInitial()
        connect()
      }, delay)
    }
  }, [cleanup, handleEvent, fetchInitial])

  useEffect(() => {
    closedRef.current = false
    void fetchInitial().then(() => {
      if (!closedRef.current) connect()
    })
    return () => {
      closedRef.current = true
      cleanup()
    }
  }, [fetchInitial, connect, cleanup])

  return {
    run,
    wordsReady,
    articleReady,
    audioReady,
    status,
    error,
    blocked,
    blockReason,
    loading,
    streamingContent,
    streamingActive,
    refresh,
  }
}
