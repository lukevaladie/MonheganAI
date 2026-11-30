import { NavLink, Route, Routes } from 'react-router'
import { useTitle } from '../../lib/useTitle.ts'
import { Dashboard } from './Analytics.tsx'
import { GameDetail, Games, UserDetail, Users } from './Directory.tsx'
import { ReportDetail, Reports, Reviews } from './Moderation.tsx'
import { NotFound } from '../NotFound.tsx'
import '../../styles/operator.css'

export default function Operator() {
  useTitle('Platform administration')
  return <div className="page ops"><header><h1>Platform administration</h1></header>
    <nav className="ops-nav" aria-label="Administration">
      <NavLink to="/operator" end>Overview</NavLink><NavLink to="/operator/users">Users</NavLink>
      <NavLink to="/operator/games">Games</NavLink><NavLink to="/operator/reports">Reports</NavLink>
      <NavLink to="/operator/reviews">Inspections</NavLink>
    </nav>
    <Routes>
      <Route index element={<Dashboard />} /><Route path="users" element={<Users />} /><Route path="users/:id" element={<UserDetail />} />
      <Route path="games" element={<Games />} /><Route path="games/:slug" element={<GameDetail />} />
      <Route path="reports" element={<Reports />} /><Route path="reports/:id" element={<ReportDetail />} />
      <Route path="reviews" element={<Reviews />} /><Route path="*" element={<NotFound />} />
    </Routes>
  </div>
}
