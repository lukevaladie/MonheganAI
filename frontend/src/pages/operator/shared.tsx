import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../../lib/api.ts'
import { useAction } from '../../lib/useAction.ts'
import { Loading } from '../../components/Loading.tsx'
import type { Listing } from './types.ts'
import { number } from './format.ts'

export function Data<T>({ path, children }: { path: string; children: (value: T, reload: () => void) => ReactNode }) {
  const [version, setVersion] = useState(0)
  const [result, setResult] = useState<{ key: string; value?: T; error?: string }>()
  const key = path + '#' + version
  const reload = () => setVersion(v => v + 1)
  useEffect(() => {
    let current = true
    api<T>('operator/' + path).then(value => { if (current) setResult({ key, value }) })
      .catch((ex: Error) => { if (current) setResult({ key, error: ex.message }) })
    return () => { current = false }
  }, [path, key])
  if (result?.key !== key) return <Loading />
  if (result.error) return <div className="notice notice--error" role="alert">{result.error} <button className="button" onClick={reload}>Retry</button></div>
  return children(result.value!, reload)
}

export function Search({ label, filters }: { label: string; filters?: ReactNode }) {
  const [params, setParams] = useSearchParams()
  return <form className="ops-search" onSubmit={e => {
    e.preventDefault()
    const next = new URLSearchParams(params)
    const query = String(new FormData(e.currentTarget).get('q') || '').trim()
    if (query) next.set('q', query)
    else next.delete('q')
    next.delete('page')
    setParams(next)
  }}>
    <input key={params.get('q') || ''} type="text" name="q" aria-label={label} placeholder={label} defaultValue={params.get('q') || ''} maxLength={150} />
    <button className="button">Search</button>{filters}
  </form>
}

export function Pager<T>({ list }: { list: Listing<T> }) {
  const [params] = useSearchParams()
  function to(page: number) {
    const next = new URLSearchParams(params)
    next.set('page', String(page))
    return '?' + next
  }
  return <div className="ops-pager"><span>{number(list.count)} {list.count === 1 ? 'result' : 'results'}</span>
    {list.pages > 1 && <><span>Page {list.page} of {list.pages}</span>
      {list.page > 1 && <Link to={to(list.page - 1)}>Previous</Link>}
      {list.page < list.pages && <Link to={to(list.page + 1)}>Next</Link>}</>}
  </div>
}

export type Action = { id: string; label: string; confirm: string; danger?: boolean }
export function Actions({ path, actions, reload, payload }: {
  path: string; actions: Action[]; reload: () => void; payload?: Record<string, unknown>
}) {
  const { run, busy, error } = useAction()
  const [selected, setSelected] = useState<Action>()
  if (!actions.length) return null
  return <div className="stack stack--tight">
    {selected ? <div className="ops-confirm">
      <p>{selected.confirm}</p><div className="row"><button disabled={busy} className={'button' + (selected.danger ? ' button--danger' : '')} onClick={async () => {
        if (await run(() => api('operator/' + path, 'POST', { ...payload, action: selected.id }), 'Change saved.')) {
          setSelected(undefined)
          reload()
        }
      }}>{busy ? 'Saving…' : 'Confirm'}</button>
      <button disabled={busy} className="button button--quiet" onClick={() => setSelected(undefined)}>Cancel</button></div>
    </div> : <div className="row">{actions.map(action => <button key={action.id} className={'button button--small' + (action.danger ? ' button--danger' : '')}
      onClick={() => setSelected(action)}>{action.label}</button>)}</div>}
    {error && <p role="alert" className="notice notice--error">{error}</p>}
  </div>
}

export function Facts({ facts }: { facts: [string, ReactNode][] }) {
  return <dl className="ops-facts">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
}
