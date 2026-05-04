import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  headers: {
    'Content-Type': 'application/json',
  },
})

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('user_token')
  if (token && config.headers) {
    config.headers['Authorization'] = `Bearer ${token}`
  }
  return config
})

export const wordApi = {
  list: (params?: { search?: string; sort?: string }) =>
    api.get('/words', { params }),
  batchAdd: (words: string[]) =>
    api.post('/words/batch', { words }),
  importExcel: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post('/words/import-excel', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  delete: (id: number) => api.delete(`/words/${id}`),
  batchDelete: (ids: number[]) =>
    api.post('/words/batch-delete', { word_ids: ids }),
  getByStatus: (
    status: 'review' | 'new' | 'mastered',
    page = 1,
    size = 30,
  ) =>
    api.get('/words/by-status', {
      params: { status, page, size },
    }),
}

export const articleApi = {
  generate: (data: {
    word_ids: number[]
    word_count?: number
    genre: string
    theme: string
    word_level: string
  }) => api.post('/articles/generate', data),
  list: () => api.get('/articles'),
  get: (id: number) => api.get(`/articles/${id}`),
  delete: (id: number) => api.delete(`/articles/${id}`),
  getAudio: (id: number) => `/api/articles/${id}/audio`,
}

export const lookupApi = {
  lookup: (phrase: string) =>
    api.post<LookupResponseExtras & Record<string, unknown>>('/lookup', {
      phrase,
    }),
  // Deprecated: HTML <audio> elements built from these URLs do NOT carry the
  // axios Authorization header, which makes the request fall into the guest
  // quota path and produces 429s for logged-in users. Prefer fetchAudioBlob /
  // fetchTextAudioBlob below + URL.createObjectURL on the returned Blob.
  getAudioUrl: (phrase: string) =>
    `/api/lookup/tts?phrase=${encodeURIComponent(phrase)}`,
  getTextAudioUrl: (text: string) =>
    `/api/lookup/tts/text?text=${encodeURIComponent(text)}`,
  fetchAudioBlob: (phrase: string) =>
    api.get<Blob>('/lookup/tts', {
      params: { phrase },
      responseType: 'blob',
    }),
  fetchTextAudioBlob: (text: string) =>
    api.get<Blob>('/lookup/tts/text', {
      params: { text },
      responseType: 'blob',
    }),
}

// Extra fields the backend attaches to a /lookup response on top of the
// LookupResult payload. ``in_user_book`` is sent only when the request is
// authenticated; it is ``undefined`` for guests and older backends.
export interface LookupResponseExtras {
  in_user_book?: boolean
}

export const settingsApi = {
  get: () => api.get('/settings'),
  update: (settings: { key: string; value: string }[]) =>
    api.put('/settings', settings),
  getTtsVoices: () => api.get('/settings/tts-voices'),
}

export const cacheApi = {
  batchPreload: (words: string[], signal?: AbortSignal) => {
    return fetch('/api/cache/batch-preload', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ words }),
      signal,
    })
  },
  clear: () => api.delete('/cache'),
}

export const cacheJobsApi = {
  start: (body: {
    scope: 'admin-batch' | 'wordbook'
    words?: string[]
    book_id?: number
  }) => api.post('/admin/cache-jobs/start', body),
  stop: () => api.post('/admin/cache-jobs/stop'),
  current: () => api.get('/admin/cache-jobs/current'),
  streamUrl: '/api/admin/cache-jobs/stream',
}

export const referralApi = {
  getInfo: () => api.get('/referral/info'),
}

export const studyApi = {
  listBooks: () => api.get('/study/books'),
  getPlan: () => api.get('/study/plan'),
  createPlan: (data: { book_id: number; total_days: number; words_per_day: number }) =>
    api.post('/study/plan', data),
  abandonPlan: () => api.delete('/study/plan'),
  getQueue: () => api.get('/study/queue'),
  submitReview: (data: {
    card_id: number
    rating: 0 | 1 | 2
    duration_seconds?: number
  }) => api.post('/study/review', data),
  deleteCard: (cardId: number) => api.delete(`/study/cards/${cardId}`),
  batchMaster: (wordIds: number[]) =>
    api.post('/study/cards/batch-master', { word_ids: wordIds }),
  batchReset: (wordIds: number[]) =>
    api.post('/study/cards/batch-reset', { word_ids: wordIds }),
  getProgress: () => api.get('/study/progress'),
}

export const todayApi = {
  state: () => api.get('/study/today/state'),
  prepare: () => api.post('/study/today/prepare'),
  words: () => api.get('/study/today/words'),
  article: () => api.get('/study/today/article'),
  feedback: (body: { thumb_up: 0 | 1; text?: string }) =>
    api.post('/study/today/feedback', body),
  regenerate: () => api.post('/study/today/regenerate'),
  event: (body: {
    word?: string
    event_type: string
    response_ms?: number
    payload?: unknown
  }) => api.post('/study/event', body),
  audioUrl: () => `/api/study/today/article/audio`,
}

export const adminWordBookApi = {
  list: () => api.get('/admin/word-books'),
  create: (data: {
    name: string
    description?: string
    cover_emoji?: string
    sort_order?: number
  }) => api.post('/admin/word-books', data),
  update: (
    id: number,
    data: Partial<{
      name: string
      description: string
      cover_emoji: string
      sort_order: number
      is_active: boolean
    }>,
  ) => api.patch(`/admin/word-books/${id}`, data),
  delete: (id: number) => api.delete(`/admin/word-books/${id}`),
  listEntries: (bookId: number) => api.get(`/admin/word-books/${bookId}/entries`),
  addEntries: (bookId: number, words: string[]) =>
    api.post(`/admin/word-books/${bookId}/entries`, { words }),
  importExcel: (bookId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post(`/admin/word-books/${bookId}/import-excel`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  deleteEntry: (bookId: number, entryId: number) =>
    api.delete(`/admin/word-books/${bookId}/entries/${entryId}`),
  preheatUrl: (bookId: number) => `/api/admin/word-books/${bookId}/preheat`,
}

export default api
