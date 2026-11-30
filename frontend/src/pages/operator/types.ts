export interface Day {
  date: string
  plays: number
  players: number
  seconds: number
  signups: number
}
export interface Stats {
  days: number
  all_plays: number
  totals: Omit<Day, 'date'>
  daily: Day[]
  leaders: { project__slug: string; project__name: string; plays: number; players: number; seconds: number }[]
}
export interface Overview extends Stats {
  users: number
  games: number
  open_reports: number
  activity: { actor: string; target: string; message: string; at: string }[]
}
export interface Account {
  id: number
  username: string
  email: string
  joined: string
  last_login: string | null
  active: boolean
  restricted: boolean
  protected: boolean
  closed: boolean
  memberships: number
  tokens: number
  agents: number
}
export interface Game {
  slug: string
  name: string
  creator: string
  created: string
  listed: boolean
  private: boolean
  suspended: boolean
  revision: string
  plays: number
  description: string
  owners: string[]
  live_url: string | null
  stats: Stats
}
export interface Report {
  id: number
  slug: string
  name: string
  revision: string
  body: string
  created: string
  reviewed: string | null
}
export interface Review {
  id: number
  slug: string
  revision: string
  status: string
  detail: string
  disabled: boolean
  approved: boolean
  origins: string[]
  purpose: string
  checked: string
}
export interface Listing<T> { items: T[]; page: number; pages: number; count: number }
