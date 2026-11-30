import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../lib/api.ts'

interface Allowance { used: number; limit: number }
interface Limits {
  games: Allowance
  storage: Allowance
  uploads: Allowance
  daily_scans: Allowance
  monthly_scans: Allowance
  collaborator_limit: number
  relay_rooms: number
  server_matches: number
  monthly_traffic_bytes: number
  projects: { name: string; slug: string; collaborators: number; reserved: number }[]
}

function bytes(value: number) {
  if (value < 1024) return `${value} B`
  if (value < 1024 ** 2) return `${(value / 1024).toLocaleString(undefined, { maximumFractionDigits: 1 })} KiB`
  return `${(value / 1024 ** 2).toLocaleString(undefined, { maximumFractionDigits: 1 })} MiB`
}

export function CreatorLimits() {
  const [limits, setLimits] = useState<Limits | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true
    api<Limits>('account/limits').then(result => { if (active) setLimits(result) })
      .catch(() => { if (active) setError('Your usage could not be loaded.') })
    return () => { active = false }
  }, [attempt])
  const rows: [string, Allowance, boolean?][] = limits ? [
    ['Hosted games', limits.games], ['Stored game files and history', limits.storage, true],
    ['Upload operations today', limits.uploads], ['Builds submitted for scanning today', limits.daily_scans],
    ['Builds submitted for scanning this month', limits.monthly_scans],
  ] : []
  return <section className="section creator-limits" id="limits" aria-labelledby="limits-title">
    <h2 id="limits-title">Hosting limits</h2>
    {error ? <div role="alert">{error} <button className="link-button" onClick={() => { setError(''); setAttempt(attempt + 1) }}>Retry</button></div> :
      !limits ? <p role="status">Loading your usage…</p> : <>
        <p className="muted small">Usage across the games you create or remix, including private games. Daily and monthly counts reset at midnight UTC.</p>
        <dl className="usage-list">{rows.map(([label, quota, storage]) => <div key={label}>
          <dt>{label}</dt>
          <dd><strong>{storage ? bytes(quota.used) : quota.used}</strong> of {storage ? bytes(quota.limit) : quota.limit}</dd>
        </div>)}</dl>
        <p className="muted small">Storage includes assets and retained versions. Uploads count game creation, file edits, Git pushes and asset registrations. Reopening an already inspected version uses no additional build submission.</p>
        <p>Each game has room for <strong>{limits.collaborator_limit} {limits.collaborator_limit === 1 ? 'collaborator' : 'collaborators'}</strong> in addition to its creator. Editing invites reserve a place. Player invites use no places.</p>
        {limits.projects.length > 0 && <details className="disclosure">
          <summary>Collaborator places by game</summary>
          <dl className="usage-list">{limits.projects.map(project => <div key={project.slug}>
            <dt><Link to={`/games/${project.slug}?tab=people`}>{project.name}</Link></dt>
            <dd>{project.collaborators} joined · {project.reserved} reserved</dd>
          </div>)}</dl>
        </details>}
        <p>Your games can run <strong>{limits.relay_rooms} relay {limits.relay_rooms === 1 ? 'room' : 'rooms'}</strong> and <strong>{limits.server_matches} server-run {limits.server_matches === 1 ? 'match' : 'matches'}</strong> at once.</p>
        <p className="muted small">Your games served an estimated {bytes(limits.monthly_traffic_bytes)} this month. Plays have no monthly cap.</p>
      </>}
  </section>
}
