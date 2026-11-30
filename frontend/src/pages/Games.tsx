import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { Loading } from '../components/Loading.tsx'
import { api, type GameSummary } from '../lib/api.ts'
import { useAction } from '../lib/useAction.ts'
import { useTitle } from '../lib/useTitle.ts'

function StartForm() {
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [privateGame, setPrivateGame] = useState(false)
  const [starter, setStarter] = useState('puffin')
  const { busy, error, run } = useAction()

  function create(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      const game = await api<GameSummary>('projects', 'POST', { name, starter, private: privateGame })
      navigate(`/games/${game.slug}`)
    }, `Started ${name}.`)
  }

  return (
    <form className="form" onSubmit={create}>
      <div className="field">
        <label htmlFor="name">Game name</label>
        <input id="name" placeholder="Name your game" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
      </div>
      <details className="disclosure">
        <summary>Starting files and privacy</summary>
        <div className="stack stack--tight">
          <div className="field"><label htmlFor="starter">Start from</label>
            <select id="starter" value={starter} onChange={(e) => setStarter(e.target.value)}>
              <option value="puffin">Playable puffin starter</option><option value="">Empty game</option>
            </select>
          </div>
          <label><input type="checkbox" checked={privateGame} onChange={(e) => setPrivateGame(e.target.checked)} /> Only invited people can play</label>
        </div>
      </details>
      {error && <p className="notice notice--error">{error}</p>}
      <div className="row">
        <button className="button" disabled={busy}>
          Create game
        </button>
      </div>
    </form>
  )
}

export function Games() {
  const [params] = useSearchParams()
  const [error, setError] = useState('')
  const [games, setGames] = useState<GameSummary[] | null>(null)
  useTitle('My games')

  useEffect(() => {
    api<GameSummary[]>('projects').then(setGames).catch((err: Error) => setError(err.message))
  }, [])

  if (error) return <div className="page"><p role="alert">{error}</p></div>
  if (!games) return <Loading />

  if (games.length === 0 || params.get('new') === '1') {
    return (
      <div className="page stack stack--loose">
        <header className="stack stack--tight">
          <h1>{games.length === 0 ? 'Make your first game' : 'Make a game'}</h1>
          <p className="lede">Open your game folder in Codex or Claude Code and ask for a playable link. You can update the same game and publish it from that conversation.</p>
        </header>
        <div className="row"><Link className="button button--orange" to="/connect">Connect your agent</Link><Link to="/upload">Upload an HTML file</Link></div>
        <details className="disclosure"><summary>Start with the puffin example or an empty game</summary><StartForm /></details>
      </div>
    )
  }

  return (
    <div className="page stack stack--loose">
      <h1>My games</h1>
      <ul className="list">
        {games.map((game) => (
          <li key={game.slug}>
            <div className="item__main">
              <Link className="item__title" to={`/games/${game.slug}`}>
                {game.name}
              </Link>
              <span className="muted small">
                <span className="mono">{game.slug}</span> · {game.role} ·{' '}
                <span className={game.published_url ? 'status status--live' : 'status'}>
                  {game.published_url ? 'Published' : 'Not published'}
                </span>
              </span>
            </div>
            <div className="item__actions">
              <Link to={`/games/${game.slug}`}>Workspace</Link>
              {game.published_url && !game.private && (
                <Link to={`/arcade/${game.slug}`}>Game page</Link>
              )}
            </div>
          </li>
        ))}
      </ul>
      <section className="section">
        <h2>Start a game</h2>
        <div className="row"><Link className="button" to="/connect">Connect your agent</Link><Link to="/upload">Upload an HTML file</Link></div>
        <details className="disclosure"><summary>Start from an example</summary><StartForm /></details>
      </section>
    </div>
  )
}
