import { useEffect } from 'react'
import { Link, useLocation } from 'react-router'
import { Copyable } from '../components/Copyable.tsx'
import { PaddlePreview } from '../components/PaddlePreview.tsx'
import { useTitle } from '../lib/useTitle.ts'
import '../styles/guide.css'

const chapters = [
  ['setup', 'Connect your agent'], ['build', 'Build a round'], ['test', 'Playtest it'], ['share', 'Publish and share'],
] as const

function AgentPrompt({ children }: { children: string }) {
  return <div className="guide-prompt">
    <span className="guide-prompt__label">Prompt for your agent</span>
    <Copyable block label="Copy prompt" value={children} />
  </div>
}

export function GettingStarted() {
  useTitle('Getting started')
  const { hash } = useLocation()
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [hash])

  return <article className="container guide">
    <header className="guide__hero">
      <div>
        <h1>Make your first <em>browser game</em></h1>
        <p>Start with a paddle game. Build two paddles, one ball and a scoreboard in your coding agent. Then give a friend a link to play.</p>
        <a className="guide__start" href="#setup">Start with setup <span aria-hidden="true">↓</span></a>
      </div>
      <PaddlePreview />
    </header>
    <div className="guide__layout">
      <nav className="guide__index" aria-label="Guide sections">
        <h2>In this guide</h2>
        <ol>{chapters.map(([id, title]) => <li key={id}><a href={'#' + id}>{title}</a></li>)}</ol>
        <a className="guide__export-link" href="#export">Take your game with you</a>
      </nav>
      <div className="guide__chapters">
        <section id="setup"><h2>Connect your coding agent</h2>
          <p>Open an empty folder in Codex or Claude Code and sign in to your agent. <Link to="/signup">Create a MonheganAI account</Link> or <Link to="/login">sign in</Link>.</p>
          <p>Open <Link to="/connect">Connect an agent</Link>, choose your client, and approve the connection. Ask your agent to <strong>list my MonheganAI games</strong>. An empty list is a successful first connection.</p>
          <p>Under <Link to="/account">Account → Publishing</Link>, request a verification email. Follow the link and accept the publisher terms so you can upload your game.</p>
        </section>
        <section id="build"><h2>Build one playable round</h2>
          <p>First have your agent ask MonheganAI what it can host. The answer shapes the whole build: plain browser files with <code>index.html</code> at the root, everything bundled with the game, and no server of your own.</p>
          <AgentPrompt>Use the MonheganAI connector to get the game requirements. Tell me in a few lines what a game needs to run there, and follow them for everything we build.</AgentPrompt>
          <p>Then give it a small first version. The Paddle Rally court above shows how much you can do with one control and a clear win condition.</p>
          <AgentPrompt>Build a browser paddle-and-ball game for MonheganAI against the computer. Let me drag my paddle or use the arrow keys. First to three wins. Add a restart button, keep the assets local, and put index.html at the root of the build. Run it so I can try a round.</AgentPrompt>
          <p>Play to three, restart, and tell your agent what to change. For online play, ask it to add an in-game invitation using the MonheganAI multiplayer SDK and test it in two browser windows.</p>
        </section>
        <section id="test"><h2>Playtest a checkpoint</h2>
          <p>A checkpoint gives this version its own link. Use it to try the game on another device before choosing a public release.</p>
          <AgentPrompt>Send this build to a new MonheganAI project. Keep it unlisted, check its inspection status, and give me the checkpoint link.</AgentPrompt>
          <p>When inspection passes, open the link and test a full round. If a check flags the build, give your agent the finding. Anyone with an unlisted public link can play. Choose a private project for an invite-only playtest.</p>
        </section>
        <section id="share"><h2>Publish and share</h2>
          <p>Publish the checkpoint you tested and send your friend the game page. They can press Play in their browser.</p>
          <AgentPrompt>Publish the checkpoint I just tested. Add the controls and a short description to its game page. Give me the link to share.</AgentPrompt>
          <p>The published link follows future releases. Share the checkpoint link to keep people on this version. To make the game discoverable, ask your agent to list it in the arcade.</p>
        </section>
        <section id="export"><h2>Take your game with you</h2>
          <p>Open the project under <Link to="/games">My games</Link> and choose <strong>History → Export game</strong>. The download includes the playable build, inspected assets, its SDK and the standalone host. Keep the editable project in your own Git repository. Your agent can attach the source commit and build instructions to the checkpoint. Choose <strong>Download private project handoff</strong> to keep that record, the build and the project’s Git history together.</p>
        </section>
      </div>
    </div>
  </article>
}
