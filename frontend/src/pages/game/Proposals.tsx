import { useState } from 'react'
import { Changes } from '../../components/Changes.tsx'
import { Empty } from '../../components/Empty.tsx'
import { when } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

export function Proposals({ page }: { page: GamePage }) {
  const { game, slug, me, busy, change } = page
  const [open, setOpen] = useState(0)
  const [reviewed, setReviewed] = useState<Record<number, string>>({})
  const review = (id: number, sha: string) => setReviewed((prev) => ({ ...prev, [id]: sha }))
  const proposals = game.proposals ?? []
  const waiting = proposals.filter((p) => p.status === 'open')
  const settled = proposals.filter((p) => p.status !== 'open')

  return (
    <>
      {waiting.length === 0 ? (
        <Empty>
          No open proposals.{' '}
          {game.can.accept
            ? 'When a contributor offers a change, you can play it here before adding it.'
            : 'Ask your agent to propose your checkpoints when they are ready.'}
        </Empty>
      ) : (
        <ul className="list">
          {waiting.map((proposal) => (
            <li key={proposal.id}>
              <div className="item__main">
                <span className="item__title">{proposal.title}</span>
                {proposal.description && <span>{proposal.description}</span>}
                <span className="muted small">
                  From {proposal.author} · {when(proposal.created_at)}
                </span>
              </div>
              <div className="item__actions">
                <button
                  className="link-button"
                  aria-expanded={open === proposal.id}
                  onClick={() => {
                    if (open !== proposal.id) review(proposal.id, proposal.revision)
                    setOpen(open === proposal.id ? 0 : proposal.id)
                  }}
                >
                  {open === proposal.id ? 'Hide changes' : 'What changed'}
                </button>
                <a onClick={() => review(proposal.id, proposal.revision)} href={page.play(proposal.url)} target="_blank" rel="noreferrer">
                  Play it
                </a>
                {game.can.accept && (game.can.manage || proposal.author !== me) && (
                  <button
                    className="button button--small"
                    disabled={busy || reviewed[proposal.id] !== proposal.revision}
                    onClick={() => change(`proposals/${proposal.id}/accept`, 'POST', { revision: reviewed[proposal.id] }, 'Added to the game.')}
                  >
                    Add to game
                  </button>
                )}
                {(game.can.accept || proposal.author === me) && (
                  <button
                    className="link-button"
                    disabled={busy}
                    onClick={() =>
                      change(`proposals/${proposal.id}/decline`, 'POST', {}, proposal.author === me ? 'Withdrawn.' : 'Declined.')
                    }
                  >
                    {proposal.author === me ? 'Withdraw' : 'Decline'}
                  </button>
                )}
              </div>
              {reviewed[proposal.id] && reviewed[proposal.id] !== proposal.revision && (
                <div className="item__detail">
                  <strong>The contributor updated this proposal.</strong>
                  <Changes key={proposal.revision} slug={slug} query={`proposal=${proposal.id}&revision=${proposal.revision}&since=${reviewed[proposal.id]}`} />
                  <button className="link-button" onClick={() => review(proposal.id, proposal.revision)}>
                    Use this revision for approval
                  </button>
                </div>
              )}
              {open === proposal.id && (
                <div className="item__detail">
                  <Changes key={proposal.revision} slug={slug} query={`proposal=${proposal.id}&revision=${proposal.revision}`} />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {settled.length > 0 && (
        <section className="section">
          <h3>Earlier</h3>
          <ul className="list">
            {settled.map((proposal) => (
              <li key={proposal.id}>
                <div className="item__main">
                  <span className="item__title">{proposal.title}</span>
                  <span className="muted small">
                    From {proposal.author} · {proposal.status}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
