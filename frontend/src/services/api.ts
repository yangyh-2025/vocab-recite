import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  headers: {
    'Content-Type': 'application/json',
  },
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
    word_count: number
    genre: string
    theme: string
    word_level: string
  }) => api.post('/articles/generate', data),
  list: () => api.get('/articles'),
  get: (id: number) => api.get(`/articles/${id}`),
  getAudio: (id: number) => `/api/articles/${id}/audio`,
}

export const settingsApi = {
  get: () => api.get('/settings'),
  update: (settings: { key: string; value: string }[]) =>
    api.put('/settings', settings),
  getTtsVoices: () => api.get('/settings/tts-voices'),
}

export default api
