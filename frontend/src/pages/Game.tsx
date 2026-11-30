import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../lib/api.ts'
import { Loading } from '../components/Loading.tsx'
import { Tabs, type Tab } from '../components/Tabs.tsx'
import { useSession } from '../lib/session.tsx'
import { Feedback } from './game/Feedback.tsx'
import { useTitle } from '../lib/useTitle.ts'
import { GameInfoEditor } from './game/GameInfoEditor.tsx'
import { Assets } from './game/Assets.tsx'
import { Build } from './game/Build.tsx'
import { History } from './game/History.tsx'
import { People } from './game/People.tsx'
import { Proposals } from './game/Proposals.tsx'
import { Repository } from './game/Repository.tsx'
import { Settings } from './game/Settings.tsx'
import { useGame, type GamePage as Page } from './game/useGame.ts'
import '../styles/workspace.css'

export function GamePage() {
  const { slug = '' } = useParams()
  return <GameWorkspace key={slug} slug={slug} />
}

function GameWorkspace({ slug }: { slug: string }) {
  const navigate = useNavigate()
  const session = useSession()
  const { game, missing, busy, error, run, change, reload } = useGame(slug)
  useTitle(game?.name)

  if (missing) {
    return (
      <div className="page page--narrow stack">
        <h1>Not found</h1>
        <p className="lede">{missing}</p>
        <p>
          <Link to="/games">Your games</Link>
        </p>
      </div>
    )
  }
  if (!game) return <Loading />

  const page: Page = {
    game,
    slug,
    me: session.user?.username ?? '',
    busy,
    change,
    run,
    reload,
    play: (url, live = false) => !game.play_as ? url : `${url}#player=${live ? game.play_as.live : game.play_as.test}`,
  }

  const tabs: Tab[] = []
  if (game.can.see_source) tabs.push({ id: 'code', label: 'Code', content: <Repository page={page} /> })
  if (game.can.edit) tabs.push({ id: 'build', label: 'Preview', content: <Build page={page} /> })
  if (game.can.manage) tabs.push({ id: 'page', label: 'Game page', content: <GameInfoEditor page={page} /> })
  if (game.can.see_source) {
    const waiting = game.proposals?.filter((p) => p.status === 'open').length
    tabs.push({ id: 'proposals', label: 'Proposals', count: waiting, content: <Proposals page={page} /> })
    tabs.push({ id: 'history', label: 'History', content: <History page={page} /> })
    tabs.push({ id: 'assets', label: 'Assets', content: <Assets page={page} /> })
  }
  tabs.push({ id: 'people', label: 'People', content: <People page={page} /> })
  if (game.can.manage) tabs.push({ id: 'feedback', label: 'Feedback', content: <Feedback page={page} /> })
  if (game.can.manage) tabs.push({ id: 'settings', label: 'Settings', content: <Settings page={page} /> })

  return (
    <div className="page workspace stack">
      <nav className="workspace-path" aria-label="Workspace path"><Link to="/games">My games</Link> / <span className="mono">{game.slug}</span></nav>
      <header className="game-header workspace-header">
        <div className="stack stack--tight">
          <div className="workspace-title"><h1>{game.name}</h1><span>{game.private ? 'Private' : 'Public'}</span></div>
          {game.fork_credit && <p className="muted small">Remixed from {game.fork_credit}</p>}
          {game.allow_forks && (!game.private || game.can.see_source) && (game.published_url || game.checkpoints?.length) ? (
            <button className="link-button" disabled={busy} onClick={() => run(async () => {
              const fork = await api<{ slug: string }>(`projects/${slug}/fork`, 'POST')
              navigate(`/games/${fork.slug}`)
            })}>Remix into my games</button>
          ) : null}
          {game.description && <p className="lede">{game.description}</p>}
        </div>
        <div className="row">
          {game.published_url ? <a className="button button--orange" href={page.play(game.published_url, true)} target="_blank" rel="noreferrer">Play release ↗</a> :
            game.draft_url && <Link className="button button--orange" to="?tab=build">Playtest draft</Link>}
        </div>
      </header>

      {error && <p className="notice notice--error">{error}</p>}

      <Tabs tabs={tabs} />
    </div>
  )
}
