import { Link } from 'react-router'
import { brand } from '../brand.ts'
import { useSession } from '../lib/session.tsx'
import { useTitle } from '../lib/useTitle.ts'

type Kind = 'publisher' | 'privacy' | 'terms'

const titles: Record<Kind, string> = { publisher: 'Publisher terms', privacy: 'Privacy', terms: 'Terms of use' }

/** Who runs this installation and how to reach them. Set by the operator, never hard-coded. */
export function OperatorContact() {
  const { operator, ready } = useSession()
  if (!ready) return null
  if (!operator?.email) {
    return <p className="notice">The operator of this installation has not published a contact address yet. Use <Link to="/report">Report a game</Link> for safety concerns.</p>
  }
  return <p>{brand.name} is operated by {operator.name || 'its operator'}. Contact: <a href={`mailto:${operator.email}`}>{operator.email}</a>.</p>
}

export function Publishing({ privacy = false, terms = false }: { privacy?: boolean; terms?: boolean }) {
  const kind: Kind = privacy ? 'privacy' : terms ? 'terms' : 'publisher'
  const { operator } = useSession()
  useTitle(titles[kind])
  return <article className="page page--narrow stack stack--loose"><h1>{titles[kind]}</h1>
    {kind === 'privacy' && <>
      <p>This page says what {brand.name} stores about you, why, and what you can do about it.</p>
      <OperatorContact />
      <section><h2>Your account</h2><p>An account stores your username, email address, a hash of your password, when you accepted these terms, and whether your publisher email is verified. Your username is public: it credits the games you make and appears in their history. Your email address is private. It is used for sign-in, password recovery, publisher verification and messages about your account.</p>
        <p>When you connect a coding agent, the platform stores a hashed token for it and when it was last used.</p></section>
      <section><h2>Games you make</h2><p>The platform stores your game files, their Git history, uploaded assets, game page text, memberships and invitations so it can host the game and let people work on it together. Public game pages name their creators. Anyone with the link to a public checkpoint can open and share it. Private games require membership.</p>
        <p>While you preview a draft, the page reports load errors back to your draft so your agent can read them.</p></section>
      <section><h2>Playing</h2><p>You can play public games without an account. A game can save progress, scores and shared state. For a guest it does this under a random player ID kept in your browser&rsquo;s storage for that game. A game receives that ID and a display name. It never receives your email address. If you open a game from its workspace as a member, or play a private game, the game sees your username.</p>
        <p>Each public game keeps random browser and session IDs to count plays, estimate unique players and measure time spent playing in a visible tab after input. The IDs are separate for each game and independent of your account. Clearing the game’s browser storage resets them. {brand.name} has no advertising and no third-party analytics.</p>
        <p>Games are written by their creators. A game approved to use an external service may send requests from your browser to that service. Its game page says so.</p></section>
      <section><h2>Cookies</h2><p>{brand.name} sets a sign-in cookie and a cookie that protects forms. A private game sets a cookie on its own address after the platform confirms your membership. There are no tracking cookies.</p></section>
      <section><h2>Feedback and reports</h2><p>Playtest feedback goes to the game&rsquo;s owner. Safety reports go to platform moderators. Both store the text you write and the revision it is about. Neither records who sent it, so include a contact detail if you want a reply.</p></section>
      <section><h2>Service providers</h2><p>Hosting, file storage and email delivery are provided by companies acting for the operator. {operator?.providers ? <>They are: {operator.providers}.</> : <>Email is delivered through Resend.</>} Like any website, the hosting provider&rsquo;s logs record requests and the addresses they come from. Addresses are also used briefly to limit abuse.</p></section>
      <section><h2>How long it is kept</h2><p>Account and game data is kept until you delete the game or close your account. Guest saves stay with the game until its owner removes them or the game is deleted. Backups made by the operator can hold copies for a while after that.</p></section>
      <section><h2>Your controls</h2><p>Change your email address or password, or close your account, in <Link to="/account">Account</Link>. Disconnect an agent or revoke a token in <Link to="/connect">Connect</Link>. Owners can export and delete their games in <Link to="/games">My games</Link>. Closing your account removes your email address, password, tokens, memberships and the saves stored under your account. Your former username stays in the history of games you contributed to. To ask for a copy of your data, a correction or anything else, contact the operator.</p></section>
      <section><h2>Children</h2><p>{brand.name} accounts are for people aged 13 and over. Do not create an account if you are younger. If you believe a child has given us personal information, contact the operator and it will be removed.</p></section>
      <p><Link to="/terms">Terms of use</Link> · <Link to="/publisher-terms">Publisher terms</Link></p>
    </>}
    {kind === 'terms' && <>
      <p>Version 1. These terms apply when you create an account, play, give feedback or share a game on {brand.name}. Creating an account means you accept them.</p>
      <OperatorContact />
      <section><h2>Who can use it</h2><p>Anyone can play public games. To create an account you must be at least 13 years old, or older if the law where you live requires it for online services. Give a real email address and keep your password and agent tokens to yourself. You are responsible for what is done with your account, including by the coding agents you connect to it.</p></section>
      <section><h2>Games are made by other people</h2><p>Each game is the work of its creators, not of {brand.name}. Every revision passes automated checks before it can be played, and those checks can miss harmful behavior. {brand.name} never asks for your password inside a game. Treat a sign-in form, download or payment request inside a game as suspicious and <Link to="/report">report it</Link>.</p></section>
      <section><h2>What you must not do</h2><p>Do not use {brand.name} to distribute malware, collect other people&rsquo;s credentials, track players covertly, harass anyone or break the law. Do not try to access accounts, games or data that are not yours, get around limits, or overload the service. Do not upload other people&rsquo;s work without permission.</p></section>
      <section><h2>Your work</h2><p>You keep the rights to what you make. Publishing a game means also accepting the <Link to="/publisher-terms">publisher terms</Link>, which give the platform permission to store, check and serve it to the people you choose.</p></section>
      <section><h2>Copyright complaints</h2><p>If a game uses your work without permission, write to the operator at the address above. Identify your work and the game&rsquo;s address, give your contact details, and state that you believe in good faith the use is not authorized and that your notice is accurate. The operator removes or disables material after a valid notice and may close the accounts of people who infringe repeatedly.</p></section>
      <section><h2>Moderation and closing accounts</h2><p>The operator may review reports, disable a revision, suspend a game or restrict an account that breaks these terms or puts players at risk. You can close your account at any time in <Link to="/account">Account</Link>.</p></section>
      <section><h2>No warranty</h2><p>{brand.name} is provided as it is, without warranties of any kind. Games and saved data can be lost or become unavailable, so keep your own copies and use the export tools. To the extent the law allows, the operator is not liable for indirect or consequential loss arising from your use of the service or of games hosted on it.</p></section>
      <section><h2>Changes</h2><p>When these terms change in a way that affects your rights, the version number changes and the new version is posted here before it applies.</p></section>
      <p><Link to="/privacy">Privacy</Link> · <Link to="/publisher-terms">Publisher terms</Link></p>
    </>}
    {kind === 'publisher' && <>
      <p>Version 1. These terms apply when you upload, preview, publish or update a game. They add to the <Link to="/terms">terms of use</Link>.</p>
      <section><h2>Rights to your game</h2><p>You keep your rights in your game. You give the platform permission to store, inspect, copy and serve the materials you submit to the people you choose. Upload only work you have permission to distribute, and include required credits and license notices.</p></section>
      <section><h2>Protect players</h2><p>Do not submit malware, deceptive downloads, credential collection, covert tracking or abusive content. Do not attempt unauthorized access to devices or accounts. Describe external services and their use of player data before enabling them. Respect player privacy and applicable law.</p></section>
      <section><h2>Moderation</h2><p>Automated checks can miss harmful behavior. The operator may review concerns, restrict publishing, disable a revision or suspend a game or account. Players and creators can <Link to="/report">report a game</Link>.</p></section>
      <p><Link to="/terms">Terms of use</Link> · <Link to="/privacy">How {brand.name} handles data</Link></p>
    </>}
  </article>
}
