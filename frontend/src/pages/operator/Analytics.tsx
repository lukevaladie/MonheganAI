import { date, duration, number } from './format.ts'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { Day, Overview, Stats } from './types.ts'
import { Data } from './shared.tsx'

type Metric = Exclude<keyof Day, 'date'>
const metrics: Record<Metric, string> = { players: 'Unique players', seconds: 'Playtime', plays: 'Play sessions', signups: 'Signups' }
const format = (metric: Metric, value: number) => metric === 'seconds' ? duration(value) : number(value)
const utcDate = (value: string) => new Date(value + 'T00:00:00Z').toLocaleDateString(undefined,
  { month: 'short', day: 'numeric', timeZone: 'UTC' })

export function Period() {
  const [params, setParams] = useSearchParams()
  const days = params.get('days') || '30'
  return <div className="ops-period" role="group" aria-label="Date range">{['7', '30', '90'].map(d =>
    <button key={d} aria-pressed={days === d} onClick={() => {
      const next = new URLSearchParams(params)
      next.set('days', d)
      setParams(next)
    }}>{d} days</button>)}</div>
}

export function Trend({ stats, platform = false }: { stats: Stats; platform?: boolean }) {
  const [metric, setMetric] = useState<Metric>('players')
  const series = stats.daily
  const [index, setIndex] = useState(series.length - 1)
  const active = Math.min(index, series.length - 1)
  const selected = series[active]
  const limit = Math.max(2, Math.ceil(Math.max(...series.map(d => d[metric])) / 2) * 2)
  const x = (i: number) => 1 + 998 * i / (series.length - 1)
  const y = (v: number) => 124 - 119 * v / limit
  const points = series.map((d, i) => x(i) + ',' + y(d[metric])).join(' ')
  return <section className="ops-card ops-trend">
    <header className="ops-heading"><h2>Engagement</h2><Period /></header>
    <div className="ops-metrics" role="group" aria-label="Chart metric">
      {(Object.keys(metrics) as Metric[]).filter(m => platform || m !== 'signups').map(m =>
        <button key={m} aria-pressed={metric === m} onClick={() => setMetric(m)}>
          <span>{metrics[m]}</span><strong>{format(m, stats.totals[m])}</strong></button>)}
    </div>
    <div className="ops-chart-title"><strong>{metrics[metric]} per day</strong>
      <output>{utcDate(selected.date)} · {format(metric, selected[metric])}</output></div>
    <div className="ops-plot">
      <div className="ops-axis"><span>{format(metric, limit)}</span><span>{format(metric, limit / 2)}</span><span>0</span></div>
      <div className="ops-lines" onPointerMove={event => {
        const box = event.currentTarget.getBoundingClientRect()
        setIndex(Math.max(0, Math.min(series.length - 1, Math.round((event.clientX - box.left) / box.width * (series.length - 1)))))
      }}>
        <svg viewBox="0 0 1000 130" preserveAspectRatio="none" role="img" aria-label={metrics[metric] + ' for ' + stats.days + ' days. Use the day selector or daily figures for exact values.'}>
          {[5, 64.5, 124].map(tick => <line key={tick} x1="0" x2="1000" y1={tick} y2={tick} className="ops-gridline" />)}
          <polygon points={'1,124 ' + points + ' 999,124'} className="ops-fill" />
          <polyline points={points} className="ops-line" />
          <line x1={x(active)} x2={x(active)} y1="0" y2="125" className="ops-cursor" />
        </svg>
        <input type="range" min="0" max={series.length - 1} value={active} onChange={e => setIndex(Number(e.target.value))}
          aria-label="Inspect chart day" aria-valuetext={utcDate(selected.date) + ', ' + format(metric, selected[metric])} />
        <div className="ops-x"><span>{utcDate(series[0].date)}</span><span>{utcDate(series[series.length - 1].date)}</span></div>
      </div>
    </div>
    <p className="ops-note">Public sessions are grouped by the day they start in UTC. Each browser counts once per game. Playtime estimates visible time within 30 seconds of input. Detailed tracking starts with the admin panel rollout.</p>
    <details><summary>Daily figures</summary><div className="ops-scroll"><table><thead><tr><th>Date (UTC)</th><th>Players</th><th>Sessions</th><th>Playtime</th>{platform && <th>Signups</th>}</tr></thead>
      <tbody>{[...series].reverse().map(d => <tr key={d.date}><th>{d.date}</th><td>{number(d.players)}</td><td>{number(d.plays)}</td><td>{duration(d.seconds)}</td>{platform && <td>{number(d.signups)}</td>}</tr>)}</tbody>
    </table></div></details>
  </section>
}

export function Dashboard() {
  const [params] = useSearchParams()
  return <Data<Overview> path={'overview?days=' + (params.get('days') || '30')}>{stats => <>
    <div className="ops-totals">
      <Link to="/operator/users"><span>Registered users</span><strong>{number(stats.users)}</strong></Link>
      <Link to="/operator/games"><span>Games</span><strong>{number(stats.games)}</strong></Link>
      <div><span>All-time plays</span><strong>{number(stats.all_plays)}</strong></div>
      <Link to="/operator/reports?status=open"><span>Open reports</span><strong>{number(stats.open_reports)}</strong></Link>
    </div>
    <Trend stats={stats} platform />
    <section className="ops-card"><div className="ops-heading"><h2>Most played games</h2><span className="muted">By playtime · {stats.days} days</span></div>
      {stats.leaders.length ? <div className="ops-scroll"><table><thead><tr><th>Game</th><th>Unique players</th><th>Sessions</th><th>Playtime</th></tr></thead>
        <tbody>{stats.leaders.map(g => <tr key={g.project__slug}><td><Link to={'/operator/games/' + g.project__slug}>{g.project__name}</Link></td><td>{number(g.players)}</td><td>{number(g.plays)}</td><td>{duration(g.seconds)}</td></tr>)}</tbody></table></div> :
        <p className="muted">No public sessions recorded in this period.</p>}
    </section>
    <section className="ops-card"><h2>Recent admin activity</h2>{stats.activity.length ? <ul className="ops-log">{stats.activity.map((a, i) =>
      <li key={i}><div><strong>{a.message}</strong><small>{a.actor} · {a.target}</small></div><time dateTime={a.at}>{date(a.at)}</time></li>)}</ul> :
      <p className="muted">Account and moderation actions will appear here.</p>}</section>
  </>}</Data>
}
