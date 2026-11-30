import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { ShareGame } from '../components/ShareGame.tsx'
import { api, type ScanStatus } from '../lib/api.ts'
import { useAction } from '../lib/useAction.ts'
import { useTitle } from '../lib/useTitle.ts'

type Receipt = { project: string; revision: string; url: string; info_url: string; private: boolean; scan: ScanStatus }

export function Upload() {
  useTitle('Upload an HTML game')
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [access, setAccess] = useState('link')
  const [key, setKey] = useState(() => crypto.randomUUID())
  const [dragging, setDragging] = useState(false)
  const [problem, setProblem] = useState('')
  const [receipt, setReceipt] = useState<Receipt | null>(null)
  const { busy, error, run } = useAction()
  const pending = receipt?.scan.status === 'pending'
  const slug = receipt?.project
  const revision = receipt?.revision
  useEffect(() => {
    if (!pending || !slug) return
    let current = true
    const timer = window.setInterval(() => {
      api<ScanStatus>(`projects/${slug}/inspections/${revision}`).then(scan => {
        if (current) setReceipt(r => r && { ...r, scan })
      }).catch((err: Error) => { if (current) setProblem(err.message) })
    }, 4000)
    return () => { current = false; clearInterval(timer) }
  }, [pending, slug, revision])

  function select(files: FileList | null) {
    const value = files?.[0]
    if (files?.length !== 1 || !value || !/\.html?$/i.test(value.name) || value.size > 2 * 1024 * 1024) {
      setFile(null); setProblem('Choose one .html or .htm file of 2 MiB or less.'); return
    }
    setFile(value); setName(value.name.replace(/\.html?$/i, '').replace(/[-_]/g, ' '))
    setKey(crypto.randomUUID()); setProblem('')
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    const data = new FormData()
    data.set('file', file); data.set('name', name); data.set('access', access); data.set('request_id', key)
    void run(async () => { setReceipt(await api<Receipt>('html-upload', 'POST', data)) })
  }

  return <div className="page page--narrow stack">
    <header className="stack stack--tight"><h1>Upload an HTML game</h1>
      <p className="lede">Share a game saved in one HTML file. For a folder with scripts, art, or audio, <Link to="/connect">send it from your coding agent</Link>.</p>
    </header>
    {receipt ? <section className="panel stack" aria-live="polite">
      <h2>{receipt.scan.status === 'approved' ? 'Your revision is ready to play' : 'Revision inspection'}</h2>
      <p>{receipt.scan.detail}</p>
      {receipt.scan.status === 'approved' && <>
        <a href={receipt.url} target="_blank" rel="noreferrer">Play this revision</a>
        <ShareGame name={name} privateGame={receipt.private} pinned={receipt.url} />
      </>}
      <p>{receipt.private ? 'Invite players from People in your workspace.' : 'Anyone with the link can play this revision.'} Publish from the workspace or your agent when you want a release.</p>
      <div className="row"><Link to={`/arcade/${slug}?revision=${revision}`}>Game info page</Link>
        <Link to={`/games/${slug}?tab=history`}>Open workspace</Link></div>
    </section> : <form className="form" onSubmit={submit}>
      <div className={`file-drop ${dragging ? 'file-drop--over' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); select(e.dataTransfer.files) }}>
        <label htmlFor="game-file">Drop your HTML game here or choose a file.</label>
        <input id="game-file" type="file" accept=".html,.htm,text/html" onChange={e => select(e.target.files)} />
        {file && <span>{file.name}</span>}
      </div>
      {file && <>
        <div className="field"><label htmlFor="game-name">Game name</label><input id="game-name" value={name} onChange={e => setName(e.target.value)} maxLength={80} required /></div>
        <div className="field"><label htmlFor="access">Who can play?</label><select id="access" value={access} onChange={e => setAccess(e.target.value)}>
          <option value="link">Anyone with the link</option><option value="private">Only invited people</option>
        </select></div>
        <button className="button" disabled={busy}>{busy ? 'Checking the file…' : 'Create playtest link'}</button>
      </>}
    </form>}
    {(error || problem) && <p role="alert" className="notice notice--error">{error || problem}</p>}
  </div>
}
