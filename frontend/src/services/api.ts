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
  lookup: (phrase: string) => api.post('/lookup', { phrase }),
  getAudioUrl: (phrase: string) =>
    `/api/lookup/tts?phrase=${encodeURIComponent(phrase)}`,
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
}

export default api
