import { useState } from 'react'
import { Changes } from '../../components/Changes.tsx'
import { Empty } from '../../components/Empty.tsx'
import { Fish } from '../../components/Sprite.tsx'
import { Link } from 'react-router'
import { ShareGame } from '../../components/ShareGame.tsx'
import { api, type ScanStatus, when } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'
import { SourceHandoff } from './SourceHandoff.tsx'
import { DesktopExport } from './DesktopExport.tsx'

export function History({ page }: { page: GamePage }) {
  const { game, slug, busy, change } = page
  const [open, setOpen] = useState('')
  const [desktopRevision, setDesktopRevision] = useState('')
  const [inspection, setInspection] = useState<Record<string, string>>({})
  const checkpoints = game.checkpoints ?? []

  if (checkpoints.length === 0) {
    return <Empty>No checkpoints yet. Your agent saves one when the game works.</Empty>
  }
  return (
    <ul className="list">
      {checkpoints.map((checkpoint) => (
        <li key={checkpoint.id}>
          <div className="item__main">
            <span className="item__title">
              {checkpoint.message}{' '}
              {checkpoint.published && (
                <span className="tag">
                  <Fish size={18} /> Published
                </span>
              )}
            </span>
            <span className="muted small">
              {checkpoint.author} · {when(checkpoint.saved_at)} · <span className="mono">{checkpoint.id}</span>
              {checkpoint.where !== 'game' && ` · ${checkpoint.where}`}
            </span>
          </div>
          <div className="item__actions">
            <button
              className="link-button"
              aria-expanded={open === checkpoint.id}
              onClick={() => setOpen(open === checkpoint.id ? '' : checkpoint.id)}
            >
              {open === checkpoint.id ? 'Hide changes' : 'What changed'}
            </button>
            <a href={page.play(checkpoint.url)} target="_blank" rel="noreferrer">
              Play
            </a>
            {game.can.manage && <a href={`/api/projects/${slug}/export/${checkpoint.revision}`} download>Export game</a>}
            {game.can.manage && <a href={`/api/projects/${slug}/handoff-download/${checkpoint.revision}`} download
              title="Includes unpublished Git history and the editable-source record">Download private project handoff</a>}
            {game.can.manage && <button type="button" className="link-button"
              aria-expanded={desktopRevision === checkpoint.revision} aria-controls={`desktop-${checkpoint.revision}`}
              onClick={() => setDesktopRevision(desktopRevision === checkpoint.revision ? '' : checkpoint.revision)}>
              Export for desktop
            </button>}
            {game.can.manage && checkpoint.where === 'game' && !checkpoint.published && (
              <button
                className="link-button"
                disabled={busy}
                onClick={() => change('publish', 'POST', { checkpoint: checkpoint.id }, 'Published.')}
              >
                Publish
              </button>
            )}
          </div>
          {game.can.manage && desktopRevision === checkpoint.revision && (
            <div className="item__detail" id={`desktop-${checkpoint.revision}`}>
              <DesktopExport slug={slug} revision={checkpoint.revision} />
            </div>
          )}
          <div className="item__detail stack stack--tight">
            <ShareGame name={game.name} latest={game.published_url} pinned={checkpoint.url} privateGame={game.private} preferPin />
            <div className="row"><Link to={`/arcade/${slug}?revision=${checkpoint.revision}`}>Game info page</Link>
              <button className="link-button" onClick={async () => {
                try {
                  const result = await api<ScanStatus>(`projects/${slug}/inspections/${checkpoint.id}`, 'POST')
                  setInspection(old => ({ ...old, [checkpoint.id]: result.detail }))
                } catch (err) { setInspection(old => ({ ...old, [checkpoint.id]: String(err) })) }
              }}>Check inspection status</button></div>
            {inspection[checkpoint.id] && <p role="status" className="small">{inspection[checkpoint.id]}</p>}
          </div>
          {open === checkpoint.id && (
            <div className="item__detail">
              <Changes slug={slug} query={`checkpoint=${checkpoint.id}`} />
              <SourceHandoff slug={slug} revision={checkpoint.revision} owner={game.can.manage} />
            </div>
          )}
        </li>
      ))}
    </ul>
  )
}
