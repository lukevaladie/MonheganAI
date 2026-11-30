import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../lib/api.ts'
import { useTitle } from '../lib/useTitle.ts'

export function Report() {
  useTitle('Report a game')
  const [link, setLink] = useState(() => new URLSearchParams(location.search).get('game') || '')
  const [error, setError] = useState('')
  const navigate = useNavigate()
  async function open(event: FormEvent) {
    event.preventDefault()
    try {
      const { path } = await api<{ path: string }>('report-target', 'POST', { link })
      navigate(path)
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not find that game.') }
  }
  return <article className="page page--narrow stack"><h1>Report a game</h1>
    <p>Paste the address you played or the game info page. Your safety report goes to platform moderators.</p>
    <form className="form" onSubmit={open}><label htmlFor="game-link">Game link</label>
      <input id="game-link" type="url" value={link} onChange={e => setLink(e.target.value)} required />
      <button className="button">Open safety report</button></form>
    {error && <p role="alert">{error}</p>}
  </article>
}
