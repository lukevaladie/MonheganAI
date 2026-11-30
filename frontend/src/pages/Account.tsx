import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { api } from '../lib/api.ts'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'
import { useTitle } from '../lib/useTitle.ts'
import { CreatorLimits } from './CreatorLimits.tsx'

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

  const [newEmail, setNewEmail] = useState('')
  const [emailPassword, setEmailPassword] = useState('')
  function changeEmail(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await api('account/email', 'POST', { current: emailPassword, email: newEmail })
      setEmail(newEmail)
      setNewEmail('')
      setEmailPassword('')
      await session.refresh()
    }, 'New address requested. Verify it below to finish the change.')
  }

  const [closePassword, setClosePassword] = useState('')
  const [closing, setClosing] = useState(false)
  function closeAccount(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await api('account/close', 'POST', { current: closePassword })
      await session.refresh()
      navigate('/')
    }, 'Your account is closed.')
  }

  return (
    <div className="page page--narrow stack stack--loose">
      <header className="stack stack--tight">
        <h1>Account</h1>
        <p className="muted">
          {session.user?.username}{session.user?.email && <> · {session.user.email}</>}
        </p>
      </header>

      <CreatorLimits />

      <section className="section"><h2>Publishing</h2>
        {session.user?.pending_email && <p>Verify {session.user.pending_email} to finish changing your email. Your current address still handles password resets.</p>}
        {session.publisher_verified ? <p>Your publisher email is verified.</p> : <form className="form" onSubmit={verify}>
          {token ? <label><input type="checkbox" required checked={accept} onChange={e => setAccept(e.target.checked)} /> I accept the <Link to="/publisher-terms" target="_blank">publisher terms</Link>.</label> :
            <><label htmlFor="publisher-email">Publisher email</label><input id="publisher-email" type="email" required readOnly={Boolean(session.user?.email)} value={session.user?.pending_email || session.user?.email || email} onChange={e => setEmail(e.target.value)} /></>}
          <button className="button" disabled={busy}>{token ? 'Confirm email and accept terms' : 'Send verification email'}</button>
        </form>}
      </section>
      {error && <p className="notice notice--error" role="alert">{error}</p>}
      <div className="row">
        {session.platform_admin ? <Link className="button" to="/operator">Platform administration</Link> :
          session.user?.is_staff && <a className="button" href="/admin/">Staff moderation</a>}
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

      <section className="section">
        <h2>Change email</h2>
        <p className="muted small">Publishing pauses until you verify the new address. The old address is told about the change.</p>
        <form className="form" onSubmit={changeEmail}>
          <div className="field">
            <label htmlFor="new-email">New email address</label>
            <input id="new-email" type="email" autoComplete="email" required maxLength={254}
              value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="email-password">Confirm with your password</label>
            <input id="email-password" type="password" autoComplete="current-password" required
              value={emailPassword} onChange={(e) => setEmailPassword(e.target.value)} />
          </div>
          <div className="row"><button className="button" disabled={busy}>Change email address</button></div>
        </form>
      </section>

      <section className="section">
        <h2>Close account</h2>
        <p className="muted small">
          Closing removes your email address, password, agent connections, memberships and the saves stored under your
          account. It cannot be undone. Games you own alone must be deleted or given another owner first. Your former
          username stays in the history of games you contributed to.
        </p>
        {closing ? <form className="form" onSubmit={closeAccount}>
          <div className="field">
            <label htmlFor="close-password">Confirm with your password</label>
            <input id="close-password" type="password" autoComplete="current-password" required
              value={closePassword} onChange={(e) => setClosePassword(e.target.value)} />
          </div>
          <div className="row">
            <button className="button button--danger" disabled={busy}>Close my account permanently</button>
            <button type="button" className="button button--quiet" onClick={() => setClosing(false)}>Keep my account</button>
          </div>
        </form> : <div className="row"><button className="button button--quiet" onClick={() => setClosing(true)}>Close my account…</button></div>}
      </section>

      <p className="muted small">
        <Link to="/terms">Terms of use</Link> · <Link to="/publisher-terms">Publisher terms</Link> · <Link to="/privacy">Privacy</Link>
      </p>
    </div>
  )
}
