import { useRef, useState, useEffect, useCallback } from 'react'
import { PauseCircleOutlined, PlayCircleOutlined } from '@ant-design/icons'

interface Props {
  src: string
}

export default function AudioPlayer({ src }: Props) {
  const audioRef = useRef<HTMLAudioElement>(null)
  const progressRef = useRef<HTMLDivElement>(null)
  const [playing, setPlaying] = useState(false)
  const [progress, setProgress] = useState(0)
  const [duration, setDuration] = useState(0)
  const [currentTime, setCurrentTime] = useState(0)

  useEffect(() => {
    const audio = audioRef.current
    if (!audio) return

    setPlaying(false)
    setProgress(0)
    setCurrentTime(0)

    const onTimeUpdate = () => {
      if (audio.duration && isFinite(audio.duration)) {
        setProgress((audio.currentTime / audio.duration) * 100)
        setCurrentTime(audio.currentTime)
      }
    }
    const onLoaded = () => {
      if (isFinite(audio.duration)) {
        setDuration(audio.duration)
      }
    }
    const onDurationChange = () => {
      if (isFinite(audio.duration)) {
        setDuration(audio.duration)
      }
    }
    const onEnded = () => setPlaying(false)

    audio.addEventListener('timeupdate', onTimeUpdate)
    audio.addEventListener('loadedmetadata', onLoaded)
    audio.addEventListener('durationchange', onDurationChange)
    audio.addEventListener('ended', onEnded)
    return () => {
      audio.removeEventListener('timeupdate', onTimeUpdate)
      audio.removeEventListener('loadedmetadata', onLoaded)
      audio.removeEventListener('durationchange', onDurationChange)
      audio.removeEventListener('ended', onEnded)
    }
  }, [src])

  const toggle = useCallback(() => {
    const audio = audioRef.current
    if (!audio) return
    if (playing) {
      audio.pause()
    } else {
      audio.play().catch(() => setPlaying(false))
    }
    setPlaying(!playing)
  }, [playing])

  const handleProgressClick = useCallback((e: React.MouseEvent<HTMLDivElement>) => {
    const bar = progressRef.current
    const audio = audioRef.current
    if (!bar || !audio || !duration) return
    const rect = bar.getBoundingClientRect()
    const percent = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    audio.currentTime = percent * duration
    setProgress(percent * 100)
    setCurrentTime(audio.currentTime)
  }, [duration])

  const formatTime = useCallback((s: number) => {
    if (!s || !isFinite(s) || isNaN(s)) return '0:00'
    const m = Math.floor(s / 60)
    const sec = Math.floor(s % 60)
    return `${m}:${sec.toString().padStart(2, '0')}`
  }, [])

  return (
    <div className="audio-player">
      <audio ref={audioRef} src={src} preload="metadata" />

      <button
        className="audio-player-btn"
        onClick={toggle}
        aria-label={playing ? '暂停' : '播放'}
      >
        {playing ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
      </button>

      <div
        ref={progressRef}
        className="audio-progress-bar"
        onClick={handleProgressClick}
      >
        <div
          className="audio-progress-fill"
          style={{ width: `${progress}%` }}
        />
        <div
          className="audio-progress-thumb"
          style={{ left: `${progress}%` }}
        />
      </div>

      <span className="audio-time">
        {formatTime(currentTime)} / {formatTime(duration)}
      </span>
    </div>
  )
}
