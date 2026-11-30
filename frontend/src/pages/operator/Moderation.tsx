import { date } from './format.ts'
import { Link, useParams, useSearchParams } from 'react-router'
import type { Listing, Report, Review } from './types.ts'
import { Actions, Data, Pager, Search, type Action } from './shared.tsx'

export function Reports() {
  const [params] = useSearchParams()
  const open = params.get('status') === 'open'
  return <section className="ops-card"><header className="ops-heading"><h2>Safety reports</h2>
    <Link to={open ? '/operator/reports' : '/operator/reports?status=open'}>{open ? 'Show all reports' : 'Show open reports'}</Link></header>
    <Data<Listing<Report>> path={'reports?' + params}>{list => <>
      {list.items.length ? <div className="ops-scroll"><table><thead><tr><th>Report</th><th>Game</th><th>Received</th><th>Status</th></tr></thead>
        <tbody>{list.items.map(r => <tr key={r.id}><td><Link to={'/operator/reports/' + r.id}>Report #{r.id}</Link></td>
          <td>{r.name}</td><td>{date(r.created)}</td><td>{r.reviewed ? 'Resolved' : 'Open'}</td></tr>)}</tbody></table></div> :
        <p className="muted">{open ? 'No open reports.' : 'No safety reports have been submitted.'}</p>}
      <Pager list={list} />
    </>}</Data></section>
}

export function ReportDetail() {
  const { id } = useParams()
  return <Data<Report> path={'reports/' + id}>{(r, reload) => <section className="ops-card"><Link to="/operator/reports">All reports</Link>
    <div><h2>Report #{r.id}</h2><p className="muted">{date(r.created)} · {r.reviewed ? 'Resolved ' + date(r.reviewed) : 'Open'}</p></div>
    <p className="ops-report">{r.body}</p><p><Link to={'/operator/games/' + r.slug}>{r.name}</Link> · Revision <code>{r.revision.slice(0, 12)}</code></p>
    <Link to={'/operator/reviews?game=' + r.slug + '&q=' + encodeURIComponent(r.revision)}>Inspect reported revision</Link>
    <Actions path={'reports/' + id} reload={reload} actions={[r.reviewed ?
      { id: 'reopen', label: 'Reopen report', confirm: 'Return report #' + r.id + ' to the open queue?' } :
      { id: 'resolve', label: 'Resolve report', confirm: 'Mark report #' + r.id + ' as resolved?' }]} />
  </section>}</Data>
}

export function Inspections({ items, reload }: { items: Review[]; reload: () => void }) {
  return <div className="ops-inspections">{items.length ? items.map(r => {
    const actions: Action[] = []
    if (!r.disabled) {
      if (r.origins.length && r.purpose && !r.approved) actions.push({ id: 'approve', label: 'Approve external services',
        confirm: 'Allow revision ' + r.revision.slice(0, 12) + ' to contact ' + r.origins.join(', ') + ' for the displayed purpose?' })
      actions.push({ id: 'recall', label: 'Recall revision', danger: true, confirm: 'Disable ' + r.slug + ' revision ' + r.revision.slice(0, 12) + '? If live, the previous approved release will be restored when available.' })
    }
    return <article key={r.id}><div className="ops-heading"><h3><Link to={'/operator/games/' + r.slug}>{r.slug}</Link> · <code>{r.revision.slice(0, 12)}</code></h3>
      <span>{r.disabled ? 'Recalled' : r.status}</span></div>
      <small>Checked {date(r.checked)}</small>{r.detail && <p>{r.detail}</p>}
      {r.origins.length > 0 && <div><strong>External services · {r.approved ? 'Approved' : 'Awaiting approval'}</strong>
        <p>{r.purpose}</p><ul>{r.origins.map(origin => <li key={origin}><code>{origin}</code></li>)}</ul></div>}
      <Actions actions={actions} reload={reload} path={'reviews/' + r.id} payload={{ origins: r.origins, purpose: r.purpose }} />
    </article>
  }) : <p className="muted">No matching inspections.</p>}</div>
}

export function Reviews() {
  const [params] = useSearchParams()
  return <section className="ops-card"><h2>Build inspections{params.has('game') && ' · ' + params.get('game')}</h2>
    <Search label="Search game slug or revision" filters={params.has('game') && <Link to="/operator/reviews">Clear game filter</Link>} />
    <Data<Listing<Review>> path={'reviews?' + params}>{(list, reload) => <>
      <Inspections items={list.items} reload={reload} /><Pager list={list} />
    </>}</Data></section>
}
