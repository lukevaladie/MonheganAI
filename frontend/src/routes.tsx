import { Navigate, Route, Routes, useLocation } from 'react-router'
import type { ReactNode } from 'react'
import { lazy, Suspense } from 'react'
import { Loading } from './components/Loading.tsx'
import { Layout } from './components/Layout.tsx'
import { useSession } from './lib/session.tsx'
import { Account } from './pages/Account.tsx'
import { Arcade, GameInfo } from './pages/Arcade.tsx'
import { AuthorizeAgent } from './pages/AuthorizeAgent.tsx'
import { Connect } from './pages/Connect.tsx'
import { GamePage } from './pages/Game.tsx'
import { GettingStarted } from './pages/GettingStarted.tsx'
import { Games } from './pages/Games.tsx'
import { InvitePage } from './pages/Invite.tsx'
import { Upload } from './pages/Upload.tsx'
import { Landing } from './pages/Landing.tsx'
import { NotFound } from './pages/NotFound.tsx'
import { Publishing } from './pages/Publishing.tsx'
import { Report } from './pages/Report.tsx'
import { PasswordReset } from './pages/PasswordReset.tsx'
import { SignIn } from './pages/SignIn.tsx'

const Operator = lazy(() => import('./pages/operator/Operator.tsx'))

function AdminPanel() {
  const session = useSession()
  return session.platform_admin ? <Suspense fallback={<Loading />}><Operator /></Suspense> : <NotFound />
}

/** Sends signed-out visitors to sign in, and brings them back afterwards. */
function Private({ children }: { children: ReactNode }) {
  const session = useSession()
  const location = useLocation()
  if (!session.ready) return null
  if (!session.user) {
    return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}${location.hash}`} replace />
  }
  return children
}

/** Every page of the app. Add a route here to add a page. */
export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Landing />} />
        <Route path="arcade" element={<Arcade />} />
        <Route path="arcade/:slug" element={<GameInfo />} />
        <Route path="login" element={<SignIn mode="login" />} />
        <Route path="signup" element={<SignIn mode="signup" />} />
        <Route path="forgot-password" element={<PasswordReset key="request" />} />
        <Route path="reset-password" element={<PasswordReset key="confirm" confirm />} />
        <Route path="invite/:code" element={<InvitePage />} />
        <Route path="upload" element={<Private><Upload /></Private>} />
        <Route path="games" element={<Private><Games /></Private>} />
        <Route path="games/:slug" element={<Private><GamePage /></Private>} />
        <Route path="publisher-terms" element={<Publishing />} />
        <Route path="privacy" element={<Publishing privacy />} />
        <Route path="terms" element={<Publishing terms />} />
        <Route path="report" element={<Report />} />
        <Route path="getting-started" element={<GettingStarted />} />
        <Route path="connect" element={<Connect />} />
        <Route path="account" element={<Private><Account /></Private>} />
        <Route path="operator/*" element={<Private><AdminPanel /></Private>} />
        <Route path="authorize-agent" element={<Private><AuthorizeAgent /></Private>} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
