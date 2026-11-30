import type { ReactNode } from 'react'
import { Puff } from './Sprite.tsx'

/** What a list shows when it has nothing in it yet. */
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Puff size={40} />
      <p>{children}</p>
    </div>
  )
}
