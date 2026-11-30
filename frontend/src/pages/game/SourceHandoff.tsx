import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../../lib/api.ts'

type Source = { repository: string; commit: string; instructions: string }
export function SourceHandoff({ slug, revision, owner }: { slug: string; revision: string; owner: boolean }) {
  const path = `projects/${slug}/handoff/${revision}`
  const [source, setSource] = useState<Source | null>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    let current = true
    api<{ source: Source | null }>(path).then(r => { if (current) setSource(r.source) })
      .catch((err: Error) => { if (current) setError(err.message) })
    return () => { current = false }
  }, [path])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    setSaving(true)
    try { setSource((await api<{ source: Source }>(path, 'POST', fields)).source); setError('') }
    catch (err) { setError(String(err)) } finally { setSaving(false) }
  }
  return <section className="stack stack--tight"><h3>Editable source</h3>
    {source ? <><a href={source.repository} rel="noreferrer">{source.repository}</a><code>{source.commit}</code>
      <pre className="prose">{source.instructions}</pre></> : source === null && (owner ?
      <form className="form" onSubmit={submit}><p>Record the source used to build this checkpoint. Give collaborators access at your Git provider.</p>
        <label>Repository URL<input type="url" name="repository" placeholder="https://github.com/owner/game" required /></label>
        <label>Full source commit<input name="commit" required pattern="([0-9a-fA-F]{40}|[0-9a-fA-F]{64})" /></label>
        <label>Build instructions<textarea name="instructions" required maxLength={4000} placeholder="Tool versions, install command, build command and output folder" /></label>
        <button className="button" disabled={saving}>Attach source to this checkpoint</button></form> :
      <p>The owner has not attached an editable source repository to this checkpoint.</p>)}
    {error && <p role="alert">{error}</p>}
  </section>
}
