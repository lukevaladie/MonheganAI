import { useState, type FormEvent } from 'react'
import { api } from '../lib/api.ts'
import { useAction } from '../lib/useAction.ts'

export function PlayerNotes({ slug, revision, ticket, enabled }: { slug: string; revision: string; ticket: string; enabled: boolean }) {
  const [kind, setKind] = useState(location.hash === '#report' ? 'report' : '')
  const [body, setBody] = useState('')
  const [sent, setSent] = useState('')
  const { run, busy, error } = useAction()
  const open = (value: string) => { setSent(''); setBody(''); setKind(value) }
  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await api(`arcade/${slug}/notes`, 'POST', { kind, body, ticket })
      setSent(kind === 'report' ? 'Your report was sent to platform moderators.' : 'Your feedback was sent to the creator.')
      setKind(''); setBody('')
    })
  }
  return <section id="report" className="stack stack--tight">
    <div className="row">
      {enabled && <button className="link-button" onClick={() => open('feedback')}>Leave feedback</button>}
      <button className="link-button" onClick={() => open('report')}>Report a safety concern</button>
    </div>
    {kind && <form className="form" onSubmit={submit}>
      <div className="field"><label htmlFor="note">{kind === 'report' ? 'What should platform moderators review?' : 'What did you notice while playing?'}</label>
        <textarea id="note" rows={3} maxLength={2000} required value={body} onChange={e => setBody(e.target.value)} /></div>
      <p className="small muted">This note refers to revision {revision.slice(0, 12)}.</p>
      <div className="row"><button className="button button--small" disabled={busy}>{kind === 'report' ? 'Send safety report' : 'Send feedback'}</button>
        <button type="button" className="link-button" onClick={() => setKind('')}>Cancel</button></div>
    </form>}
    {sent && <p role="status">{sent}</p>}{error && <p role="alert">{error}</p>}
  </section>
}
