import { Link } from 'react-router'
import { useTitle } from '../lib/useTitle.ts'

export function Publishing({ privacy = false }: { privacy?: boolean }) {
  const title = privacy ? 'Privacy' : 'Publisher terms'
  useTitle(title)
  return <article className="page page--narrow stack stack--loose"><h1>{title}</h1>
    {privacy ? <>
      <p>MonheganAI stores your account name, email, password hash, connected agent grants and publisher verification. Resend delivers verification and password recovery emails.</p>
      <section><h2>Games and play</h2><p>The platform stores game files, Git history, uploads, memberships and invitations to support hosting and collaboration. Public game pages identify creators. Anyone with an unlisted public checkpoint link can share it. Private games require membership.</p></section>
      <section><h2>Player data</h2><p>Cookies support sign-in and player identification. Games can save progress, scores and shared state. External services approved for a game may receive requests from your browser. Playtest feedback goes to the creator. Safety reports go to platform moderators.</p></section>
      <section><h2>Your controls</h2><p>Disconnect an agent or revoke a token in <Link to="/connect">Connect</Link>. Owners can export and delete their projects in <Link to="/games">My games</Link>.</p></section>
    </> : <>
      <p>Version 1. These terms apply when you upload, preview, publish or update a game.</p>
      <section><h2>Rights to your game</h2><p>You keep your rights in your game. You give the platform permission to store, inspect, copy and serve the materials you submit to the people you choose. Upload only work you have permission to distribute, and include required credits and license notices.</p></section>
      <section><h2>Protect players</h2><p>Do not submit malware, deceptive downloads, credential collection, covert tracking or abusive content. Do not attempt unauthorized access to devices or accounts. Describe external services and their use of player data before enabling them. Respect player privacy and applicable law.</p></section>
      <section><h2>Moderation</h2><p>Automated checks can miss harmful behavior. The operator may review concerns, restrict publishing, disable a revision or suspend a game or account. Players and creators can <Link to="/report">report a game</Link>.</p></section>
      <Link to="/privacy">How MonheganAI handles data</Link>
    </>}
  </article>
}
