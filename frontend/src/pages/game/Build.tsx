import { useState } from 'react'
import { Link } from 'react-router'
import { brand } from '../../brand.ts'
import { ChangeList, Changes } from '../../components/Changes.tsx'
import { ShareGame } from '../../components/ShareGame.tsx'
import { Copyable, copyText } from '../../components/Copyable.tsx'
import { useToast } from '../../components/Toast.tsx'
import { useSession } from '../../lib/session.tsx'
import type { GamePage } from './useGame.ts'

/** The draft running on the page, in a frame that game code cannot break out of. */
function Preview({ page }: { page: GamePage }) {
  const toast = useToast()
  const url = page.game.draft_url!
  // The link carries a freshly signed identity each time the game is fetched,
  // so it is fixed here; otherwise the frame would reload every few seconds.
  const [src] = useState(() => page.play(url))
  const [restarts, setRestarts] = useState(0)

  return (
    <div className="preview">
      <div className="preview__bar">
        <span className="preview__title">
          <span className="live-dot" aria-hidden="true" />
          Your draft
        </span>
        <button type="button" className="preview__action" onClick={() => setRestarts((n) => n + 1)}>
          Restart
        </button>
        <button
          type="button"
          className="preview__action"
          onClick={async () => (await copyText(url)) && toast('Link copied.')}
        >
          Copy link
        </button>
        <a className="preview__action" href={page.play(url)} target="_blank" rel="noreferrer">
          Open in a tab
        </a>
      </div>
      <iframe
        key={restarts}
        className="preview__frame"
        src={src}
        title={`${page.game.name}, your draft`}
        sandbox="allow-scripts allow-same-origin allow-pointer-lock allow-forms"
        allow="fullscreen; gamepad"
      />
    </div>
  )
}

function Published({ page }: { page: GamePage }) {
  const { game, busy, change } = page
  const toast = useToast()
  const newest = game.checkpoints?.find((c) => c.where === 'game')
  const published = game.checkpoints?.find((c) => c.published)

  if (!game.published_url) {
    return (
      <div className="panel">
        <h3>Not published</h3>
        <p className="muted small">Publishing gives the game one address that stays put while you keep working.</p>
        {game.can.manage && (
          <div className="row">
            <button
              className="button"
              disabled={busy || !newest}
              onClick={() => change('publish', 'POST', {}, 'Published.')}
            >
              Publish
            </button>
            {!newest && <span className="muted small">Needs a checkpoint first.</span>}
          </div>
        )}
      </div>
    )
  }
  return (
    <div className="panel">
      <h3>Published</h3>
      <ShareGame name={game.name} latest={game.published_url}
        pinned={published?.url ?? game.published_checkpoint_url ?? game.published_url} privateGame={game.private} />
      <Link to={`/arcade/${game.slug}`}>Open game info page</Link>
      <p className="muted small">
        {published ? `“${published.message}”` : `Checkpoint ${game.published_id}`} ·{' '}
        {game.listed_in_arcade ? 'listed in the arcade' : 'not listed in the arcade'}
      </p>
      <div className="row panel__actions">
        <a className="link-button" href={page.play(game.published_url, true)} target="_blank" rel="noreferrer">
          Play
        </a>
        {(game.player_mode === 'multiplayer' || game.player_mode === 'both') && <button
          className="link-button"
          title="Everyone who opens the link joins the same multiplayer room"
          onClick={async () => {
            const room = Math.random().toString(36).slice(2, 8)
            if (await copyText(`${game.published_url}?room=${room}`)) toast('Room link copied. Send it to the people you want to play with.')
          }}
        >
          Copy a room link
        </button>}
        {game.can.manage && (
          <>
            {newest && !newest.published && (
              <button
                className="link-button"
                disabled={busy}
                onClick={() => change('publish', 'POST', {}, 'Published the newest checkpoint.')}
              >
                Publish the newest checkpoint
              </button>
            )}
            <button
              className="link-button"
              disabled={busy || game.private}
              onClick={() =>
                change('', 'PATCH', { listed: !game.listed_in_arcade }, game.listed_in_arcade ? 'Removed from the arcade.' : 'Listed in the arcade.')
              }
            >
              {game.listed_in_arcade ? 'Remove from arcade' : 'List in arcade'}
            </button>
            <button className="link-button" disabled={busy} onClick={() => change('unpublish', 'POST', {}, 'Unpublished.')}>
              Unpublish
            </button>
          </>
        )}
      </div>
    </div>
  )
}

export function Build({ page }: { page: GamePage }) {
  const { game, slug, me } = page
  const session = useSession()
  const [showDiff, setShowDiff] = useState(false)
  const draft = game.draft!
  const prompt = `Send this local version to our existing game "${slug}" on ${brand.name} so we can test it together.`
  // Changes whenever the draft does, so an open diff refreshes with it.
  const version = draft.changes.map((c) => c.path + c.status).join('|') + draft.errors.length

  return (
    <>
      {game.can.manage && !game.published_url && <div className="panel">
        <h3>{game.checkpoints?.length ? 'Try your game, then publish' : 'Bring in your first playable version'}</h3>
        <p className="muted small">{game.checkpoints?.length
          ? <>Play the draft below. Add a description and controls on the <Link to="?tab=page">Game page</Link> tab, then publish when you’re ready.</>
          : <>Open your game folder and <Link to="/connect">connect your agent</Link>. Use the prompt below to send your files.</>}</p>
      </div>}
      <div className="build">
        <div className="build__main">
          {game.private
            ? <a className="button" href={game.draft_url} target="_blank" rel="noreferrer">Open private draft</a>
            : <Preview page={page} />}
          {draft.errors.length > 0 && (
            <div className="notice notice--error">
              <strong>The page reported {draft.errors.length === 1 ? 'an error' : `${draft.errors.length} errors`}.</strong>{' '}
              Your agent can read these with get_preview_log.
              <ul className="error-list">
                {draft.errors.map((line) => (
                  <li key={line} className="mono">
                    {line}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="build__side">
          <div className="panel">
            <h3>Since the last checkpoint</h3>
            {draft.conflicts.length > 0 && (
              <p className="notice notice--error">
                A merge left conflict markers in {draft.conflicts.join(', ')}. Ask your agent to settle them.
              </p>
            )}
            {draft.changes.length === 0 ? (
              <p className="muted small">Nothing has changed.</p>
            ) : (
              <>
                <ChangeList changes={draft.changes} />
                <button type="button" className="link-button small" onClick={() => setShowDiff((open) => !open)}>
                  {showDiff ? 'Hide the changes' : 'Show the changes'}
                </button>
              </>
            )}
            <p className="muted small">
              {game.can.manage
                ? 'Your agent saves a checkpoint when the game works. It goes straight into the game.'
                : 'Your checkpoints stay yours until you propose them and an owner adds them.'}
            </p>
          </div>

          <div className="panel">
            <h3>Ask your agent</h3>
            {!session.has_agent && (
              <p className="small">
                <Link to="/connect">Connect an agent</Link> first. It takes a minute.
              </p>
            )}
            <Copyable value={prompt} />
            <details className="small">
              <summary>Or work with Git</summary>
              <p className="muted">
                Use an access token as the password.{' '}
                {game.can.manage ? 'Push to main to add checkpoints.' : `Push to people/${me}, then propose the change.`}
              </p>
              <Copyable value={`git clone ${game.git_url}`} />
            </details>
          </div>

          <Published page={page} />
        </div>
      </div>

      {showDiff && draft.changes.length > 0 && <Changes slug={slug} version={version} />}
    </>
  )
}
