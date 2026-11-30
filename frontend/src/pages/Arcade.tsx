import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { ShareGame } from '../components/ShareGame.tsx'
import { PlayerNotes } from '../components/PlayerNotes.tsx'
import { Puff } from '../components/Sprite.tsx'
import { Empty } from '../components/Empty.tsx'
import { Loading } from '../components/Loading.tsx'
import { api, playersLabel, type ArcadeGame } from '../lib/api.ts'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'
import { useTitle } from '../lib/useTitle.ts'

function Cover({ game }: { game: ArcadeGame }) {
  const [failed, setFailed] = useState('')
  return game.cover_url && failed !== game.cover_url ?
    <img className="arcade__cover" src={game.cover_url} alt="" loading="lazy" onError={() => setFailed(game.cover_url!)} /> :
    <div className="cover-placeholder" aria-hidden="true"><Puff size={58} idle={false} /></div>
}

function GameMeta({ game }: { game: ArcadeGame }) {
  return <div className="arcade__meta">
    {game.player_mode && <span className="arcade__mode">{playersLabel(game.player_mode, game.max_players)}</span>}
    <span>{game.plays.toLocaleString()} {game.plays === 1 ? 'play' : 'plays'}</span>
  </div>
}

function GameCard({ game }: { game: ArcadeGame }) {
  return <li className="arcade__game">
    <Link className="game-card-link" to={`/arcade/${game.slug}`} aria-label={game.name}>
      <Cover game={game} />
      <div className="arcade__body">
        <GameMeta game={game} />
        <h2>{game.name}<span aria-hidden="true">↗</span></h2>
        <p className="muted small">By {game.made_by.join(', ')}</p>
        {game.description && <p>{game.description}</p>}
      </div>
    </Link>
  </li>
}

type GameDetails = ArcadeGame & { services: { origins: string[]; purpose: string } | null; about: string; private: boolean; pinned_url: string; latest_url: string | null; revision: string; is_checkpoint: boolean; feedback_enabled: boolean; ticket: string }

function Detail({ game }: { game: GameDetails }) {
  const navigate = useNavigate()
  const session = useSession()
  const remix = useAction()

  // Preserve the tested SHA when the player returns with the browser's Back button.
  function rememberRevision() {
    window.history.replaceState(window.history.state, '', `/arcade/${game.slug}?revision=${game.revision}`)
  }

  return (
    <article className="game-info">
      <header className="game-info__hero">
        <div className="game-info__cover"><Cover game={game} /></div>
        <div className="game-info__intro">
          <GameMeta game={game} />
          <h1>{game.name}</h1>
          <p className="game-info__byline">By {game.made_by.join(', ')}</p>
          {game.is_checkpoint && <p className="small muted">Checkpoint <code>{game.revision.slice(0, 12)}</code></p>}
          {game.description && <p className="game-info__description">{game.description}</p>}
          <div className="arcade__foot">
            <a className="button button--orange" href={game.url} onClick={rememberRevision}>Play</a>
            {game.allow_forks && (session.user ? (
              <button className="link-button" disabled={remix.busy} onClick={() => remix.run(async () => {
                const fork = await api<{ slug: string }>(`projects/${game.slug}/fork`, 'POST')
                navigate(`/games/${fork.slug}`)
              })}>Remix</button>
            ) : <Link to={`/login?next=/arcade/${game.slug}`}>Sign in to remix</Link>)}
          </div>
          {remix.error && <p className="notice notice--error">{remix.error}</p>}
        </div>
      </header>
      <div className="game-info__details">
        {(game.how_to_play || game.about || game.fork_credit || game.services) && <div className="game-info__reading">
          {game.how_to_play && <section><h2>How to play</h2><p>{game.how_to_play}</p></section>}
          {game.about && <section><h2>About the game</h2><p className="game-info__story">{game.about}</p></section>}
          {game.services && <section>
            <h2>Outside services</h2>
            <p>While you play, this game also contacts {game.services.origins.map((origin) => new URL(origin).host).join(', ')}.</p>
            {game.services.purpose && <p className="muted">The creator says: {game.services.purpose}</p>}
          </section>}
          {game.fork_credit && <p className="small muted">Remixed from {game.fork_credit}</p>}
        </div>}
        <aside className="game-info__sharing" aria-label="Game sharing and feedback">
          <h2>Share this game</h2>
          <ShareGame name={game.name} latest={game.latest_url} pinned={game.pinned_url} privateGame={game.private} preferPin={game.is_checkpoint} />
          <PlayerNotes slug={game.slug} revision={game.revision} ticket={game.ticket} enabled={game.feedback_enabled} />
        </aside>
      </div>
    </article>
  )
}

export function GameInfo() {
  const { slug } = useParams()
  const [params] = useSearchParams()
  const revision = params.get("revision") || ""
  const query = revision ? `?revision=${encodeURIComponent(revision)}` : ""
  const [game, setGame] = useState<GameDetails | null>(null)
  const [failure, setFailure] = useState<{ slug?: string; message: string } | null>(null)
  const error = failure?.slug === slug ? failure?.message : ''
  useTitle(game?.slug === slug ? game?.name : 'Game page')
  useEffect(() => {
    let current = true
    api<GameDetails>(`arcade/${slug}${query}`).then((data) => { if (current) { setGame(data); setFailure(null) } })
      .catch((err: Error) => { if (current) setFailure({ slug, message: err.message }) })
    return () => { current = false }
  }, [slug, query])
  return <div className="page stack">
    <p><Link className="small" to="/arcade">← Arcade</Link></p>
    {error ? <p role="alert">{error}</p> : game && game.slug === slug ? <Detail key={game.revision} game={game} /> : <Loading />}
  </div>
}

export function GameShelf({ limit, featured = false }: { limit?: number; featured?: boolean }) {
  const { user } = useSession()
  const [games, setGames] = useState<ArcadeGame[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const load = () => api<ArcadeGame[]>('arcade').then((catalog) => {
      setGames(catalog)
      setError('')
    }).catch((problem: Error) => setError(problem.message))
    void load()
    // A visitor coming back from a game may restore this page from the browser's back/forward cache.
    const restored = (event: PageTransitionEvent) => { if (event.persisted) void load() }
    window.addEventListener('pageshow', restored)
    return () => window.removeEventListener('pageshow', restored)
  }, [])

  const content = (
    <>
      {error && <p className="notice notice--error">{error}</p>}
      {!games && !error && <Loading />}
      {games?.length === 0 && <Empty>No public games are listed yet. <Link to={user ? '/games' : '/signup'}>Make a game</Link></Empty>}
      {games && games.length > 0 && (
        <ul className="arcade" aria-label="Public games">
          {games.slice(0, limit).map((game) => <GameCard key={game.slug} game={game} />)}
        </ul>
      )}
    </>
  )
  if (!featured) return content
  if (!games?.length) return null
  return <section className="welcome__section">
    <div className="shelf-heading"><h2>Recently published games</h2><Link to="/arcade">All games →</Link></div>
    {content}
  </section>
}


export function Arcade() {
  useTitle('Arcade')
  return <div className="page">
    <header className="page__header stack stack--tight">
      <h1>Arcade</h1>
      <p className="lede">Browser games made on MonheganAI.</p>
    </header>
    <GameShelf />
  </div>
}
