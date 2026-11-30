import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Copyable } from '../../components/Copyable.tsx'
import { api, when, type Checkpoint } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

type SourceEntry = { name: string; directory: boolean; bytes: number | null }
type Source = {
  checkpoint: Checkpoint | null
  entries?: SourceEntry[]
  text?: string
  notice?: string
  bytes?: number
}

function fileLink(path: string) {
  return path ? `?tab=code&path=${encodeURIComponent(path)}` : '?tab=code'
}

function fileSize(size: number) {
  return size < 1024 ? `${size} B` : `${(size / 1024).toLocaleString(undefined, { maximumFractionDigits: 1 })} KiB`
}

function SourceBrowser({ slug, path }: { slug: string; path: string }) {
  const [source, setSource] = useState<Source | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api<Source>(`projects/${slug}/source?path=${encodeURIComponent(path)}`)
      .then(data => { if (active) setSource(data) })
      .catch((problem: Error) => { if (active) setError(problem.message) })
    return () => { active = false }
  }, [path, slug])
  const parts = path ? path.split('/') : []
  return <section className="source-browser" aria-label="Repository files">
    <div className="source-browser__bar">
      <span className="branch-label">main</span>
      <nav aria-label="Repository path">
        <Link to={fileLink('')}>Files</Link>
        {parts.map((part, i) => <span key={i}> / {i === parts.length - 1 ? part : <Link to={fileLink(parts.slice(0, i + 1).join('/'))}>{part}</Link>}</span>)}
      </nav>
    </div>
    {error ? <p className="source-note" role="alert">{error}</p> : !source ? <p className="source-note">Loading files…</p> : <>
      {source.checkpoint && <div className="commit-row">
        <strong>{source.checkpoint.message}</strong>
        <span>{source.checkpoint.author} · {when(source.checkpoint.saved_at)}</span>
        <Link to="?tab=history" className="mono">{source.checkpoint.id}</Link>
      </div>}
      {source.entries && (source.entries.length ? <ul className="source-entries">
        {source.entries.map(entry => <li key={entry.name}>
          <Link to={fileLink([...parts, entry.name].join('/'))}>
            <span aria-hidden="true" className={entry.directory ? 'file-symbol folder' : 'file-symbol'} />
            <span className="mono">{entry.name}{entry.directory ? '/' : ''}</span>
            <small>{entry.directory ? 'Folder' : entry.bytes === null ? '' : fileSize(entry.bytes)}</small>
          </Link>
        </li>)}
      </ul> : <div className="source-note"><strong>No files on main yet.</strong><p>Open your local game folder and ask your <Link to="/connect">coding agent</Link> to send the first checkpoint.</p></div>)}
      {source.text !== undefined && <pre className="source-code" aria-label={`Source of ${path}`}><code>{source.text || '(empty file)'}</code></pre>}
      {source.notice && <p className="source-note">{source.notice}</p>}
    </>}
  </section>
}

export function Repository({ page }: { page: GamePage }) {
  const { game, slug } = page
  const [params] = useSearchParams()
  const path = params.get('path') ?? ''
  return <div className="repository-layout">
    <div className="repo-files">
      <div className="repo-heading"><h2>Repository</h2>
        {game.git_url && <details className="clone-menu"><summary>Clone with Git</summary>
          <div><Copyable value={`git clone ${game.git_url}`} /><p className="small muted">Use an access token as your Git password.</p></div>
        </details>}
      </div>
      <SourceBrowser key={JSON.stringify([slug, path, game.main_revision])} slug={slug} path={path} />
    </div>
    <aside className="release-card">
      <h2>Release</h2>
      <p className="release-status"><span data-live={Boolean(game.published_url)} />{game.published_url ? 'Published' : 'Unpublished'}</p>
      {game.published_url ? <>
        <p className="muted small"><span className="mono">{game.published_id}</span> · {game.private ? 'Private' : game.listed_in_arcade ? 'Listed in the arcade' : 'Unlisted'}</p>
        {!game.private && <Link to={`/arcade/${slug}`}>View game page ↗</Link>}
      </> : <p className="small muted">Preview a checkpoint before you publish it.</p>}
      {game.main_revision && <Link to="?tab=build">Preview and release →</Link>}
      {game.can.manage && <Link to="?tab=page">Edit game page</Link>}
      <div className="repo-people"><Link to="?tab=people">Project members</Link>
        <p>{game.members.map(member => member.username).join(', ')}</p>
      </div>
    </aside>
  </div>
}
