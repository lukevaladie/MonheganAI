import { Copyable } from '../../components/Copyable.tsx'
import { Empty } from '../../components/Empty.tsx'
import { api } from '../../lib/api.ts'
import type { GamePage } from './useGame.ts'

function size(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function Assets({ page }: { page: GamePage }) {
  const { game, slug, busy, change, run, reload } = page
  const assets = game.assets ?? []

  /** Registers a chosen file, sends its bytes to the link that comes back, then reloads the game. */
  function upload(file: File) {
    void run(async () => {
      const type = file.type || 'application/octet-stream'
      const asset = await api<{ upload_url: string }>(`projects/${slug}/assets`, 'POST', {
        filename: file.name,
        size: file.size,
        content_type: type,
      })
      const sent = await fetch(asset.upload_url, { method: 'PUT', headers: { 'Content-Type': type }, body: file })
      if (!sent.ok) throw new Error('The file could not be uploaded.')
      await reload()
    }, `Uploaded ${file.name}.`)
  }

  return (
    <>
      <p className="prose muted">
        Images, sounds and models. Game code loads each one from its path. Your agent can upload them too.
      </p>
      {assets.length === 0 ? (
        <Empty>No assets yet.</Empty>
      ) : (
        <ul className="list">
          {assets.map((asset) => (
            <li key={asset.id}>
              <div className="item__main">
                <span className="item__title">{asset.name}</span>
                <span className="muted small">
                  {asset.content_type} · {size(asset.bytes)}
                </span>
                <Copyable value={asset.path} />
              </div>
              {game.can.manage && (
                <div className="item__actions">
                  <button
                    className="link-button"
                    disabled={busy}
                    onClick={() => change(`assets/${asset.id}`, 'DELETE', undefined, `Deleted ${asset.name}.`)}
                  >
                    Delete
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {game.can.edit && (
        <div className="field">
          <label htmlFor="asset-file">Upload a file</label>
          <input
            id="asset-file"
            type="file"
            disabled={busy}
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) upload(file)
              e.target.value = ''
            }}
          />
          <span className="field__hint">Up to 25 MB.</span>
        </div>
      )}
    </>
  )
}
