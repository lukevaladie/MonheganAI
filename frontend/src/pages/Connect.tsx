import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { brand } from '../brand.ts'
import { Copyable } from '../components/Copyable.tsx'
import { api, when, type AccessToken } from '../lib/api.ts'
import { useSession } from '../lib/session.tsx'
import { useAction } from '../lib/useAction.ts'
import { useTitle } from '../lib/useTitle.ts'

interface ConnectedAgent {
  id: number
  name: string
  connected_at: number
}

export function Connect() {
  const session = useSession()
  const [tokens, setTokens] = useState<AccessToken[]>([])
  const [agents, setAgents] = useState<ConnectedAgent[]>([])
  const [client, setClient] = useState('Codex desktop')
  const [loadError, setLoadError] = useState('')
  const [fresh, setFresh] = useState<AccessToken | null>(null)
  const [name, setName] = useState('')
  const { busy, error, run } = useAction()
  useTitle('Connect an agent')

  const load = async () => {
    setTokens(await api<AccessToken[]>('tokens'))
    setAgents(await api<ConnectedAgent[]>('agents'))
  }
  const username = session.user?.username
  useEffect(() => {
    if (!username) return
    let current = true
    Promise.all([api<AccessToken[]>('tokens'), api<ConnectedAgent[]>('agents')]).then(([keys, grants]) => {
      if (current) { setTokens(keys); setAgents(grants) }
    }).catch((err: Error) => { if (current) setLoadError(err.message) })
    return () => { current = false }
  }, [username])

  function create(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      setFresh(await api<AccessToken>('tokens', 'POST', { name }))
      setName('')
      await load()
      await session.refresh()
    }, 'Token made.')
  }

  function revoke(token: AccessToken) {
    void run(async () => {
      await api(`tokens/${token.id}`, 'DELETE')
      if (fresh?.id === token.id) setFresh(null)
      await load()
    }, 'Token revoked.')
  }

  function disconnect(agent: ConnectedAgent) {
    void run(async () => {
      await api(`agents/${agent.id}`, 'DELETE')
      await load()
    }, `Disconnected ${agent.name}.`)
  }

  const connected = agents.length > 0 || tokens.some((token) => token.last_used_at)
  const shown = fresh?.token ?? 'YOUR_TOKEN'
  const withToken = `claude mcp add --transport http monhegan ${session.mcp_url} \\\n  --header "Authorization: Bearer ${shown}"`

  return (
    <div className="page stack stack--loose">
      <header className="stack stack--tight">
        <h1>Connect an agent</h1>
        <p className="lede">
          Copy the server URL into your desktop app and sign in with your MonheganAI account.
        </p>
        <p className="small"><Link to="/getting-started">Guide to making your first game</Link></p>
      </header>

      {(loadError || error) && <p className="notice notice--error" role="alert">{error || loadError}</p>}
      <ol className="steps">
        <li className={connected ? 'is-done' : undefined}>
          <div className="steps__body">
            <h3>Add the MCP server</h3>
            <Copyable value={session.mcp_url} label="Copy URL" />
            <div className="row" role="group" aria-label="Coding agent">
              {['Codex desktop', 'Claude Code', 'Codex CLI', 'Claude Desktop'].map((name) => <button key={name} className="agent-choice"
                aria-pressed={client === name} onClick={() => setClient(name)}>{name}</button>)}
            </div>
            {client === 'Codex desktop' && <ol className="connect-instructions">
              <li>In Settings, open <strong>MCP servers</strong> and choose <strong>Add server</strong>.</li>
              <li>Name it <strong>monhegan</strong>, choose <strong>Streamable HTTP</strong>, and paste the URL above.</li>
              <li>Save, select <strong>Restart</strong> if prompted, then <strong>Authenticate</strong>. Approve the connection in your browser.</li>
            </ol>}
            {client === 'Claude Desktop' && <ol className="connect-instructions">
              <li>Open <strong>Customize → Connectors</strong>. Choose <strong>Add</strong>, then <strong>Add custom connector</strong>.</li>
              <li>Name it <strong>MonheganAI</strong> and paste the URL above. If asked about an OAuth client, choose <strong>Register automatically</strong>.</li>
              <li>Finish adding the connector, choose <strong>Connect</strong>, and approve the sign-in. Enable MonheganAI in your chat’s connectors.</li>
            </ol>}
            {client === 'Claude Code' && <div className="stack stack--tight"><p>Run this once in your terminal. In Claude Code, type <code>/mcp</code>, choose MonheganAI, and approve the sign-in.</p>
              <Copyable value={`claude mcp add --scope user --transport http monhegan ${session.mcp_url}`} /></div>}
            {client === 'Codex CLI' && <div className="stack stack--tight"><p>Run these commands once and approve the sign-in.</p>
              <Copyable value={`codex mcp add monhegan --url ${session.mcp_url}`} /><Copyable value="codex mcp login monhegan" /></div>}


            {session.user && <details className="disclosure">
              <summary>My agent cannot open a browser</summary>
              <div className="stack stack--tight">
                <p className="muted small">
                  Give it a token. A token stands in for your password, so make one for each agent or machine. Git uses
                  a token as its password too.
                </p>
                <form className="form form--inline" onSubmit={create}>
                  <div className="field">
                    <label htmlFor="token-name">What is it for</label>
                    <input
                      id="token-name"
                      placeholder="Claude Code on my laptop"
                      maxLength={80}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </div>
                  <button className="button button--quiet" disabled={busy}>
                    Make token
                  </button>
                </form>
                {fresh?.token && (
                  <>
                    <p className="notice">Copy this token now. It is shown only this once.</p>
                    <Copyable value={fresh.token} />
                  </>
                )}
                <p className="muted small">
                  The agent sends it as the header <span className="mono">Authorization: Bearer {fresh?.token ? '…' : 'YOUR_TOKEN'}</span>.
                  In Claude Code:
                </p>
                <Copyable value={withToken} block />
              </div>
            </details>}
          </div>
        </li>
        <li>
          <div className="steps__body">
            <h3>Try the connection</h3>
            <p className="small">Ask “List my MonheganAI games.” To send a build, open the game folder in a coding agent with local file access and ask</p>
            <Copyable value={`Put this local game on ${brand.name} so I can play it with a friend.`} />
            <p className="muted small">
              Your agent returns a link to that revision. To update it, ask “Send these changes to the same game.” When you’re ready, ask “Publish this revision.” Add “list it in the arcade” if you want people to discover it there. You can also manage the project in <Link to="/games">My games</Link>.
            </p>
          </div>
        </li>
      </ol>

      {(agents.length > 0 || tokens.length > 0) && (
        <section className="section">
          <h2>Connected</h2>
          <ul className="list">
            {agents.map((agent) => (
              <li key={`agent-${agent.id}`}>
                <div className="item__main">
                  <span className="item__title">{agent.name}</span>
                  <span className="muted small">Signed in {when(agent.connected_at)}</span>
                </div>
                <div className="item__actions">
                  <button className="link-button" disabled={busy} onClick={() => disconnect(agent)}>
                    Disconnect
                  </button>
                </div>
              </li>
            ))}
            {tokens.map((token) => (
              <li key={`token-${token.id}`}>
                <div className="item__main">
                  <span className="item__title">{token.name}</span>
                  <span className="muted small">
                    Token ending in <span className="mono">{token.hint}</span> · made {when(token.created_at)} ·{' '}
                    {token.last_used_at ? `last used ${when(token.last_used_at)}` : 'never used'}
                  </span>
                </div>
                <div className="item__actions">
                  <button className="link-button" disabled={busy} onClick={() => revoke(token)}>
                    Revoke
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
