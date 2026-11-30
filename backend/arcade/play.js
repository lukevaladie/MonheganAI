// Loaded only by published HTML. IndexedDB serializes first input from simultaneous tabs.
(() => {
  if (window.top !== window.self) return
  const game = Number(document.currentScript.dataset.game)
  const idle = 30 * 60 * 1000
  let dbPromise
  let lastWrite = 0
  let confirmed = ''
  let pending = ''

  function openDatabase() {
    if (!dbPromise) {
      dbPromise = new Promise((resolve, reject) => {
        const req = indexedDB.open('monhegan-public-plays', 1)
        req.onupgradeneeded = () => req.result.createObjectStore('sessions')
        req.onsuccess = () => resolve(req.result)
        req.onerror = () => reject(req.error)
      })
    }
    return dbPromise
  }

  function sessionAt(previous, now) {
    const session = previous && now - previous.lastInput < idle ? previous.session : crypto.randomUUID()
    return { session, lastInput: now }
  }

  async function touch(now) {
    const db = await openDatabase()
    return new Promise((resolve, reject) => {
      const tx = db.transaction('sessions', 'readwrite')
      const store = tx.objectStore('sessions')
      const read = store.get(game)
      let current
      read.onsuccess = () => {
        current = sessionAt(read.result, now)
        store.put(current, game)
      }
      tx.oncomplete = () => resolve(current.session)
      tx.onabort = () => reject(tx.error)
    })
  }

  async function input(event) {
    if (!event.isTrusted || document.visibilityState !== 'visible') return
    if (event.type === 'keydown' && (event.ctrlKey || event.metaKey || event.altKey ||
        ['F5', 'Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Tab', 'Escape'].includes(event.key))) return
    if (event.type === 'pointerdown' && event.button !== 0) return
    const now = Date.now()
    // Keep writes off the hot path for games with rapid input.
    if (now - lastWrite < 1000) return
    lastWrite = now
    let session
    try {
      session = await touch(now)
    } catch {
      // Some browsers restrict IndexedDB. A tab-scoped session still survives reload.
      try {
        const key = 'monhegan-public-play:' + game
        const current = sessionAt(JSON.parse(sessionStorage.getItem(key)), now)
        sessionStorage.setItem(key, JSON.stringify(current))
        session = current.session
      } catch {
        return
      }
    }
    if (confirmed === session || pending === session) return
    pending = session
    try {
      const response = await fetch('/_platform/play', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ game, session }), keepalive: true, credentials: 'omit',
      })
      if (response.ok) confirmed = session
    } catch {
      // Further input retries with the same session id if a response was lost.
    } finally {
      pending = ''
    }
  }

  addEventListener('pointerdown', input, { capture: true, passive: true })
  addEventListener('keydown', input, { capture: true, passive: true })
})()
