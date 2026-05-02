import { lookupApi } from './api'

// Shared module-scoped caches: process-wide, so that switching between
// DictionaryPage and WordDetailCard (study page) reuses prior fetches and we
// don't burn quota on repeated playback. Two parallel maps:
//   blobs    — phrase/text → object URL of fetched audio Blob
//   inflight — phrase/text → in-flight Promise, deduping concurrent calls
//              from React StrictMode double-mounts and back-to-back clicks.
const wordBlobs = new Map<string, string>()
const wordInflight = new Map<string, Promise<string>>()
const textBlobs = new Map<string, string>()
const textInflight = new Map<string, Promise<string>>()

let currentAudio: HTMLAudioElement | null = null

async function getOrFetch(
  key: string,
  blobs: Map<string, string>,
  inflight: Map<string, Promise<string>>,
  fetcher: () => Promise<Blob>,
): Promise<string> {
  const cached = blobs.get(key)
  if (cached) return cached

  const pending = inflight.get(key)
  if (pending) return pending

  const promise = fetcher()
    .then((blob) => {
      const url = URL.createObjectURL(blob)
      blobs.set(key, url)
      return url
    })
    .finally(() => {
      inflight.delete(key)
    })
  inflight.set(key, promise)
  return promise
}

export async function playWordAudio(phrase: string): Promise<void> {
  const trimmed = phrase.trim()
  if (!trimmed) return
  try {
    const url = await getOrFetch(trimmed, wordBlobs, wordInflight, async () => {
      const res = await lookupApi.fetchAudioBlob(trimmed)
      return res.data as Blob
    })
    if (currentAudio) {
      try {
        currentAudio.pause()
      } catch {
        // ignore
      }
    }
    const audio = new Audio(url)
    currentAudio = audio
    await audio.play().catch(() => {
      // autoplay block / pause race — silent
    })
  } catch {
    // 429 surfaces separately on the lookup endpoint; audio failure is silent.
  }
}

export async function playTextAudio(text: string): Promise<void> {
  const trimmed = text.trim()
  if (!trimmed) return
  try {
    const url = await getOrFetch(trimmed, textBlobs, textInflight, async () => {
      const res = await lookupApi.fetchTextAudioBlob(trimmed)
      return res.data as Blob
    })
    const audio = new Audio(url)
    try {
      audio.currentTime = 0
    } catch {
      // some streams disallow seek before metadata is loaded
    }
    await audio.play().catch(() => {
      // autoplay block — silent
    })
  } catch {
    // silent
  }
}
