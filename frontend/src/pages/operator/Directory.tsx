import { date, number } from './format.ts'
import { Link, useParams, useSearchParams } from 'react-router'
import type { Account, Game, Listing, Review } from './types.ts'
import { Actions, Data, Facts, Pager, Search, type Action } from './shared.tsx'
import { Trend } from './Analytics.tsx'
import { Inspections } from './Moderation.tsx'

function accountStatus(u: Account) {
  if (u.closed) return 'Closed'
  if (!u.active) return 'Disabled'
  if (u.restricted) return 'Publishing paused'
  return u.protected ? 'Staff' : 'Active'
}
function gameStatus(g: Game) {
  if (g.suspended) return 'Suspended'
  if (g.private) return 'Private'
  if (!g.revision) return 'Unpublished'
  return g.listed ? 'Listed' : 'Unlisted'
}

export function Users() {
  const [params] = useSearchParams()
  return <section className="ops-card"><div className="ops-heading"><h2>Users</h2><a href="/admin/accounts/hostingplan/">Manage hosting plans</a></div><Search label="Search username or email" />
    <Data<Listing<Account>> path={'users?' + params}>{list => <>
      {list.items.length ? <div className="ops-scroll"><table><thead><tr><th>Account</th><th>Status</th><th>Joined</th><th>Last sign-in</th></tr></thead>
        <tbody>{list.items.map(u => <tr key={u.id}><td><Link to={'/operator/users/' + u.id}>{u.username}</Link><small>{u.email}</small></td>
          <td>{accountStatus(u)}</td><td>{date(u.joined)}</td><td>{date(u.last_login)}</td></tr>)}</tbody></table></div> : <p>No users match this search.</p>}
      <Pager list={list} />
    </>}</Data></section>
}

export function UserDetail() {
  const { id } = useParams()
  return <Data<Account> path={'users/' + id}>{(u, reload) => {
    const actions: Action[] = [
      u.active ? { id: 'disable', label: 'Disable account', danger: true, confirm: 'Disable ' + u.username + ' and end their sign-ins, private play grants and agent credentials?' } :
        { id: 'enable', label: 'Enable account', confirm: 'Allow ' + u.username + ' to sign in again?' },
      u.restricted ? { id: 'restore', label: 'Restore publishing', confirm: 'Restore authoring and publishing for ' + u.username + '?' } :
        { id: 'restrict', label: 'Pause publishing', confirm: 'Pause authoring and publishing for ' + u.username + '? Existing releases will stay playable.' },
      { id: 'revoke', label: 'Revoke access credentials', danger: true, confirm: 'Sign out ' + u.username + ' on all devices and revoke their API tokens, agent connections and private play grants? They can sign in again if their account is active.' },
    ]
    return <section className="ops-card"><Link to="/operator/users">All users</Link><div><h2>{u.username}</h2><p className="muted">{u.email}</p></div>
      {!u.closed && <a href={'/admin/accounts/user/' + u.id + '/change/#id_hosting_plan'}>Edit hosting plan</a>}
      <Facts facts={[[ 'Account status', accountStatus(u)], ['Publishing', u.restricted ? 'Paused' : 'Unrestricted'], ['Joined', date(u.joined)],
        ['Last sign-in', date(u.last_login)], ['Game memberships', <Link key="memberships" to={'/operator/games?member=' + encodeURIComponent(u.username)}>{number(u.memberships)} games</Link>],
        ['API tokens', number(u.tokens)], ['Connected agents', number(u.agents)]]} />
      {u.protected || u.closed ? <p className="ops-note">{u.closed ? 'This account was closed by its owner.' : 'Staff accounts are protected from account actions here.'}</p> :
        <Actions path={'users/' + u.id} actions={actions} reload={reload} />}
    </section>
  }}</Data>
}

export function Games() {
  const [params] = useSearchParams()
  const member = params.get('member')
  return <section className="ops-card"><h2>{member ? 'Games for ' + member : 'Games'}</h2>
    <Search label="Search games, slugs or creators" filters={member && <Link to="/operator/games">Clear member filter</Link>} />
    <Data<Listing<Game>> path={'games?' + params}>{list => <>
      {list.items.length ? <div className="ops-scroll"><table><thead><tr><th>Game</th><th>Creator</th><th>Visibility</th><th>All-time plays</th></tr></thead>
        <tbody>{list.items.map(g => <tr key={g.slug}><td><Link to={'/operator/games/' + g.slug}>{g.name}</Link><small>{g.slug}</small></td>
          <td>{g.creator}</td><td>{gameStatus(g)}</td><td>{number(g.plays)}</td></tr>)}</tbody></table></div> : <p>No games match this search.</p>}
      <Pager list={list} />
    </>}</Data></section>
}

export function GameDetail() {
  const { slug } = useParams()
  const [params] = useSearchParams()
  const path = 'games/' + slug
  return <Data<Game> path={path + '?days=' + (params.get('days') || '30')}>{(g, reload) => {
    const actions: Action[] = []
    if (g.revision && !g.private && !g.suspended) actions.push(g.listed ?
      { id: 'unlist', label: 'Unlist', confirm: 'Remove ' + g.name + ' from the arcade? Shared links will still work.' } :
      { id: 'list', label: 'List in arcade', confirm: 'Show ' + g.name + ' in the public arcade?' })
    if (g.revision) actions.push({ id: 'unpublish', label: 'Unpublish', danger: true, confirm: 'Remove the current release of ' + g.name + ' from its stable play link and the arcade?' })
    actions.push(g.suspended ? { id: 'resume', label: 'Lift suspension', confirm: 'Restore access to ' + g.name + '? Its arcade listing can be restored separately.' } :
      { id: 'suspend', label: 'Suspend game', danger: true, confirm: 'Suspend all play links and new multiplayer admissions for ' + g.name + ' and remove its listing?' })
    return <><section className="ops-card"><Link to="/operator/games">All games</Link><div className="ops-heading"><h2>{g.name}</h2>
      {g.live_url && <a href={g.live_url} target="_blank" rel="noreferrer" className="button button--small">Open game</a>}</div>
      {g.description && <p>{g.description}</p>}
      <Facts facts={[[ 'Visibility', gameStatus(g)], ['Slug', g.slug], ['Owners', g.owners.join(', ') || 'None'], ['Created', date(g.created)],
        ['Published revision', g.revision.slice(0, 12) || 'None'], ['All-time plays', number(g.plays)]]} />
      <Actions path={path} payload={{ revision: g.revision }} actions={actions} reload={reload} />
    </section><Trend stats={g.stats} />
    <section className="ops-card"><div className="ops-heading"><h2>Recent inspections</h2><Link to={'/operator/reviews?game=' + g.slug}>All inspections</Link></div>
      <Data<Listing<Review>> path={'reviews?game=' + g.slug}>{list => <Inspections items={list.items.slice(0, 3)} reload={reload} />}</Data></section></>
  }}</Data>
}
