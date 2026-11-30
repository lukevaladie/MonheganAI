import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

export function Settings({ page }: { page: GamePage }) {
  const { game, slug, busy, change, run } = page
  const navigate = useNavigate()
  const [confirm, setConfirm] = useState('')

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    void change('', 'PATCH', {
      private: form.has('private'),
      feedback_enabled: form.has('feedback_enabled'),
      service_purpose: String(form.get('purpose') || ''),
      service_origins: String(form.get('origins') || '').split(/\s+/).filter(Boolean),
      allow_forks: form.has('allow_forks'),
    }, 'Saved.')
  }

  function remove() {
    void run(async () => {
      await api(`projects/${slug}`, 'DELETE')
      navigate('/games')
    }, `Deleted ${game.name}.`)
  }

  return (
    <>
      <form className="form" onSubmit={save}>
        <label><input type="checkbox" name="private" defaultChecked={game.private} /> Only invited people can play</label>
        <label><input type="checkbox" name="allow_forks" defaultChecked={game.allow_forks} /> Allow people to remix this game</label>
        <label><input type="checkbox" name="feedback_enabled" defaultChecked={game.feedback_enabled} /> Accept playtest feedback on the game info page</label>
        <div className="field"><label htmlFor="services">External services used during play</label>
          <textarea id="services" name="origins" rows={2} defaultValue={game.service_origins.join("\n")} placeholder="https://api.example.com" />
          <small>Enter one HTTPS or secure WebSocket origin per line. The built-in multiplayer relay is included.</small></div>
        <div className="field"><label htmlFor="purpose">Why the game needs these services</label><textarea id="purpose" name="purpose" rows={2} maxLength={500} defaultValue={game.service_purpose} /><small>Set these before sending a checkpoint. A moderator reviews the requested access for that revision.</small></div>
        <div className="row">
          <button className="button button--quiet" disabled={busy}>
            Save
          </button>
        </div>
      </form>

      <section className="section danger-zone">
        <h3>Delete this game</h3>
        <p className="muted small prose">
          Removes the game for everyone: its files, history, saved player data and assets. This cannot be undone. Clone
          it first if you want a copy.
        </p>
        <div className="form form--inline">
          <div className="field">
            <label htmlFor="confirm-delete">
              Type <span className="mono">{game.slug}</span> to confirm
            </label>
            <input id="confirm-delete" autoComplete="off" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </div>
          <button className="button button--danger" disabled={busy || confirm !== game.slug} onClick={remove}>
            Delete game
          </button>
        </div>
      </section>
    </>
  )
}
