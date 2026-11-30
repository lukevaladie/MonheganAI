import { useState } from 'react'
import { useNavigate } from 'react-router'
import { Copyable } from '../../components/Copyable.tsx'
import { api, type Role } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

const roles: Role[] = ['owner', 'editor', 'contributor', 'player']

const can: Record<Role, string> = {
  owner: 'Everything, including publishing and inviting.',
  editor: 'Edits with their own agent. Can accept proposals if you allow it.',
  contributor: 'Edits with their own agent and proposes changes.',
  player: 'Plays. Cannot see the source.',
}

export function People({ page }: { page: GamePage }) {
  const { game, slug, me, busy, change, run } = page
  const navigate = useNavigate()
  const [inviteRole, setInviteRole] = useState<Role>('contributor')

  function leave(userId: number) {
    void run(async () => {
      await api(`projects/${slug}/members/${userId}`, 'DELETE')
      navigate('/games')
    }, 'You left the game.')
  }

  return (
    <>
      <ul className="list">
        {game.members.map((member) => (
          <li key={member.id}>
            <div className="item__main person">
              <span className="avatar">{member.username[0]}</span>
              <span className="item__main">
                <span className="item__title">
                  {member.username}
                  {member.username === me && <span className="muted"> (you)</span>}
                </span>
                {!game.can.manage && <span className="muted small">{can[member.role]}</span>}
              </span>
            </div>
            <div className="item__actions">
              {game.can.manage ? (
                <>
                  {member.role === 'editor' && (
                    <label className="row">
                      <input
                        type="checkbox"
                        checked={member.can_accept_proposals}
                        disabled={busy}
                        onChange={(e) =>
                          change(`members/${member.id}`, 'PATCH', { can_accept_proposals: e.target.checked }, 'Saved.')
                        }
                      />
                      may accept proposals
                    </label>
                  )}
                  <select
                    className="input--small"
                    aria-label={`Role of ${member.username}`}
                    value={member.role}
                    disabled={busy}
                    onChange={(e) => change(`members/${member.id}`, 'PATCH', { role: e.target.value }, 'Role changed.')}
                  >
                    {roles.map((role) => (
                      <option key={role}>{role}</option>
                    ))}
                  </select>
                  {member.username !== me && (
                    <button
                      className="link-button"
                      disabled={busy}
                      onClick={() => change(`members/${member.id}`, 'DELETE', undefined, `Removed ${member.username}.`)}
                    >
                      Remove
                    </button>
                  )}
                </>
              ) : (
                <>
                  <span className="muted">{member.role}</span>
                  {member.username === me && (
                    <button className="link-button" disabled={busy} onClick={() => leave(member.id)}>
                      Leave
                    </button>
                  )}
                </>
              )}
            </div>
          </li>
        ))}
      </ul>

      {game.can.manage && (
        <section className="section">
          <h3>Invite someone</h3>
          <div className="form form--inline">
            <div className="field">
              <label htmlFor="invite-role">They join as</label>
              <select id="invite-role" value={inviteRole} onChange={(e) => setInviteRole(e.target.value as Role)}>
                {roles.map((role) => (
                  <option key={role}>{role}</option>
                ))}
              </select>
            </div>
            <button
              className="button"
              disabled={busy}
              onClick={() => change('invites', 'POST', { role: inviteRole }, 'Invite link made.')}
            >
              Make invite link
            </button>
          </div>
          <p className="muted small">
            {can[inviteRole]} The link works once, for whoever accepts it first.
            {inviteRole !== 'player' && ' Before sending changes, they verify their email and accept the publisher terms in Account.'}
          </p>
          {game.invites?.map((invite) => (
            <div key={invite.code} className="stack stack--tight">
              <span className="small">
                For one {invite.role} ·{' '}
                <button
                  className="link-button"
                  disabled={busy}
                  onClick={() => change(`invites/${invite.code}`, 'DELETE', undefined, 'Invite withdrawn.')}
                >
                  Withdraw
                </button>
              </span>
              <Copyable value={invite.url} />
            </div>
          ))}
        </section>
      )}
    </>
  )
}
