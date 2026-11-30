import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api } from './api.ts'

interface SessionData {
  platform_admin?: boolean
  user: { username: string; email: string; pending_email?: string; is_staff: boolean } | null
  /** Whether this person has ever connected an agent, by token or by signing in from one. */
  publisher_verified?: boolean
  has_agent: boolean
  /** The domain games are served from, for showing a game's address before it exists. */
  games_domain: string
  mcp_url: string
  /** Who runs this installation, as its operator configured it. Empty strings until they do. */
  operator?: { name: string; email: string; providers: string; source: string }
}

interface Session extends SessionData {
  /** False until the first answer from the server arrives. */
  ready: boolean
  signIn: (username: string, password: string) => Promise<void>
  signUp: (username: string, email: string, password: string, invite?: string) => Promise<void>
  signOut: () => Promise<void>
  /** Ask the server again, after something that changes the answer (such as making a token). */
  refresh: () => Promise<void>
}

const empty: SessionData = { user: null, has_agent: false, games_domain: '', mcp_url: '' }
const SessionContext = createContext<Session | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [data, setData] = useState<SessionData>(empty)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    api<SessionData>('me')
      .then(setData)
      .catch(() => setData(empty))
      .finally(() => setReady(true))
  }, [])

  const signIn = useCallback(async (username: string, password: string) => {
    setData(await api<SessionData>('login', 'POST', { username, password }))
  }, [])
  const signUp = useCallback(async (username: string, email: string, password: string, invite?: string) => {
    setData(await api<SessionData>('signup', 'POST', { username, email, password, invite }))
  }, [])
  const signOut = useCallback(async () => {
    setData(await api<SessionData>('logout', 'POST'))
  }, [])

  const refresh = useCallback(async () => {
    setData(await api<SessionData>('me'))
  }, [])

  const value = useMemo(
    () => ({ ...data, ready, signIn, signUp, signOut, refresh }),
    [data, ready, signIn, signUp, signOut, refresh],
  )
  return <SessionContext value={value}>{children}</SessionContext>
}

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession needs a SessionProvider above it.')
  return session
}
