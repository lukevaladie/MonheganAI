import { useEffect, useState, useSyncExternalStore } from 'react'
import { Link } from 'react-router'
import puffinPier from '../assets/puffin-pier-still.webp'
import { useTitle } from '../lib/useTitle.ts'
import { Sprite } from '../components/Sprite.tsx'
import { GameShelf } from './Arcade.tsx'
import '../styles/landing.css'

const features = [
  {
    title: 'Build in your own agent',
    body: 'Open your game folder in Codex or Claude Code. Build, test and publish from the same conversation, or upload a single HTML file.',
    action: 'Start your first game', to: '/getting-started',
    icon: ['oooooooooooo', 'o##########o', 'o#r########o', 'o##r#######o', 'o#r##ooo###o', 'o##########o', 'oooooooooooo', '....oooo....', '...oooooo...'],
  },
  {
    title: 'Bring friends into a room',
    body: 'Give friends one link. Use the SDK for player saves, relayed moves or server-run Colyseus matches. We host the multiplayer service.',
    action: 'Explore the arcade', to: '/arcade',
    icon: ['..ooo..ooo..', '.oooorrrooo.', 'ooooooo#oooo', 'oo#ooo#r#ooo', 'o###ooo#oooo', 'oo#ooooooooo', 'ooo......ooo', 'oo........oo'],
  },
  {
    title: 'Play it before you merge',
    body: 'Invite contributors, try their exact Git checkpoints and compare changes. Collect feedback in a private playtest before choosing what goes live.',
    action: 'Open my games', to: '/games',
    icon: ['.rrr....ooo.', '.r#r....o#o.', '.rrr....ooo.', '..r......o..', '..r.....oo..', '..r...ooo...', '..rrrrr.....', '..r.........', '.rrr........', '.r#r........', '.rrr........'],
  },
  {
    title: 'Share it your way',
    body: 'Keep a game invite-only, list it in the arcade or embed it on your site. Enable remixing to let others build on a credited copy.',
    action: 'See how to share', to: '/getting-started#share',
    icon: ['...oooooo...', '...o####o...', '...o#rr#o...', '...o####o...', '...oooooo...', '.....oo.....', '..oooooooo..', '..o......o..', '.ooo....ooo.', 'ooooo..ooooo'],
  },
  {
    title: 'Take the whole game',
    body: 'Download your build, assets, MIT-licensed SDK and matching server. Run them on your own host or export a Windows app. Your editable source stays in your repo.',
    action: 'Find the export steps', to: '/getting-started#export',
    icon: ['....oooo....', '..ooooooro..', 'oooooorrrroo', 'oooorrrrrrro', 'orroorrrrooo', 'orrrooooorro', 'orrrrrooorro', '..orrroooo..', '....oooo....'],
  },
  {
    title: 'See what passed inspection',
    body: 'Game files and assets get a private malware scan. An isolated browser checks the game at startup. Players can report suspicious behavior from the game.',
    action: 'Read the publishing rules', to: '/publisher-terms',
    icon: ['.oooooooooo.', '.o########o.', '.o######r#o.', '.o#####rr#o.', '.o#r##rr##o.', '..o#rrr##o..', '..o#####oo..', '...oo##oo...', '....oooo....', '.....oo.....'],
  },
]

const gamePhrases = [
  'a single-player game', 'a multiplayer game', 'a 2D game', 'a 3D game',
  'an FPS game', 'a strategy game', 'any game',
]
const finalPhrase = gamePhrases[gamePhrases.length - 1]
const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)')

function subscribeMotion(change: () => void) {
  motionPreference.addEventListener('change', change)
  return () => motionPreference.removeEventListener('change', change)
}

function HeroTitle({ paused, reduced }: { paused: boolean; reduced: boolean }) {
  const [word, setWord] = useState(0)
  const [length, setLength] = useState(1)
  const [erasing, setErasing] = useState(false)
  const current = gamePhrases[word]
  const complete = word === gamePhrases.length - 1 && length === current.length
  useEffect(() => {
    if (paused || reduced) return
    let timer: number
    if (erasing && length === 0) {
      timer = window.setTimeout(() => {
        setWord((word + 1) % gamePhrases.length)
        setErasing(false)
        setLength(1)
      }, 100)
    } else if (erasing) {
      timer = window.setTimeout(() => setLength(length - 1), 20)
    } else if (length < current.length) {
      timer = window.setTimeout(() => setLength(length + 1), 36)
    } else {
      timer = window.setTimeout(() => setErasing(true), complete ? 4500 : 850)
    }
    return () => window.clearTimeout(timer)
  }, [word, length, erasing, current, complete, paused, reduced])

  return (
    <h1 id="welcome-title" aria-label="Build any browser game with your friends and your coding agent.">
      <span className="welcome__opening" aria-hidden="true">Build{' '}
        <em className="welcome__subject">
          <span className={complete || reduced ? undefined : 'welcome__typing'}>{reduced ? finalPhrase : current.slice(0, length)}</span>
        </em>
      </span>
      with your friends and your coding agent.
    </h1>
  )
}

export function Landing() {
  useTitle()
  const reduced = useSyncExternalStore(subscribeMotion, () => motionPreference.matches)
  const [paused, setPaused] = useState(false)
  return (
    <div className="container welcome">
      <section className="welcome__hero" aria-labelledby="welcome-title" data-paused={paused}>
        <div className="welcome__intro">
          <p className="welcome__invitation">Game development is for everyone.</p>
          <HeroTitle paused={paused} reduced={reduced} />

          <div className="welcome__actions">
            <Link className="button button--orange" to="/connect">Connect your agent</Link>
            <Link to="/upload">Upload an HTML file</Link>
          </div>
        </div>
        <div className="welcome__pier">
          <img src={puffinPier} width="240" height="160" fetchPriority="high"
            alt="Two pixel-art puffins toss a silver fish between harbour platforms at sunset." />
          {!reduced && (
            <button className="welcome__motion" type="button" onClick={() => setPaused(!paused)}
              aria-label={paused ? 'Resume homepage animations' : 'Pause homepage animations'}
              title={paused ? 'Resume animations' : 'Pause animations'} />
          )}
        </div>
      </section>

      <section className="welcome__overview" aria-label="Creator features">
        <h2>MonheganAI is a shared workshop and arcade for browser games.</h2>
        <ul className="welcome__features">
          {features.map(({ title, body, action, to, icon }) => (
            <li key={title}><Link className="feature-tile" to={to}>
              <Sprite frames={[icon]} size={36} outline={false} />
              <h3>{title}</h3>
              <p>{body}</p>
              <span className="feature-tile__action">{action}<span aria-hidden="true"> →</span></span>
            </Link></li>
          ))}
        </ul>
      </section>
      <GameShelf limit={3} featured />
    </div>
  )
}
