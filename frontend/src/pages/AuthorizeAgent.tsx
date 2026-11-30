import { useTitle } from '../lib/useTitle.ts'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import { Puff } from '../components/Sprite.tsx'
import { api } from '../lib/api.ts'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'

interface AgentRequest {
  agent: string
  returns_to: string
}

/** Where an agent sends the person to approve it, instead of being given a token. */
export function AuthorizeAgent() {
  const [params] = useSearchParams()
  const key = params.get('request') ?? ''
  const session = useSession()
  const [request, setRequest] = useState<AgentRequest | null>(null)
  const [expired, setExpired] = useState('')
  const { busy, error, run } = useAction()

  useTitle('Approve an agent')
  useEffect(() => {
    api<AgentRequest>(`agent-requests/${key}`)
      .then(setRequest)
      .catch((problem: Error) => setExpired(problem.message))
  }, [key])

  function answer(allow: boolean) {
    void run(async () => {
      const { redirect } = await api<{ redirect: string }>(`agent-requests/${key}`, 'POST', { allow })
      // The server already refuses these. A script address here would run with this page's sign-in.
      const scheme = new URL(redirect).protocol
      if (['javascript:', 'data:', 'vbscript:', 'blob:', 'file:', 'about:'].includes(scheme)) {
        throw new Error('This agent asked to return to an unsafe address. Start again from your agent.')
      }
      window.location.assign(redirect)
    })
  }

  if (expired) {
    return (
      <div className="page page--narrow stack">
        <h1>This request has expired</h1>
        <p className="lede">Start again from your agent.</p>
      </div>
    )
  }
  if (!request) return null

  return (
    <div className="page page--narrow stack">
      <Puff size={64} />
      <h1>Let {request.agent} work on your games?</h1>
      <p className="lede">
        It will be able to do what you can, as <span className="mono">{session.user?.username}</span>: read and edit
        the games you belong to, save checkpoints, and publish the ones you own.
      </p>
      <p className="muted small">
        After you answer, your browser goes back to <span className="mono">{request.returns_to}</span>. You can
        disconnect it at any time under Connect an agent.
      </p>
      {error && <p className="notice notice--error">{error}</p>}
      <div className="row">
        <button className="button" disabled={busy} onClick={() => answer(true)}>
          Allow
        </button>
        <button className="button button--quiet" disabled={busy} onClick={() => answer(false)}>
          Cancel
        </button>
      </div>
    </div>
  )
}
