import type { CSSProperties, ReactNode } from 'react'

interface FlipCardProps {
  flipped: boolean
  front: ReactNode
  back: ReactNode
  className?: string
  noTransition?: boolean
}

const containerStyle: CSSProperties = {
  perspective: '1200px',
}

function innerBaseStyle(noTransition?: boolean): CSSProperties {
  return {
    position: 'relative',
    width: '100%',
    height: '100%',
    transformStyle: 'preserve-3d',
    WebkitTransformStyle: 'preserve-3d',
    transition: noTransition ? 'none' : 'transform 0.55s cubic-bezier(0.4, 0, 0.2, 1)',
  }
}

const faceBaseStyle: CSSProperties = {
  position: 'absolute',
  inset: 0,
  backfaceVisibility: 'hidden',
  WebkitBackfaceVisibility: 'hidden',
  overflowY: 'auto',
  borderRadius: 'inherit',
}

export default function FlipCard({ flipped, front, back, className, noTransition }: FlipCardProps) {
  const innerStyle: CSSProperties = {
    ...innerBaseStyle(noTransition),
    transform: flipped ? 'rotateY(180deg)' : 'rotateY(0deg)',
  }

  const backStyle: CSSProperties = {
    ...faceBaseStyle,
    transform: 'rotateY(180deg)',
  }

  return (
    <div className={className} style={containerStyle}>
      <div style={innerStyle}>
        <div style={faceBaseStyle}>{front}</div>
        <div style={backStyle}>{back}</div>
      </div>
    </div>
  )
}
