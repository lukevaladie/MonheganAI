import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

type Note = { id: number; revision: string; body: string; created_at: string }

export function Feedback({ page }: { page: GamePage }) {
  const [notes, setNotes] = useState<Note[]>([])
  const [more, setMore] = useState(false)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const path = `projects/${page.slug}/feedback`
  useEffect(() => {
    let current = true
    api<Note[]>(path).then(rows => { if (current) { setNotes(rows); setMore(rows.length === 50); setError('') } })
      .catch((err: Error) => { if (current) setError(err.message) })
    return () => { current = false }
  }, [path, refresh])
  return <section className="stack"><h2>Playtest feedback</h2>
    <p>Feedback is {page.game.feedback_enabled ? 'on' : 'off'} for this game. <Link to="?tab=settings">Change settings</Link></p>
    <div><button className="link-button" onClick={() => setRefresh(n => n + 1)}>Refresh notes</button></div>
    {error && <p role="alert">{error}</p>}
    {notes.length ? <ul className="list">{notes.map(n => <li key={n.id}><div className="item__main">
      <span className="small">{new Date(n.created_at).toLocaleString()} · <Link to={`/arcade/${page.slug}?revision=${n.revision}`}>Revision {n.revision.slice(0, 12)}</Link></span>
      <p className="player-note">{n.body}</p></div></li>)}</ul> : <p>No player notes yet.</p>}
    {more && <button className="link-button" onClick={async () => {
      try {
        const rows = await api<Note[]>(path + '?before=' + notes[notes.length - 1].id)
        setNotes([...notes, ...rows]); setMore(rows.length === 50)
      } catch (err) { setError(String(err)) }
    }}>Load earlier notes</button>}
  </section>
}
