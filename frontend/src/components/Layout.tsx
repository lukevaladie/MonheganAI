import { useLayoutEffect } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigationType } from 'react-router'
import { brand } from '../brand.ts'
import { useSession } from '../lib/session.tsx'
import { Puff } from './Sprite.tsx'

export function Layout() {
  const session = useSession()
  const { pathname, hash } = useLocation()
  const navigation = useNavigationType()
  useLayoutEffect(() => {
    if (navigation === 'PUSH' && !hash) window.scrollTo(0, 0)
  }, [pathname, hash, navigation])

  return (
    <>
      <a className="skip-nav" href="#main">Skip to content</a>
      <header className="site-header">
        <div className="container site-header__inner">
          <Link to="/" className="lockup">
            <Puff size={30} idle={false} />
            <span className="lockup__name">{brand.name}</span>
          </Link>
          <nav className="site-nav" aria-label="Main">
            <NavLink to="/arcade">Arcade</NavLink>
            <NavLink to="/getting-started">Getting started</NavLink>
            {session.user ? (
              <>
                <NavLink to="/games">My games</NavLink>
                <NavLink to="/connect">Connect</NavLink>
                {session.platform_admin && <NavLink to="/operator">Admin</NavLink>}
                <NavLink to="/account" className="account">
                  Account
                </NavLink>
              </>
            ) : (
              session.ready && <><NavLink to="/login">Sign in</NavLink><NavLink className="nav-signup" to="/signup">Sign up</NavLink></>
            )}
          </nav>
        </div>
      </header>
      <main className="site-main" id="main" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="container site-footer__inner">
          <span>{brand.name}</span>
          <Link to="/report">Report a game</Link>
          <Link to="/terms">Terms</Link>
          <Link to="/privacy">Privacy</Link>
          {session.operator?.source && <a href={session.operator.source} rel="noreferrer">Source</a>}
          <Link to="/getting-started">Getting started</Link>
          <Link to="/arcade">Browse arcade</Link>
        </div>
      </footer>
    </>
  )
}
