import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { api } from '../lib/api.ts'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'
import { useTitle } from '../lib/useTitle.ts'

export function Account() {
  const session = useSession()
  const navigate = useNavigate()
  useTitle('Account')
  const { busy, error, run } = useAction()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')

  const { hash } = useLocation()
  const token = new URLSearchParams(hash.slice(1)).get('verify')
  const [accept, setAccept] = useState(false)
  const [email, setEmail] = useState(session.user?.email || '')
  function verify(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await api('publisher/verify', 'POST', token ? { token, terms: accept ? '1' : '' } : { email })
      if (token) {
        void navigate('/account', { replace: true })
        await session.refresh()
      }
    }, token ? 'Your publishing account is verified.' : 'Check your inbox for a verification link.')
  }

  async function signOut() {
    await session.signOut()
    navigate('/')
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await api('password', 'POST', { current, new: next })
      setCurrent('')
      setNext('')
    }, 'Password changed.')
  }

  return (
    <div className="page page--narrow stack stack--loose">
      <header className="stack stack--tight">
        <h1>Account</h1>
        <p className="muted">
          {session.user?.username}{session.user?.email && <> · {session.user.email}</>}
        </p>
      </header>

      <section className="section"><h2>Publishing</h2>
        {session.publisher_verified ? <p>Your publisher email is verified.</p> : <form className="form" onSubmit={verify}>
          {token ? <label><input type="checkbox" required checked={accept} onChange={e => setAccept(e.target.checked)} /> I accept the <Link to="/publisher-terms" target="_blank">publisher terms</Link>.</label> :
            <><label htmlFor="publisher-email">Publisher email</label><input id="publisher-email" type="email" required readOnly={Boolean(session.user?.email)} value={email} onChange={e => setEmail(e.target.value)} /></>}
          <button className="button" disabled={busy}>{token ? 'Confirm email and accept terms' : 'Send verification email'}</button>
        </form>}
      </section>
      {error && <p className="notice notice--error" role="alert">{error}</p>}
      <div className="row">
        {session.user?.is_staff && <a className="button" href="/admin/">Platform administration</a>}
        <button className="button button--quiet" onClick={signOut}>
          Sign out
        </button>
      </div>

      <section className="section">
        <h2>Change password</h2>
        <form className="form" onSubmit={submit}>
          <div className="field">
            <label htmlFor="current-password">Current password</label>
            <input
              id="current-password"
              type="password"
              autoComplete="current-password"
              required
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="new-password">New password</label>
            <input
              id="new-password"
              type="password"
              autoComplete="new-password"
              required
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          </div>

          <div className="row">
            <button className="button" disabled={busy}>
              Change password
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
