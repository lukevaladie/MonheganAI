import { useTitle } from '../lib/useTitle.ts'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'

export function SignIn({ mode }: { mode: 'login' | 'signup' }) {
  const session = useSession()
  const [params] = useSearchParams()
  const { hash } = useLocation()
  const { busy, error, run } = useAction()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [email, setEmail] = useState('')

  // Only follow `next` to a path on this site.
  const wanted = params.get('next') ?? ''
  const next = wanted.startsWith('/') && !wanted.startsWith('//') && !wanted.includes('\\') ? wanted + hash : '/games'

  const invite = /^\/invite\/([A-Za-z0-9_-]+)$/.exec(next)?.[1]
  const signingUp = mode === 'signup'
  useTitle(signingUp ? 'Create an account' : 'Sign in')
  if (session.user && next.startsWith('/play-authorize?')) {
    window.location.replace(next)
    return null
  }
  if (session.user) return <Navigate to={next} replace />
  const other = `${signingUp ? '/login' : '/signup'}${wanted ? `?next=${encodeURIComponent(wanted)}${hash}` : ''}`

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(() => (signingUp ? session.signUp(username, email, password, invite) : session.signIn(username, password)))
  }

  return (
    <div className="page page--narrow stack">
      <h1>{signingUp ? 'Create an account' : 'Sign in'}</h1>
      <form className="form" onSubmit={submit}>
        <div className="field">
          <label htmlFor="username">{signingUp ? 'Username' : 'Email or username'}</label>
          <input
            id="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            maxLength={signingUp ? 30 : 254}
            minLength={signingUp ? 2 : undefined}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
          {signingUp && <span className="field__hint">Your public game credit. Use 2–30 lowercase letters, numbers, hyphens or underscores.</span>}
        </div>
        {signingUp && <div className="field">
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" required maxLength={254}
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>}
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete={signingUp ? 'new-password' : 'current-password'}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        {!signingUp && <Link className="small" to="/forgot-password">Forgot password?</Link>}
        {error && <p role="alert" className="notice notice--error">{error}</p>}
        {signingUp && <p className="muted small">By creating an account you confirm you are 13 or older and accept the <Link to="/terms" target="_blank">terms of use</Link> and <Link to="/privacy" target="_blank">privacy notice</Link>.</p>}
        <div className="row">
          <button className="button" disabled={busy || !session.ready}>
            {signingUp ? 'Create account' : 'Sign in'}
          </button>
          <Link to={other}>{signingUp ? 'I already have an account' : 'Create an account'}</Link>
        </div>
      </form>
    </div>
  )
}
