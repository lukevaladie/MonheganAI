/** Calls the platform's JSON API. Throws an Error carrying the server's message. */

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : ''
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  if (method !== 'GET') {
    headers['X-CSRFToken'] = csrfToken()
    if (!(body instanceof FormData)) headers['Content-Type'] = 'application/json'
  }
  const response = await fetch(`/api/${path}`, {
    method,
    headers,
    body: method === 'GET' ? undefined : body instanceof FormData ? body : JSON.stringify(body ?? {}),
    credentials: 'same-origin',
  })
  if (response.status === 204) return undefined as T
  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    // Not JSON: fall through to the generic message below.
  }
  if (!response.ok) {
    const message = (data as { error?: string } | null)?.error
    throw new Error(message ?? `The server answered ${response.status}.`)
  }
  return data as T
}

export type Role = 'owner' | 'editor' | 'contributor' | 'player'

export type PlayerMode = '' | 'solo' | 'multiplayer' | 'both'

/** What a game page shows for its players: the mode's name, or a count when the publisher gave one. */
export function playersLabel(mode: PlayerMode | string, most?: number | string | null): string {
  const count = Number(most) || 0
  if (mode === 'solo') return 'Singleplayer'
  if (mode === 'multiplayer') return count >= 2 ? `2–${count} players` : 'Multiplayer'
  if (mode === 'both') return count >= 2 ? `1–${count} players` : 'Singleplayer + Multiplayer'
  return ''
}

export interface GameSummary {
  player_mode: PlayerMode
  max_players: number | null
  how_to_play: string
  cover_path: string
  slug: string
  name: string
  description: string
  role: Role
  published_url: string | null
  private: boolean
  allow_forks: boolean
  feedback_enabled: boolean
  service_purpose: string
  service_origins: string[]
  fork_credit: string
  listed_in_arcade: boolean
  git_url?: string
}

export interface ScanStatus { status: string; detail: string }

export interface Checkpoint {
  revision: string
  info_url: string
  id: string
  message: string
  author: string
  saved_at: number
  url: string
  published: boolean
  where: string
}

export interface Proposal {
  revision: string
  id: number
  title: string
  description: string
  author: string
  status: 'open' | 'accepted' | 'declined'
  created_at: number
  url: string
}

export interface Member {
  id: number
  username: string
  role: Role
  can_accept_proposals: boolean
}

export interface Invite {
  code: string
  role: Role
  url: string
}

export interface Asset {
  id: string
  path: string
  name: string
  bytes: number
  content_type: string
}

export interface Change {
  path: string
  status: 'added' | 'changed' | 'deleted'
  /** A unified diff, or null for a binary or very large file. */
  diff: string | null
}

export interface DraftStatus {
  /** Files that differ from the draft's last checkpoint. */
  changes: Pick<Change, 'path' | 'status'>[]
  /** Files a merge left with conflict markers. */
  conflicts: string[]
  /** Whether anyone has opened the current version of the draft. */
  opened: boolean
  /** Errors the draft's page reported while running the current version. */
  errors: string[]
}

export interface Game extends GameSummary {
  main_revision?: string
  about: string
  published_id: string
  published_checkpoint_url: string | null
  /**
   * Added to a play link's fragment so the person arrives at the game as themselves.
   * One for drafts and checkpoints, one for the published game; neither works on the other.
   */
  play_as?: { test: string; live: string }
  assets?: Asset[]
  can: { edit: boolean; accept: boolean; manage: boolean; see_source: boolean }
  members: Member[]
  checkpoints?: Checkpoint[]
  proposals?: Proposal[]
  draft_url?: string
  draft?: DraftStatus
  invites?: Invite[]
}

export interface ArcadeGame {
  player_mode: PlayerMode
  max_players: number | null
  how_to_play: string
  cover_url: string | null
  plays: number
  fork_credit: string
  allow_forks: boolean
  slug: string
  name: string
  description: string
  url: string
  published_at: number
  made_by: string[]
}

export interface AccessToken {
  id: number
  name: string
  hint: string
  created_at: number
  last_used_at: number | null
  token?: string
}

export function when(seconds: number): string {
  return new Date(seconds * 1000).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}
