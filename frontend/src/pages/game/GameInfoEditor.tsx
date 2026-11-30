import { useState, type ChangeEvent, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Puff } from '../../components/Sprite.tsx'
import { playersLabel } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

type PageFields = Record<'name' | 'description' | 'about' | 'how_to_play' | 'cover_path' | 'player_mode' | 'max_players', string>

function CoverPreview({ url }: { url: string }) {
  const [failed, setFailed] = useState(false)
  return url && !failed
    ? <img className="editor-cover" alt="Game cover preview" src={url} onError={() => setFailed(true)} />
    : <div className="cover-placeholder" aria-label="Default game cover"><Puff size={56} idle={false} /></div>
}

export function GameInfoEditor({ page }: { page: GamePage }) {
  const { game, change, busy } = page
  const [edits, setEdits] = useState<Partial<PageFields>>({})
  const field = (key: keyof PageFields) => ({
    id: 'game-' + key, name: key, value: edits[key] ?? String(game[key] ?? ''),
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
      const value = event.target.value
      setEdits(current => ({ ...current, [key]: value }))
    },
  })
  const view = { ...game, ...edits }
  const host = game.published_url || game.draft_url
  const imagePath = view.cover_path.trim().replace(/^\/+/, '')
  const image = host && imagePath ? new URL('/' + imagePath.split('/').map(encodeURIComponent).join('/'), host).href : ''
  const changed = Object.keys(edits).some(key => edits[key as keyof PageFields] !== String(game[key as keyof PageFields] ?? ''))
  const together = view.player_mode === 'multiplayer' || view.player_mode === 'both'

  async function save(event: FormEvent) {
    event.preventDefault()
    if (await change('', 'PATCH', edits, 'Game page saved.')) setEdits({})
  }

  return <div className="page-editor">
    <section>
      <div className="repo-heading"><h2>Game page</h2>
        {game.published_url && !game.private && <Link to={`/arcade/${game.slug}`}>View public page ↗</Link>}
      </div>
      <form className="editor-form" onSubmit={save}>
        <fieldset disabled={busy}>
          <div className="field">
            <label htmlFor="game-name">Name</label>
            <input {...field('name')} required maxLength={80} />
          </div>
          <div className="field">
            <label htmlFor="game-description">Description</label>
            <input {...field('description')} maxLength={280} />
          </div>
          <div className="field">
            <label htmlFor="game-about">About the game</label>
            <textarea {...field('about')} rows={4} maxLength={4000} />
          </div>
          <div className="field"><label htmlFor="game-player_mode">Players</label>
            <select {...field('player_mode')}><option value="">Unspecified</option><option value="solo">Singleplayer</option><option value="multiplayer">Multiplayer</option><option value="both">Singleplayer + Multiplayer</option></select>
          </div>
          {together && <div className="field"><label htmlFor="game-max_players">Most players</label>
            <input {...field('max_players')} type="number" min={2} max={99} inputMode="numeric" placeholder="Optional" />
            <span className="field__hint">Give a number to show a count such as “{view.player_mode === 'both' ? '1' : '2'}–4 players”. Leave it empty to show “{playersLabel(view.player_mode)}”.</span>
          </div>}
          <div className="field">
            <label htmlFor="game-how_to_play">How to play</label>
            <input {...field('how_to_play')} maxLength={280} />
          </div>
          <div className="field">
            <label htmlFor="game-cover_path">Cover image</label>
            <input {...field('cover_path')} maxLength={300} placeholder="images/cover.png" />
            <span className="field__hint">Use a game file or an <Link to="?tab=assets">uploaded asset</Link>.</span>
          </div>
          <div className="editor-save"><span className="muted small">{changed ? 'Unsaved changes' : game.published_url && !game.private ? 'Public page' : 'Unpublished page'}</span>
            <button className="button button--orange" disabled={busy || !changed}>Save game page</button>
          </div>
        </fieldset>
      </form>
    </section>
    <aside className="editor-preview" aria-label="Game page preview">
      <h2>Page preview</h2>
      <article><CoverPreview key={image} url={image} />
        <div className="editor-preview__body">
          {view.player_mode && <span className="arcade__mode">{playersLabel(view.player_mode, together ? view.max_players : null)}</span>}
          <h3>{view.name || game.name}</h3>
          {view.description && <p>{view.description}</p>}
          {view.how_to_play && <section><h4>How to play</h4><p>{view.how_to_play}</p></section>}
          {view.about && <section><h4>About the game</h4><p className="game-info__story">{view.about}</p></section>}
        </div>
      </article>
    </aside>
  </div>
}
