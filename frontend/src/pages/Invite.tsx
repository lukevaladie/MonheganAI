import { useTitle } from '../lib/useTitle.ts'
import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate, useParams } from 'react-router'
import { api } from '../lib/api.ts'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'

interface InviteInfo {
  joined?: string
  game: string
  slug: string
  role: string
  invited_by: string
}

const can: Record<string, string> = {
  owner: 'do everything the other owners can',
  editor: 'edit the game with your own agent and propose changes',
  contributor: 'edit the game with your own agent and propose changes',
  player: 'play it',
}

export function InvitePage() {
  const { code = '' } = useParams()
  const session = useSession()
  const navigate = useNavigate()
  const [invite, setInvite] = useState<InviteInfo | null>(null)
  const [missing, setMissing] = useState('')
  const { busy, error, run } = useAction()

  useTitle(invite?.game)
  useEffect(() => {
    api<InviteInfo>(`invites/${code}`)
      .then(setInvite)
      .catch((problem: Error) => setMissing(problem.message))
  }, [code])

  function accept() {
    void run(async () => {
      const joined = await api<{ slug: string }>(`invites/${code}`, 'POST')
      navigate(`/games/${joined.slug}`)
    })
  }

  if (missing) {
    return (
      <div className="page page--narrow stack">
        <h1>This invite is no longer open</h1>
        <p className="lede">{missing}</p>
      </div>
    )
  }
  if (!invite || !session.ready) return null

  if (invite.joined) return <Navigate to={`/games/${invite.joined}`} replace />

  const here = encodeURIComponent(`/invite/${code}`)
  return (
    <div className="page page--narrow stack">
      <h1>{invite.game}</h1>
      <p className="lede">
        {invite.invited_by} invited you to join as {invite.role === 'owner' || invite.role === 'editor' ? 'an' : 'a'}{' '}
        {invite.role}. You will be able to {can[invite.role]}.
      </p>
      {error && <p className="notice notice--error">{error}</p>}
      {session.user ? (
        <div className="row">
          <button className="button" disabled={busy} onClick={accept}>
            Join {invite.game}
          </button>
        </div>
      ) : (
        <div className="row">
          <Link className="button" to={`/signup?next=${here}`}>
            Make an account to join
          </Link>
          <Link to={`/login?next=${here}`}>I already have one</Link>
        </div>
      )}
    </div>
  )
}
