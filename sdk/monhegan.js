/**
 * The MonheganAI game SDK: who is playing, saved data, and multiplayer rooms.
 *
 *   import * as monhegan from '/_platform/sdk.js'
 *
 *   const player = await monhegan.getPlayer()            // { id, name, guest }
 *   await monhegan.playerStore.set('progress', { level: 3 })
 *   const town = await monhegan.gameStore.get('town')    // shared by everyone
 *
 *   const room = await monhegan.joinRoom()
 *   room.onJoin((someone) => { ... })                    // { id, playerId, name, guest }
 *   room.onMessage((data, from) => { ... })
 *   room.send({ x: 10, y: 4 })
 *
 * Browser JavaScript with no build step. joinMatch loads the pinned Colyseus client on demand.
 *
 * The SDK reaches its back end through one adapter. On the platform that is
 * the platform's own API. Anywhere else (a clone of the game on another
 * host, or a file opened locally) it falls back to an adapter that keeps
 * saves in the browser and joins relay rooms between tabs. The game export
 * includes a standalone host for cross-browser rooms, matches and durable saves.
 */

const API = '/_platform'
const PREFIX = 'monhegan:'

/** Browser storage that never throws: private windows and blocked storage just forget. */
const local = {
  get(key) {
    try {
      const raw = localStorage.getItem(PREFIX + key)
      return raw === null ? null : JSON.parse(raw)
    } catch {
      return null
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(PREFIX + key, JSON.stringify(value))
    } catch {
      // Nothing to do: the value lasts until the page closes.
    }
  },
  delete(key) {
    try {
      localStorage.removeItem(PREFIX + key)
    } catch {
      // As above.
    }
  },
  keys(prefix) {
    try {
      const start = PREFIX + prefix
      return Object.keys(localStorage)
        .filter((key) => key.startsWith(start))
        .map((key) => key.slice(start.length))
        .sort()
    } catch {
      return []
    }
  },
}

/** A set of callbacks. `add` returns a function that removes the callback again. */
function listeners() {
  const all = new Set()
  return {
    add(callback) {
      all.add(callback)
      return () => all.delete(callback)
    },
    call(...args) {
      for (const callback of all) callback(...args)
    },
    get size() {
      return all.size
    },
  }
}

/** How often a participant tells the room it is still there, and how long silence means it has gone. */
const HERE_EVERY_MS = 15_000
const GONE_AFTER_MS = 45_000

/**
 * The object joinRoom() resolves to, whichever adapter is behind it.
 *
 * Everyone in a room is a participant: { id, playerId, name, guest }. `id`
 * belongs to one connection, so two tabs of the same person are two
 * participants; `playerId` is the person, the same id getPlayer() gives.
 */
function makeRoom(id, transport) {
  let me = null
  let state = 'connecting'
  const players = new Map()
  const lastHeard = new Map()
  const unread = []
  const message = listeners()
  const join = listeners()
  const leave = listeners()
  const status = listeners()

  function arrive(player) {
    if (player.id === me?.id) return
    lastHeard.set(player.id, Date.now())
    if (players.has(player.id)) return
    players.set(player.id, player)
    join.call(player)
  }

  function depart(playerId) {
    const player = players.get(playerId)
    if (!player) return
    players.delete(playerId)
    lastHeard.delete(playerId)
    leave.call(player)
  }

  // Someone whose connection died without a goodbye stops saying "here".
  const sweep = setInterval(() => {
    const cutoff = Date.now() - GONE_AFTER_MS
    for (const [playerId, at] of lastHeard) if (at < cutoff) depart(playerId)
  }, 5000)

  transport.receive = (event) => {
    if (event.type === 'welcome') {
      me = event.you
    } else if (event.type === 'join' || event.type === 'here') {
      arrive(event.player)
    } else if (event.type === 'leave') {
      depart(event.player.id)
    } else if (event.type === 'message') {
      lastHeard.set(event.from, Date.now())
      const from = players.get(event.from) ?? { id: event.from, playerId: '', name: '', guest: true }
      // Messages that arrive before the game is listening are kept for it.
      if (message.size === 0) unread.length < 200 && unread.push([event.data, from])
      else message.call(event.data, from)
    }
  }

  transport.setState = (next) => {
    if (next === state) return
    state = next
    // A lost connection comes back with a new id for everyone, so the room starts empty again.
    if (next !== 'connected') for (const playerId of [...players.keys()]) depart(playerId)
    if (next === 'closed') clearInterval(sweep)
    status.call(next)
  }

  return {
    id,
    /** You, as the others in this room see you. */
    get me() {
      return me
    },
    /** Everyone else in the room, by participant id. */
    players,
    /** 'connected', 'reconnecting' (the SDK is trying again) or 'closed'. */
    get status() {
      return state
    },
    /**
     * Send any JSON value to the others, or to one participant with { to: participant.id }.
     * Returns false, and sends nothing, while the room is not connected.
     */
    send: (data, options = {}) => transport.send(data, options.to),
    /** Called with (data, fromParticipant) for each message from someone else. */
    onMessage(callback) {
      const remove = message.add(callback)
      for (const [data, from] of unread.splice(0)) callback(data, from)
      return remove
    },
    /** Called with a participant for everyone in the room, both those already there and those who arrive. */
    onJoin(callback) {
      for (const player of players.values()) callback(player)
      return join.add(callback)
    },
    /** Called with a participant when they leave, or when the connection to them is lost. */
    onLeave: leave.add,
    /** Called with the room's status now, and again whenever it changes. */
    onStatus(callback) {
      callback(state)
      return status.add(callback)
    },
    /** Leave the room for good. */
    leave: () => transport.close(),
  }
}

// --- the platform adapter ---------------------------------------------------

async function connectToPlatform() {
  // A signed-in person arrives with their identity in the link's fragment.
  // Take it out of the address so it is not shared or bookmarked.
  const fragment = new URLSearchParams(location.hash.slice(1))
  const handoff = fragment.get('player')
  if (handoff) {
    fragment.delete('player')
    const rest = fragment.toString()
    history.replaceState(null, '', location.pathname + location.search + (rest ? `#${rest}` : ''))
  }

  const response = await fetch(`${API}/session`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: local.get('player-token'), handoff }),
  })
  if (!response.ok) throw new Error('not on the platform')
  const session = await response.json()
  local.set('player-token', session.token)

  async function call(path, method = 'GET', body) {
    const reply = await fetch(API + path, {
      method,
      headers: { Authorization: `Bearer ${session.token}`, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    const data = await reply.json().catch(() => ({}))
    if (!reply.ok) throw new Error(data.error ?? `The platform answered ${reply.status}.`)
    return data
  }

  const store = (scope) => ({
    get: async (key) => (await call(`/store/${scope}/${encodeURI(key)}`)).value,
    set: async (key, value) => void (await call(`/store/${scope}/${encodeURI(key)}`, 'PUT', { value })),
    delete: async (key) => void (await call(`/store/${scope}/${encodeURI(key)}`, 'DELETE')),
    keys: async () => (await call(`/store/${scope}`)).keys,
  })

  return {
    environment: session.environment,
    player: session.player,
    async rename(name) {
      const renamed = await call('/player', 'PUT', { name })
      session.player = renamed.player
      session.token = renamed.token
      local.set('player-token', session.token)
      return session.player
    },
    playerStore: store('player'),
    gameStore: store('game'),
    reserveMatch: room => call('/match-seat', 'POST', {
      room, revision: document.querySelector('meta[name="monhegan-revision"]')?.content,
    }),
    async joinRoom(id) {
      let socket = null
      let left = false
      let failures = 0
      let retry

      const transport = {
        send(data, to) {
          if (socket?.readyState !== WebSocket.OPEN) return false
          socket.send(JSON.stringify({ type: 'send', data, to }))
          return true
        },
        close() {
          left = true
          clearTimeout(retry)
          clearInterval(heartbeat)
          socket?.close()
          transport.setState('closed')
        },
      }
      const room = makeRoom(id, transport)

      /** Connects with a fresh ticket. Resolves once the room has said who we are. */
      async function open() {
        const revision = document.querySelector('meta[name="monhegan-revision"]')?.content
        const { url, ticket } = await call('/room-ticket', 'POST', { room: id, revision })
        const next = new WebSocket(`${url}?ticket=${encodeURIComponent(ticket)}`)
        socket = next
        await new Promise((resolve, reject) => {
          let welcomed = false
          next.addEventListener('message', (frame) => {
            let event
            try {
              event = JSON.parse(frame.data)
            } catch {
              return
            }
            if (event.type === 'error' && !welcomed) return reject(new Error(event.error))
            transport.receive(event)
            if (event.type === 'welcome') {
              welcomed = true
              failures = 0
              transport.setState('connected')
              resolve()
            }
          })
          next.addEventListener('close', () => {
            if (!welcomed) reject(new Error('The room refused the connection.'))
            else if (!left && socket === next) reconnect()
          })
        })
      }

      /** After a drop: try again, waiting longer each time, and give up after a few minutes. */
      function reconnect() {
        if (left) return
        if (failures >= 8) return transport.close()
        transport.setState('reconnecting')
        const wait = Math.min(1000 * 2 ** failures, 20_000)
        failures += 1
        retry = setTimeout(() => open().catch(reconnect), wait)
      }

      const heartbeat = setInterval(() => {
        if (socket?.readyState === WebSocket.OPEN) socket.send('{"type":"here"}')
      }, HERE_EVERY_MS)

      try {
        await open()
      } catch (problem) {
        transport.close()
        throw problem
      }
      addEventListener('pagehide', () => transport.close(), { once: true })
      return room
    },
  }
}

// --- the browser-only adapter -----------------------------------------------

function connectLocally() {
  let player = local.get('local-player')
  if (!player) {
    player = { id: Math.random().toString(36).slice(2, 12), name: 'Guest', guest: true }
    local.set('local-player', player)
  }

  const store = (scope) => ({
    get: async (key) => local.get(`${scope}:${key}`),
    set: async (key, value) => local.set(`${scope}:${key}`, value),
    delete: async (key) => local.delete(`${scope}:${key}`),
    keys: async () => local.keys(`${scope}:`),
  })

  return {
    environment: 'local',
    player,
    async rename(name) {
      player = { ...player, name: String(name).trim().slice(0, 40) || player.name }
      local.set('local-player', player)
      return player
    },
    playerStore: store('player'),
    gameStore: store('game'),
    /** Rooms between tabs of this browser, speaking the same events the relay does. */
    async joinRoom(id) {
      // Every tab shares the saved player, so each takes its own id in the room, as on the platform.
      const self = { id: Math.random().toString(36).slice(2, 12), playerId: player.id, name: player.name, guest: true }
      const channel = new BroadcastChannel(`${PREFIX}room:${id}`)
      const transport = {
        send(data, to) {
          channel.postMessage({ type: 'message', from: self.id, data, to })
          return true
        },
        close() {
          clearInterval(heartbeat)
          channel.postMessage({ type: 'leave', player: self })
          channel.close()
          transport.setState('closed')
        },
      }
      const room = makeRoom(id, transport)
      transport.receive({ type: 'welcome', you: self })
      channel.onmessage = ({ data: event }) => {
        if (event.to && event.to !== self.id) return
        if (event.type === 'join' && !event.reply) {
          channel.postMessage({ type: 'join', player: self, reply: true, to: event.player.id })
        }
        transport.receive(event)
      }
      channel.postMessage({ type: 'join', player: self })
      const heartbeat = setInterval(() => channel.postMessage({ type: 'here', player: self }), HERE_EVERY_MS)
      transport.setState('connected')
      addEventListener('pagehide', () => transport.close(), { once: true })
      return room
    },
  }
}

// --- what a game imports ------------------------------------------------------

let connection

function connect() {
  connection ??= location.protocol === 'game:' ? Promise.resolve(connectLocally()) : connectToPlatform().catch(connectLocally)
  return connection
}

const viaStore = (name) => ({
  /** The saved value, or null if there is none. */
  get: async (key) => (await connect())[name].get(key),
  /** Save any JSON value. */
  set: async (key, value) => (await connect())[name].set(key, value),
  delete: async (key) => (await connect())[name].delete(key),
  /** The keys that have values. */
  keys: async () => (await connect())[name].keys(),
})

/** The current player: { id, name, guest }. */
export async function getPlayer() {
  return (await connect()).player
}

/** Change the name other players see. */
export async function setPlayerName(name) {
  return (await connect()).rename(name)
}

/** 'live' for the published game, 'test' for drafts and checkpoints, 'local' off the platform. */
export async function getEnvironment() {
  return (await connect()).environment
}

/** JSON saved for this player in this game: progress, inventory, settings. */
export const playerStore = viaStore('playerStore')

/** JSON shared by everyone in this game: a town, a high-score table. */
export const gameStore = viaStore('gameStore')

/**
 * Join a room and exchange messages with the others in it.
 * With no id, uses the `room` in the page's address (?room=abc), or 'lobby'.
 */
export async function joinRoom(id) {
  const room = id ?? new URLSearchParams(location.search).get('room') ?? 'lobby'
  return (await connect()).joinRoom(String(room))
}

/** Join a server-authoritative match defined by this revision's server/rules.json. */
export async function joinMatch(id) {
  const name = String(id ?? new URLSearchParams(location.search).get('room') ?? 'lobby')
  const host = await connect()
  if (!host.reserveMatch) throw new Error(location.protocol === 'game:' ? 'Choose Game → Play online to join the shared host.' : 'Open this game on its match host or start the exported server.')
  await import('/_platform/colyseus.js')
  let socket, snapshot, status = 'connecting', closed = false, retry
  const states = new Set(), statuses = new Set()
  const notify = value => {
    status = value
    for (const fn of statuses) fn(value)
  }
  const match = {
    get slot() { return snapshot.slot },
    get players() { return snapshot.players },
    input(data) { if (status === 'connected') socket.send('input',data) },
    onState(fn) { states.add(fn); if (snapshot) fn(snapshot.state); return () => states.delete(fn) },
    onStatus(fn) { statuses.add(fn); fn(status); return () => statuses.delete(fn) },
    leave() {
      if (closed) return
      closed = true
      clearTimeout(retry)
      socket?.leave().catch(() => {})
      removeEventListener('pagehide',match.leave)
      notify('closed')
    },
  }
  async function open() {
    const {endpoint,seat} = await host.reserveMatch(name)
    const next = await new globalThis.Colyseus.Client(endpoint).consumeSeatReservation(seat)
    next.reconnection.enabled = false
    if (closed) { await next.leave(); return }
    socket = next
    await new Promise((resolve,reject) => {
      let ready = false
      const timeout = setTimeout(() => {
        reject(new Error('The match host did not send an initial state.'))
        next.leave().catch(() => {})
      },8000)
      next.onLeave(() => {
        clearTimeout(timeout)
        if (!ready) reject(new Error('The match closed before assigning a seat.'))
        else if (!closed && socket === next) reconnect(0)
      })
      next.onMessage('snapshot',data => {
        clearTimeout(timeout)
        snapshot = data
        if (!ready) { ready = true; notify('connected'); resolve() }
        for (const fn of states) fn(data.state)
      })
      next.send('ready')
    })
  }
  function reconnect(attempt) {
    if (closed) return
    if (attempt >= 5) { match.leave(); return }
    notify('reconnecting')
    retry = setTimeout(() => open().catch(() => reconnect(attempt+1)),500 * 2 ** attempt)
  }
  await open()
  addEventListener('pagehide',match.leave,{once:true})
  return match
}
