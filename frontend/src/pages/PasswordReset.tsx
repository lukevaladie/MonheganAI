import { useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router'
import { api } from '../lib/api.ts'
import { useAction } from '../lib/useAction.ts'
import { useSession } from '../lib/session.tsx'
import { useTitle } from '../lib/useTitle.ts'

export function PasswordReset({ confirm = false }: { confirm?: boolean }) {
  const { hash } = useLocation()
  const [uid, token] = hash.slice(1).split('/')
  const [value, setValue] = useState('')
  const [done, setDone] = useState(false)
  const session = useSession()
  const { busy, error, run } = useAction()
  const title = done ? (confirm ? 'Password changed' : 'Check your email')
    : confirm ? 'Choose a new password' : 'Reset your password'
  useTitle(title)

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      if (confirm) {
        await api('password/reset/confirm', 'POST', { uid, token, password: value })
        await session.refresh()
      } else {
        await api('password/reset', 'POST', { email: value })
      }
      setValue('')
      setDone(true)
    })
  }

  return <div className="page page--narrow stack">
    <h1>{title}</h1>
    {done ? <p role="status">{confirm ? 'Sign in with your new password. Reconnect any coding agents you use.' :
      'If that email belongs to an account, a reset link will arrive shortly. It expires in one hour.'}</p>
      : confirm && (!uid || !token) ? <p>This reset link is incomplete.</p> :
      <form className="form" onSubmit={submit}>
        <div className="field">
          <label htmlFor="reset-input">{confirm ? 'New password' : 'Account email'}</label>
          <input id="reset-input" type={confirm ? 'password' : 'email'} required
            autoComplete={confirm ? 'new-password' : 'email'} minLength={confirm ? 8 : undefined}
            value={value} onChange={(e) => setValue(e.target.value)} />
          {confirm && <span className="field__hint">Use at least 8 characters.</span>}
        </div>
        {error && <p className="notice notice--error" role="alert">{error}</p>}
        <div><button className="button" disabled={busy || !session.ready}>{confirm ? 'Save password' : 'Send reset link'}</button></div>
      </form>}
    <div className="row">
      <Link to="/login">Back to sign in</Link>
      {confirm && !done && <Link to="/forgot-password">Request a fresh link</Link>}
    </div>
  </div>
}
