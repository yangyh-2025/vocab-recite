import { useCallback, useEffect, useRef, useState } from 'react'
import { api, API_BASE } from '../lib/api'

export interface JobSnapshot {
  job_id: string
  scope: string
  scope_label: string
  total: number
  skipped: number
  cached: number
  failed: number
  stopped?: number
  status: 'running' | 'stopping' | 'stopped' | 'completed' | 'error'
  failed_words: { phrase: string; message: string }[]
  started_at: number
  finished_at: number | null
  error: string | null
}

export interface CacheJobProgress {
  total: number
  skipped: number
  cached: number
  failed: number
  processed: number
}

export interface StartBody {
  scope: 'admin-batch' | 'wordbook'
  words?: string[]
  book_id?: number
}

export type StartResult =
  | { ok: true }
  | { ok: false; conflict?: JobSnapshot; error?: string }

const TERMINAL_STATUSES = new Set(['completed', 'stopped', 'error'])
const MAX_RETRIES = 5

const computeProgress = (job: JobSnapshot | null): CacheJobProgress => {
  if (!job) return { total: 0, skipped: 0, cached: 0, failed: 0, processed: 0 }
  const skipped = job.skipped || 0
  const cached = job.cached || 0
  const failed = job.failed || 0
  return {
    total: job.total || 0,
    skipped,
    cached,
    failed,
    processed: skipped + cached + failed,
  }
}

export function useCacheJob(scopeFilter?: string) {
  const [job, setJob] = useState<JobSnapshot | null>(null)
  const [otherScopeJob, setOtherScopeJob] = useState<JobSnapshot | null>(null)
  const [isRunning, setIsRunning] = useState(false)

  const readerRef = useRef<ReadableStreamDefaultReader<Uint8Array> | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const retriesRef = useRef(0)
  const unmountedRef = useRef(false)
  const subscriptionActiveRef = useRef(false)

  const applySnapshot = useCallback(
    (snapshot: JobSnapshot | null) => {
      if (!snapshot) {
        setJob(null)
        setOtherScopeJob(null)
        setIsRunning(false)
        return
      }
      const matchesFilter = !scopeFilter || snapshot.scope === scopeFilter
      if (matchesFilter) {
        setJob(snapshot)
        setOtherScopeJob(null)
        setIsRunning(
          snapshot.status === 'running' || snapshot.status === 'stopping',
        )
      } else {
        // Cross-scope: don't replace local job; expose under otherScopeJob if
        // that job is currently active.
        if (snapshot.status === 'running' || snapshot.status === 'stopping') {
          setOtherScopeJob(snapshot)
        } else {
          setOtherScopeJob(null)
        }
      }
    },
    [scopeFilter],
  )

  const stopSubscription = useCallback(() => {
    subscriptionActiveRef.current = false
    if (readerRef.current) {
      try {
        readerRef.current.cancel()
      } catch {
        // ignore
      }
      readerRef.current = null
    }
    if (abortRef.current) {
      try {
        abortRef.current.abort()
      } catch {
        // ignore
      }
      abortRef.current = null
    }
  }, [])

  const fetchCurrent = useCallback(async (): Promise<JobSnapshot | null> => {
    try {
      const res = await api.get<{ job: JobSnapshot | null; is_last?: boolean }>(
        '/api/admin/cache-jobs/current',
      )
      return res.data?.job ?? null
    } catch (err) {
      console.error('useCacheJob: fetch current failed', err)
      return null
    }
  }, [])

  const refresh = useCallback(async () => {
    const snapshot = await fetchCurrent()
    if (unmountedRef.current) return
    applySnapshot(snapshot)
  }, [applySnapshot, fetchCurrent])

  // Forward declaration for subscribe so applyEvent can trigger reconnects.
  const subscribeRef = useRef<(() => Promise<void>) | null>(null)

  const applyEvent = useCallback(
    (event: Record<string, unknown>) => {
      if (event.type === 'resync') {
        void refresh()
        return
      }
      if (event.done) {
        const summary = (event.summary as Partial<JobSnapshot>) || {}
        setJob((prev) => {
          if (!prev) return prev
          return {
            ...prev,
            ...summary,
            status:
              (event.status as JobSnapshot['status']) || prev.status,
            error: (event.error as string | null) ?? prev.error,
            finished_at: Date.now() / 1000,
          }
        })
        setIsRunning(false)
        subscriptionActiveRef.current = false
        return
      }
      if (event.type === 'status') {
        setJob((prev) => {
          if (!prev) return prev
          const nextStatus = (event.status as JobSnapshot['status']) || prev.status
          return { ...prev, status: nextStatus }
        })
        return
      }
      if (typeof event.phrase === 'string' && typeof event.status === 'string') {
        const phrase = event.phrase as string
        const status = event.status as string
        const messageStr = (event.message as string | undefined) ?? ''
        setJob((prev) => {
          if (!prev) return prev
          const next: JobSnapshot = { ...prev }
          if (status === 'skipped') next.skipped = (prev.skipped || 0) + 1
          else if (status === 'cached') next.cached = (prev.cached || 0) + 1
          else if (status === 'error') {
            next.failed = (prev.failed || 0) + 1
            next.failed_words = [
              ...(prev.failed_words || []),
              { phrase, message: messageStr },
            ]
          } else if (status === 'stopped') {
            next.stopped = (prev.stopped || 0) + 1
          }
          return next
        })
      }
    },
    [refresh],
  )

  const subscribe = useCallback(async () => {
    if (subscriptionActiveRef.current) return
    subscriptionActiveRef.current = true

    const controller = new AbortController()
    abortRef.current = controller
    const token = localStorage.getItem('user_token')
    const headers: Record<string, string> = {}
    if (token) headers['Authorization'] = `Bearer ${token}`

    let response: Response
    try {
      response = await fetch(`${API_BASE}/api/admin/cache-jobs/stream`, {
        method: 'GET',
        headers,
        cache: 'no-store',
        credentials: 'include',
        signal: controller.signal,
      })
    } catch (err) {
      subscriptionActiveRef.current = false
      if (controller.signal.aborted) return
      console.error('useCacheJob: stream connect failed', err)
      return
    }

    if (!response.ok || !response.body) {
      subscriptionActiveRef.current = false
      console.warn('useCacheJob: stream returned', response.status)
      return
    }

    const reader = response.body.getReader()
    readerRef.current = reader
    const decoder = new TextDecoder()
    let buffer = ''

    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''
        for (const line of lines) {
          const trimmed = line.trim()
          if (!trimmed.startsWith('data:')) continue
          const data = trimmed.slice(5).trim()
          if (!data) continue
          try {
            const event = JSON.parse(data)
            applyEvent(event)
          } catch {
            // ignore parse errors
          }
        }
      }
    } catch (err) {
      if (controller.signal.aborted || unmountedRef.current) return
      console.warn('useCacheJob: stream read error', err)
    } finally {
      readerRef.current = null
      const wasActive = subscriptionActiveRef.current
      subscriptionActiveRef.current = false

      if (unmountedRef.current || controller.signal.aborted) return

      // Reconnect once with 1s delay if job still appears running and we
      // haven't exceeded the retry cap.
      if (wasActive && retriesRef.current < MAX_RETRIES) {
        retriesRef.current += 1
        setTimeout(() => {
          if (unmountedRef.current) return
          // Pull fresh state to confirm job is still running before resubscribe.
          void (async () => {
            const snapshot = await fetchCurrent()
            if (unmountedRef.current) return
            applySnapshot(snapshot)
            if (
              snapshot &&
              (snapshot.status === 'running' || snapshot.status === 'stopping') &&
              (!scopeFilter || snapshot.scope === scopeFilter) &&
              subscribeRef.current
            ) {
              await subscribeRef.current()
            }
          })()
        }, 1000)
      }
    }
  }, [applyEvent, applySnapshot, fetchCurrent, scopeFilter])

  useEffect(() => {
    subscribeRef.current = subscribe
  }, [subscribe])

  // Initial load + cleanup.
  useEffect(() => {
    unmountedRef.current = false
    void (async () => {
      const snapshot = await fetchCurrent()
      if (unmountedRef.current) return
      applySnapshot(snapshot)
      if (
        snapshot &&
        (snapshot.status === 'running' || snapshot.status === 'stopping') &&
        (!scopeFilter || snapshot.scope === scopeFilter)
      ) {
        retriesRef.current = 0
        void subscribe()
      }
    })()
    return () => {
      unmountedRef.current = true
      stopSubscription()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeFilter])

  const start = useCallback(
    async (body: StartBody): Promise<StartResult> => {
      try {
        const res = await api.post<{ job: JobSnapshot }>(
          '/api/admin/cache-jobs/start',
          body,
        )
        const snapshot = res.data?.job
        if (snapshot) {
          retriesRef.current = 0
          applySnapshot(snapshot)
          if (
            (snapshot.status === 'running' || snapshot.status === 'stopping') &&
            (!scopeFilter || snapshot.scope === scopeFilter)
          ) {
            void subscribe()
          }
        }
        return { ok: true }
      } catch (err: unknown) {
        const errObj = err as {
          response?: {
            status?: number
            data?: {
              detail?: unknown
              job?: JobSnapshot
            }
          }
          message?: string
        }
        const status = errObj.response?.status
        if (status === 409) {
          // Backend shape: { detail: '已有任务在运行', job: snapshot }
          const conflict =
            errObj.response?.data?.job ||
            (typeof errObj.response?.data?.detail === 'object'
              ? ((errObj.response?.data?.detail as Record<string, unknown>)
                  ?.current_job as JobSnapshot | undefined)
              : undefined)
          if (conflict) {
            applySnapshot(conflict)
          }
          return { ok: false, conflict }
        }
        const detail = errObj.response?.data?.detail
        const errorMsg =
          (typeof detail === 'string' ? detail : undefined) ||
          errObj.message ||
          '启动任务失败'
        return { ok: false, error: errorMsg }
      }
    },
    [applySnapshot, scopeFilter, subscribe],
  )

  const stop = useCallback(async () => {
    try {
      await api.post('/api/admin/cache-jobs/stop')
    } catch (err) {
      console.error('useCacheJob: stop failed', err)
    }
  }, [])

  const progress = computeProgress(job)

  return {
    job,
    otherScopeJob,
    isRunning,
    progress,
    failedWords: job?.failed_words ?? [],
    start,
    stop,
    refresh,
  }
}

// Re-export TERMINAL_STATUSES for any consumer that wants to inspect.
export { TERMINAL_STATUSES }
