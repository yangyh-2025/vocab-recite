import { useRef, useState, useEffect } from 'react'
import { Button, Slider } from 'antd'
import { PlayCircleOutlined, PauseCircleOutlined } from '@ant-design/icons'

interface Props {
  src: string
}

export default function AudioPlayer({ src }: Props) {
  const audioRef = useRef<HTMLAudioElement>(null)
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

  const onSliderChange = (value: number) => {
    const audio = audioRef.current
    if (!audio || !duration) return
    audio.currentTime = (value / 100) * duration
    setProgress(value)
    setCurrentTime(audio.currentTime)
  }

  const formatTime = (s: number) => {
    if (!s || !isFinite(s) || isNaN(s)) return '0:00'
    const m = Math.floor(s / 60)
    const sec = Math.floor(s % 60)
    return `${m}:${sec.toString().padStart(2, '0')}`
  }

  return (
    <div className="flex items-center gap-3 bg-gray-50 rounded-lg p-3">
      <audio ref={audioRef} src={src} preload="metadata" />
      <Button
        type="default"
        icon={playing ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
        onClick={toggle}
        size="large"
        className="shrink-0"
      />
      <Slider
        value={progress}
        onChange={onSliderChange}
        className="flex-1 min-w-0"
        tooltip={{ formatter: null }}
      />
      <span className="text-sm text-gray-500 text-right whitespace-nowrap">
        {formatTime(currentTime)} / {formatTime(duration)}
      </span>
    </div>
  )
}
