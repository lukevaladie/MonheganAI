import { useEffect, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { Copyable } from '../components/Copyable.tsx'
import { PaddlePreview } from '../components/PaddlePreview.tsx'
import { useTitle } from '../lib/useTitle.ts'
import '../styles/guide.css'

/** The numbered steps. Each one is something you ask your agent to do. */
const steps = [
  ['setup', 'Connect your agent', 'Give your coding agent access to your MonheganAI account.'],
  ['build', 'Build a first round', 'Have the agent check what can be hosted, then make a small game.'],
  ['test', 'Send it and playtest', 'Get a link to an inspected version and try it on another device.'],
  ['multiplayer', 'Add saves and multiplayer', 'Choose between rooms run by the players’ browsers and matches run by the server.'],
  ['friends', 'Build with friends', 'Invite people to play or to send changes you review.'],
  ['share', 'Publish and share', 'Pick the version the public sees and set up its game page.'],
] as const

const gains = [
  ['A link for every version', 'Each version your agent sends gets its own address, checked before anyone can open it.'],
  ['Saves and multiplayer', 'One import gives the game player saves, shared rooms and server-run matches. You run no server.'],
  ['Friends with their own agents', 'Collaborators send changes from their own coding agents. You play each change before accepting it.'],
  ['Yours to take away', 'Export the game with its multiplayer server, or as a Windows app, whenever you like.'],
] as const

const pieces = [
  ['Project', 'One game: its files, their history, its game page and the people who can play or edit.'],
  ['Checkpoint', 'A saved version with a link that never changes. It is what you test, send to a friend or pin in a lesson.'],
  ['Inspection', 'Every checkpoint is scanned and opened in an offline browser before it can be played. It is a first filter, and every game page has a report link.'],
  ['Proposal', 'A checkpoint from a collaborator, waiting for you to play it, read what changed and accept or decline.'],
  ['Release', 'The checkpoint you publish. The game’s main link always opens the current release.'],
  ['Arcade', 'The public catalog. Listing a release there is a separate choice from publishing it.'],
] as const

const roles = [
  ['Player', 'Plays, including private games. Cannot see the source.'],
  ['Contributor', 'Works with their own agent and sends changes as proposals.'],
  ['Editor', 'The same as a contributor, and can accept other people’s proposals if you allow it.'],
  ['Owner', 'Everything, including publishing, inviting and settings.'],
] as const

function AgentPrompt({ children }: { children: string }) {
  return <div className="guide-prompt">
    <span className="guide-prompt__label">Say this to your agent</span>
    <Copyable block label="Copy prompt" value={children} />
  </div>
}

function Step({ id, children }: { id: string; children: ReactNode }) {
  const number = steps.findIndex(([step]) => step === id) + 1
  return <section id={id} className="guide-step">
    <span className="guide-step__number" aria-hidden="true">{String(number).padStart(2, '0')}</span>
    <h2>{steps[number - 1][1]}</h2>
    {children}
  </section>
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
        <p>Your coding agent builds the game and sends it here. MonheganAI gives it a link, saves, multiplayer and a way to work on it with friends. This guide takes a small paddle game from an empty folder to a published page.</p>
        <a className="guide__start" href="#setup">Start with setup <span aria-hidden="true">↓</span></a>
      </div>
      <PaddlePreview />
    </header>

    <section id="why" className="guide__why" aria-labelledby="why-title">
      <h2 id="why-title">What MonheganAI is for</h2>
      <p>A coding agent can write a browser game in an afternoon. The hard part comes next. Where does it live so a friend can open it? How do two people play together without you running a server? How does a friend change it without overwriting your work? MonheganAI handles those, and you do all of it by talking to your agent.</p>
      <ul className="guide__gains">{gains.map(([title, text]) => <li key={title}><strong>{title}</strong><span>{text}</span></li>)}</ul>
    </section>

    <div className="guide__layout">
      <nav className="guide__index" aria-label="Guide sections">
        <h2>In this guide</h2>
        <ol>
          <li className="guide__index-plain"><a href="#pieces">How the pieces fit</a></li>
          {steps.map(([id, title]) => <li key={id}><a href={'#' + id}>{title}</a></li>)}
          <li className="guide__index-plain"><a href="#export">Take your game with you</a></li>
        </ol>
      </nav>

      <div className="guide__chapters">
        <section id="pieces"><h2>How the pieces fit</h2>
          <p>You work in a folder on your own computer. When a version is worth keeping, your agent sends it to MonheganAI, where it becomes a checkpoint. You decide which checkpoint to publish.</p>
          <ol className="guide__flow" aria-label="From your folder to the arcade">
            <li><strong>Your folder</strong><span>You and your agent build and test here.</span></li>
            <li><strong>Checkpoint</strong><span>A sent version with its own link, inspected before play.</span></li>
            <li><strong>Release</strong><span>The checkpoint you choose to publish.</span></li>
            <li><strong>Arcade</strong><span>An optional public listing.</span></li>
          </ol>
          <dl className="guide__terms">{pieces.map(([term, text]) => <div key={term}><dt>{term}</dt><dd>{text}</dd></div>)}</dl>
        </section>

        <Step id="setup">
          <p>Everything in this guide happens through your coding agent. The website is where you watch, review and adjust.</p>
          <ol className="guide__list">
            <li><Link to="/signup">Create a MonheganAI account</Link> or <Link to="/login">sign in</Link>.</li>
            <li>Open an empty folder in Claude Code or Codex. Open <Link to="/connect">Connect an agent</Link>, choose your client and approve the connection.</li>
            <li>Under <Link to="/account">Account → Publishing</Link>, request a verification email. Follow its link and accept the publisher terms so your agent can upload.</li>
          </ol>
          <AgentPrompt>List my MonheganAI games.</AgentPrompt>
          <p className="guide__note">An empty list means the connection works.</p>
        </Step>

        <Step id="build">
          <p>First have your agent ask MonheganAI what it can host. The answer shapes the whole build: plain browser files with <code>index.html</code> at the root, everything bundled with the game, and no server of your own.</p>
          <AgentPrompt>Use the MonheganAI connector to get the game requirements. Tell me in a few lines what a game needs to run there, and follow them for everything we build.</AgentPrompt>
          <p>Then ask for a small first version. The Paddle Rally court at the top of this page shows how much one control and a clear win condition can do.</p>
          <AgentPrompt>Build a browser paddle-and-ball game for MonheganAI against the computer. Let me drag my paddle or use the arrow keys. First to three wins. Add a restart button, keep the assets local, and put index.html at the root of the build. Run it so I can try a round.</AgentPrompt>
          <p>Play to three, restart, and tell your agent what to change. Any tools work, including frameworks and bundlers. The agent builds on your computer and sends the finished files.</p>
        </Step>

        <Step id="test">
          <p>Sending the build creates a project and its first checkpoint. The checkpoint has its own link, so you can try this exact version on a phone or hand it to a friend before anything is public.</p>
          <AgentPrompt>Send this build to a new MonheganAI project. Keep it unlisted, check its inspection status, and give me the checkpoint link.</AgentPrompt>
          <p>Inspection takes a moment. When it passes, open the link and play a full round. If a check flags the build, give your agent the finding and send again. The next send becomes a new checkpoint, and the old link keeps working.</p>
          <p className="guide__note">Anyone with an unlisted link can play. Ask for a <strong>private</strong> project when only invited people should get in. Your project also appears under <Link to="/games">My games</Link>, with its code, history and a preview.</p>
        </Step>

        <Step id="multiplayer">
          <p>The game imports one file, <code>/_platform/sdk.js</code>, and your agent already knows how to use it. It offers saves and two kinds of multiplayer. Choose by who should decide what happened.</p>
          <div className="guide__table"><table>
            <thead><tr><td></td><th scope="col">Rooms <span>run by the players’ browsers</span></th><th scope="col">Matches <span>run by the server</span></th></tr></thead>
            <tbody>
              <tr><th scope="row">How it works</th><td>Players send each other messages through a relay. Each browser runs the game and tells the others what it did.</td><td>The server runs the rules and sends everyone the same state. Browsers send controls and draw the result.</td></tr>
              <tr><th scope="row">Good for</th><td>Co-op, party, drawing and turn-based games among friends. Up to 32 in a room.</td><td>Competitive games where the score has to be trusted. 2 to 8 seats.</td></tr>
              <tr><th scope="row">What your agent writes</th><td>Game code that calls <code>joinRoom()</code>.</td><td>Game code that calls <code>joinMatch()</code>, plus a <code>server/rules.json</code> file sent with the build.</td></tr>
              <tr><th scope="row">The trade-off</th><td>Anything goes in the game code, but a player could send false messages.</td><td>Nobody can award themselves a goal, but the rules are written as data: numbers, arithmetic and conditions.</td></tr>
            </tbody>
          </table></div>
          <AgentPrompt>Add online two-player to the paddle game with the MonheganAI SDK. Use a server-run match so the server decides when a goal counts. Read the multiplayer example from the connector first. Keep playing against the computer as a solo mode. Test it in two browser windows, send it, and give me a room link.</AgentPrompt>
          <p>A <strong>room link</strong> is the game’s link with <code>?room=</code> and a name on the end. Everyone who opens the same link lands in the same room. Your agent can make one for any checkpoint, and a game can offer its own lobby or invite button.</p>
          <dl className="guide__terms">
            <div><dt>Saves</dt><dd>Each player gets private saves for progress and settings, with no account needed. A game also has shared values every player can read and change, which suits a noticeboard better than a trusted leaderboard.</dd></div>
            <div><dt>Test and live data</dt><dd>Checkpoints you are testing use test data. The published game uses live data. Playtests never touch real scores.</dd></div>
            <div><dt>Your own server</dt><dd>A game that needs another service declares its address. A moderator approves it for that version, and the game page lists it for players.</dd></div>
          </dl>
        </Step>

        <Step id="friends">
          <p>Ask your agent for an invite link, or make one under <strong>People</strong> in your project. Each link works once and carries a role.</p>
          <dl className="guide__terms guide__terms--tight">{roles.map(([role, text]) => <div key={role}><dt>{role}</dt><dd>{text}</dd></div>)}</dl>
          <AgentPrompt>Make a contributor invite for my paddle game and give me the link to send.</AgentPrompt>
          <p>Your friend creates an account, connects their own agent and verifies their email, as you did. Then they work in their own folder:</p>
          <AgentPrompt>I joined the paddle game on MonheganAI as a contributor. Get the current version, make the ball speed up after every hit, test it, and send it as a proposal.</AgentPrompt>
          <p>Their change arrives as a <strong>proposal</strong> with its own play link. Your game is untouched until you accept it.</p>
          <AgentPrompt>List the proposals on my paddle game. Give me the play link for the newest one and summarize what it changes.</AgentPrompt>
          <p>Play it, read the summary, then tell your agent to accept or decline. Acceptance applies to the exact version you looked at. If your friend updates the proposal, you review it again. You can do the same under <strong>Proposals</strong> on the website.</p>
        </Step>

        <Step id="share">
          <p>Publishing makes one checkpoint the public version. Its main link stays the same from then on and always opens your latest release.</p>
          <AgentPrompt>Publish the checkpoint I just tested. Write a short description and the controls for its game page, show it as 1–2 players, and give me the link to share.</AgentPrompt>
          <dl className="guide__terms">
            <div><dt>Two kinds of link</dt><dd>The main link follows your releases. A checkpoint link stays on one version, which is what you want for a class or a tournament.</dd></div>
            <div><dt>Game page</dt><dd>Name, description, controls, cover image and player count. Your agent can set them, or use <strong>Game page</strong> in your project.</dd></div>
            <div><dt>Arcade</dt><dd>Ask your agent to list the game in the <Link to="/arcade">arcade</Link> so anyone can find it. You can unlist it at any time.</dd></div>
            <div><dt>Embed</dt><dd>The game page gives you code to put a public game on another website.</dd></div>
            <div><dt>Feedback</dt><dd>Turn on playtest feedback and players can leave notes on the version they played. Your agent can read them back to you.</dd></div>
            <div><dt>Remixing</dt><dd>Allow remixes and other people can start their own copy, credited to you. Your game is unaffected.</dd></div>
          </dl>
          <AgentPrompt>List my paddle game in the arcade and turn on playtest feedback. Tomorrow, read me the feedback.</AgentPrompt>
        </Step>

        <section id="export"><h2>Take your game with you</h2>
          <p>You own your game, and you can leave with all of it.</p>
          <AgentPrompt>Export the published version of my paddle game so I can host it myself, and tell me how to run it.</AgentPrompt>
          <dl className="guide__terms">
            <div><dt>Game export</dt><dd>The playable files, their inspected assets, the SDK and a standalone server that provides the same saves, rooms and matches on your own host.</dd></div>
            <div><dt>Windows app</dt><dd>The same checkpoint packaged to run offline on Windows, with an option to connect to your hosted game for multiplayer.</dd></div>
            <div><dt>Private project handoff</dt><dd>The export together with the project’s full history, for your own records. Keep it to yourself and share only the game inside it.</dd></div>
          </dl>
          <p className="guide__note">All three are also under <strong>History</strong> in your project. Keep your working folder in your own Git repository too. The export holds the files you sent, and your folder holds how they were made.</p>
        </section>
      </div>
    </div>
  </article>
}
