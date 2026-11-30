import { useEffect, useState } from 'react'
import { Puff } from './Sprite.tsx'

/** Shown while a page's data is on its way. Waits a moment first, so fast loads do not flash. */
export function Loading() {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const timer = window.setTimeout(() => setVisible(true), 250)
    return () => window.clearTimeout(timer)
  }, [])
  if (!visible) return <div className="page" aria-busy="true" />
  return (
    <div className="page loading" aria-busy="true">
      <Puff size={48} />
      <span className="muted">Loading</span>
    </div>
  )
}
