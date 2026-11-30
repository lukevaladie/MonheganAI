// Published games share play sessions across tabs on their own origin.
(() => {
  if (window.top !== window.self) return
  const game = Number(document.currentScript.dataset.game)
  const idle = 30 * 60 * 1000
  const activeWindow = 30 * 1000
  let database
  let lastInput = 0
  let lastSample = 0
  let lastSent = 0
  let currentSession = ''
  let timer

  function openDatabase() {
    if (!database) {
      database = new Promise((resolve, reject) => {
        const req = indexedDB.open('monhegan-public-plays', 1)
        req.onupgradeneeded = () => req.result.createObjectStore('sessions')
        req.onsuccess = () => resolve(req.result)
        req.onerror = () => reject(req.error)
      })
    }
    return database
  }

  async function update(change) {
    try {
      const db = await openDatabase()
      return await new Promise((resolve, reject) => {
        const tx = db.transaction('sessions', 'readwrite')
        const store = tx.objectStore('sessions')
        const read = store.get(game)
        let next
        read.onsuccess = () => {
          next = change(read.result)
          if (next) store.put(next, game)
        }
        tx.oncomplete = () => resolve(next)
        tx.onabort = () => reject(tx.error)
      })
    } catch {
      const key = 'monhegan-public-play:' + game
      const next = change(JSON.parse(sessionStorage.getItem(key)))
      if (next) sessionStorage.setItem(key, JSON.stringify(next))
      return next
    }
  }

  async function sample(now, input, flush = false) {
    const start = lastSample
    const end = Math.min(now, lastInput + activeWindow)
    const previousSession = currentSession
    lastSample = now
    if (input) lastInput = now
    try {
      const state = await update(previous => {
        const expired = !previous || now - previous.lastInput >= idle
        if (!input && (expired || previous.session !== previousSession)) return null
        const session = expired ? crypto.randomUUID() : previous.session
        const browser = previous?.browser || crypto.randomUUID()
        const through = previous?.through || 0
        // Count each visible, recent-input interval once even when two tabs overlap.
        const elapsed = !expired && start && session === previousSession ? Math.max(0, end - Math.max(start, through)) : 0
        return { session, browser, lastInput: input ? Math.max(now, previous?.lastInput || 0) : previous.lastInput,
          through: Math.max(through, now), activeMs: (expired ? 0 : previous.activeMs || 0) + elapsed }
      })
      if (!state) return
      const first = state.session !== currentSession
      currentSession = state.session
      if (!first && !flush && now - lastSent < activeWindow) return
      lastSent = now
      const response = await fetch('/_platform/play', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'omit', keepalive: true,
        body: JSON.stringify({ game, session: state.session, browser: state.browser, seconds: Math.floor(state.activeMs / 1000) }),
      })
      if (!response.ok) lastSent = 0
    } catch {
      lastSent = 0
    }
  }

  function stop() {
    clearInterval(timer)
    timer = undefined
  }

  function input(event) {
    if (!event.isTrusted || document.visibilityState !== 'visible') return
    if (event.type === 'keydown' && (event.ctrlKey || event.metaKey || event.altKey ||
        ['F5', 'Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Tab', 'Escape'].includes(event.key))) return
    if (event.type === 'pointerdown' && event.button !== 0) return
    const now = Date.now()
    if (now - lastInput < 1000) return
    void sample(now, true)
    if (!timer) timer = setInterval(() => {
      const tick = Date.now()
      const idleNow = tick - lastInput >= activeWindow
      void sample(tick, false, idleNow)
      if (idleNow) stop()
    }, 10000)
  }

  function leave() {
    if (timer) void sample(Date.now(), false, true)
    stop()
    lastInput = lastSample = 0
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden) leave() })
  addEventListener('pagehide', leave)
  addEventListener('pointerdown', input, { capture: true, passive: true })
  addEventListener('keydown', input, { capture: true, passive: true })
})()
