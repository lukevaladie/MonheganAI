import { useState, type CSSProperties } from 'react'
import { fish, puff } from './sprites.ts'

const fills: Record<string, string> = { '#': 'sprite__ink', o: 'sprite__paper', r: 'sprite__beak', w: 'sprite__outline' }

/**
 * Adds a one-pixel outline around a sprite, so its dark parts stay visible on a dark page.
 * The grid grows by one pixel on every side to make room.
 */
function outlined(rows: string[]): string[] {
  const width = rows[0].length + 2
  const height = rows.length + 2
  const at = (x: number, y: number) => (y < 1 || y > height - 2 || x < 1 || x > width - 2 ? '.' : rows[y - 1][x - 1])
  const filled = (x: number, y: number) => at(x, y) !== '.'
  const result: string[] = []
  for (let y = 0; y < height; y++) {
    let line = ''
    for (let x = 0; x < width; x++) {
      const cell = at(x, y)
      const edge = cell === '.' && (filled(x - 1, y) || filled(x + 1, y) || filled(x, y - 1) || filled(x, y + 1))
      line += edge ? 'w' : cell
    }
    result.push(line)
  }
  return result
}

/** One frame as SVG, with each run of same-coloured pixels along a row drawn as one rect. */
function Frame({ rows, className }: { rows: string[]; className?: string }) {
  const rects = []
  for (let y = 0; y < rows.length; y++) {
    const row = rows[y]
    for (let x = 0; x < row.length; ) {
      const cell = row[x]
      let end = x
      while (end < row.length && row[end] === cell) end++
      if (cell !== '.') {
        rects.push(<rect key={`${x},${y}`} x={x} y={y} width={end - x} height={1} className={fills[cell]} />)
      }
      x = end
    }
  }
  return (
    <svg viewBox={`0 0 ${rows[0].length} ${rows.length}`} shapeRendering="crispEdges" className={className}>
      {rects}
    </svg>
  )
}

interface SpriteProps {
  frames: string[][]
  /** Width, in pixels or as any CSS length. */
  size?: number | string
  /** Swap between the frames, the way a sprite idles. */
  idle?: boolean
  /** Draw a light outline round the sprite. On by default; the page is dark. */
  outline?: boolean
  /** Shown to screen readers; leave out for decoration. */
  label?: string
  className?: string
  style?: CSSProperties
}

export function Sprite({ frames: raw, size = 64, idle = false, outline = true, label, className = '', style }: SpriteProps) {
  const frames = outline ? raw.map(outlined) : raw
  const moving = idle && frames.length > 1
  return (
    <span
      className={`sprite ${moving ? 'sprite--idle' : ''} ${className}`}
      style={{ width: size, ...style }}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <Frame rows={frames[0]} className="sprite__a" />
      {moving && <Frame rows={frames[1]} className="sprite__b" />}
    </span>
  )
}

/** Puff, the mascot. Press it and it hops. */
export function Puff({ size = 64, idle = true, hops = false }: { size?: number | string; idle?: boolean; hops?: boolean }) {
  const [hop, setHop] = useState(0)
  if (!hops) return <Sprite frames={puff} size={size} idle={idle} />
  return (
    <button type="button" className="puff-button" aria-label="Puff the puffin. Press to make it hop." onClick={() => setHop((n) => n + 1)}>
      {/* Remounting on each press restarts the hop. */}
      <Sprite key={hop} frames={puff} size={size} idle={idle} className={hop ? 'sprite--hop' : ''} />
    </button>
  )
}

export function Fish({ size = 20 }: { size?: number | string }) {
  return <Sprite frames={fish} size={size} outline={false} />
}
