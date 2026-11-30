import { useTitle } from '../lib/useTitle.ts'
import { Link } from 'react-router'

export function NotFound() {
  useTitle('Not found')
  return (
    <div className="page page--narrow stack">
      <h1>Nothing here</h1>
      <p className="lede">This address does not lead anywhere.</p>
      <p>
        <Link to="/">Back to the start</Link>
      </p>
    </div>
  )
}
