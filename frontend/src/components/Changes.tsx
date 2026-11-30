import { useEffect, useState } from 'react'
import { api, type Change } from '../lib/api.ts'

const marks = { added: '+', changed: '~', deleted: '−' } as const

/** A list of changed file names, one per line, with a mark for added, changed or deleted. */
export function ChangeList({ changes }: { changes: Pick<Change, 'path' | 'status'>[] }) {
  return (
    <ul className="change-list">
      {changes.map((change) => (
        <li key={change.path}>
          <span className={`change-mark change-mark--${change.status}`} title={change.status}>
            {marks[change.status]}
          </span>
          <span className="mono">{change.path}</span>
        </li>
      ))}
    </ul>
  )
}

function Diff({ text }: { text: string }) {
  return (
    <pre className="diff">
      {text.split('\n').map((line, index) => {
        const kind = line.startsWith('@@') ? 'hunk' : line.startsWith('+') ? 'add' : line.startsWith('-') ? 'del' : 'same'
        return (
          <span key={index} className={`diff__line diff__line--${kind}`}>
            {line || ' '}
            {'\n'}
          </span>
        )
      })}
    </pre>
  )
}

/**
 * The files something changed, each with its diff. `query` picks what:
 * '' for your draft, 'proposal=3', or 'checkpoint=ab12cd34'.
 */
export function Changes({ slug, query = '', version }: { slug: string; query?: string; version?: string }) {
  const [changes, setChanges] = useState<Change[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api<Change[]>(`projects/${slug}/changes${query ? `?${query}` : ''}`)
      .then(setChanges)
      .catch((problem: Error) => setError(problem.message))
  }, [slug, query, version])

  if (error) return <p className="notice notice--error">{error}</p>
  if (!changes) return <p className="muted small">Loading changes</p>
  if (changes.length === 0) return <p className="muted small">No files differ.</p>
  return (
    <div className="changes">
      {changes.map((change) => (
        <details key={change.path} className="changes__file" open={changes.length <= 3}>
          <summary>
            <span className={`change-mark change-mark--${change.status}`}>{marks[change.status]}</span>
            <span className="mono">{change.path}</span>
            <span className="muted small">{change.status}</span>
          </summary>
          {change.diff === null ? (
            <p className="muted small changes__note">Binary or very large, so not shown.</p>
          ) : change.diff === '' ? (
            <p className="muted small changes__note">Empty file.</p>
          ) : (
            <Diff text={change.diff} />
          )}
        </details>
      ))}
    </div>
  )
}
