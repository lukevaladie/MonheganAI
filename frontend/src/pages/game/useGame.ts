import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Game } from '../../lib/api.ts'
import { useAction } from '../../lib/useAction.ts'

/** What every part of a game's page is handed. */
export interface GamePage {
  game: Game
  slug: string
  /** The signed-in person's username. */
  me: string
  busy: boolean
  /** Sends a change to this game and shows the game as the server now has it. */
  change: (path: string, method?: string, body?: unknown, done?: string) => Promise<boolean>
  run: (work: () => Promise<unknown>, done?: string) => Promise<boolean>
  reload: () => Promise<void>
  /** A play link that carries who is playing, so saves and rooms know the person. */
  play: (url: string, live?: boolean) => string
}

const REFRESH_MS = 5000

/** Loads a game and keeps it fresh, so work an agent does elsewhere shows up without a reload. */
export function useGame(slug: string) {
  const [game, setGame] = useState<Game | null>(null)
  const [missing, setMissing] = useState('')
  const { busy, error, run } = useAction()
  const busyNow = useRef(false)

  useEffect(() => {
    busyNow.current = busy
  }, [busy])

  const reload = useCallback(async () => {
    setGame(await api<Game>(`projects/${slug}`))
  }, [slug])

  useEffect(() => {
    reload().catch((problem: Error) => setMissing(problem.message))
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible' && !busyNow.current) reload().catch(() => {})
    }, REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [reload])

  const change = useCallback(
    (path: string, method = 'POST', body?: unknown, done?: string) =>
      run(async () => setGame(await api<Game>(`projects/${slug}/${path}`.replace(/\/$/, ''), method, body)), done),
    [run, slug],
  )

  return { game, missing, busy, error, run, change, reload }
}
