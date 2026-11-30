import { useState } from 'react'
import { copyText } from './Copyable.tsx'

interface Props {
  name: string
  latest?: string | null
  pinned: string
  privateGame: boolean
  preferPin?: boolean
}

export function ShareGame({ name, latest, pinned, privateGame, preferPin = false }: Props) {
  const [mode, setMode] = useState(preferPin || !latest ? 'revision' : 'release')
  const [notice, setNotice] = useState('')
  const [manual, setManual] = useState('')
  const url = mode === 'release' && latest ? latest : pinned

  async function copy(embed: boolean) {
    const frame = document.createElement('iframe')
    frame.src = url
    frame.title = name
    frame.loading = 'lazy'
    frame.sandbox.add('allow-scripts', 'allow-same-origin', 'allow-pointer-lock')
    frame.allow = 'fullscreen; gamepad'
    frame.allowFullscreen = true
    frame.referrerPolicy = 'no-referrer'
    frame.style.cssText = 'display:block;width:100%;aspect-ratio:16/9;height:auto;border:0'
    const report = document.createElement('a')
    const reportPage = new URL('/report', window.location.origin)
    reportPage.searchParams.set('game', url.split('#')[0])
    report.href = reportPage.href
    report.textContent = 'Report this game'
    const value = embed ? frame.outerHTML + '\n' + report.outerHTML : url
    if (await copyText(value)) {
      setManual('')
      setNotice(embed ? 'Embed code copied.' : 'Play link copied.')
    } else {
      setManual(value)
      setNotice('Select and copy the text below.')
    }
  }

  return <div className="stack stack--tight">
    {latest && <label>Version to share <select value={mode} onChange={e => {
      setMode(e.target.value); setNotice(''); setManual('')
    }}>
      <option value="release">Follow the latest published release</option>
      <option value="revision">Pin this revision</option>
    </select></label>}
    <div className="row">
      <button type="button" className="button button--quiet button--small" onClick={() => copy(false)}>Copy play link</button>
      {!privateGame && <button type="button" className="button button--quiet button--small" onClick={() => copy(true)}>Copy embed</button>}
    </div>
    {notice && <span className="small" role="status">{notice}</span>}
    {manual && <textarea aria-label="Text to copy" readOnly value={manual} onFocus={e => e.target.select()} />}
  </div>
}
