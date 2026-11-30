import http from 'node:http'
import { Room, Server, matchMaker } from '@colyseus/core'
import { WebSocketTransport } from '@colyseus/ws-transport'
import { compileRules } from './rules.mjs'

const listings = new Map()
class GameMatch extends Room {
  static onAuth() { throw new Error('Reserve a seat from the game first.') }
  onCreate({key,rules}) {
    this.key = key
    this.logic = compileRules(rules)
    this.maxClients = rules.players
    this.seatReservationTimeout = 10
    this.setPrivate()
    this.slots = Array(rules.players).fill(null)
    this.onMessage('ready', client => this.snapshot(client))
    this.onMessage('input', (client,input) => {
      const slot = this.slots.findIndex(s => s?.client === client)
      if (slot < 0) return
      // Apply at most one input per seat per simulation step.
      this.slots[slot].input = input
    })
    this.maxMessagesPerSecond = 90
    this.setSimulationInterval(() => {
      if (this.clients.length < 2) return
      this.slots.forEach((slot,i) => {
        if (slot?.client && slot.input !== undefined) {
          this.logic.input(this.logic.state,slot.input,i)
          delete slot.input
        }
      })
      this.logic.tick(this.logic.state)
      for (const client of this.clients) this.snapshot(client)
    }, 1000/rules.tickRate)
  }
  onJoin(client) {
    const subject = client.auth.subject
    let seat = this.slots.findIndex(s => s?.subject === subject)
    if (seat === -1) seat = this.slots.findIndex(s => !s || (!s.client && Date.now() >= s.until))
    if (seat === -1 || this.slots[seat]?.client) throw new Error('This match has no available seat.')
    this.slots[seat] = {subject,client}
  }
  snapshot(client) {
    if (client.ref.bufferedAmount > 128 * 1024) {
      client.leave(4008, 'Connection is too slow to receive match updates.')
      return
    }
    const slot = this.slots.findIndex(s => s?.client === client)
    if (slot >= 0) client.send('snapshot',{slot,state:this.logic.state,players:this.clients.length})
  }
  onLeave(client) {
    const slot = this.slots.find(s => s?.client === client)
    if (slot) { slot.client = null; slot.until = Date.now()+20000; delete slot.input }
    for (const other of this.clients) this.snapshot(other)
  }
  onDispose() { listings.delete(this.key) }
}

export async function startMatches(port=0) {
  const transport = new WebSocketTransport({server:http.createServer(), maxPayload:4096, perMessageDeflate:false})
  const server = new Server({transport,greet:false,gracefullyShutdown:false})
  server.define('game',GameMatch)
  await server.listen(port,'127.0.0.1')
  return {port:transport.server.address().port, async reserve({scope,room,subject,rules,publisher=scope,roomLimit=12}) {
    if (typeof scope !== 'string' || typeof subject !== 'string' || !/^[\w-]{1,60}$/.test(room)) throw new Error('Invalid match identity.')
    const key = JSON.stringify([scope,room])
    if (!listings.has(key)) {
      if (listings.size >= 64 || [...listings.values()].filter(x => x.publisher === publisher).length >= roomLimit) throw new Error('All match rooms are busy. Try again shortly.')
      compileRules(rules)
      const pending = matchMaker.createRoom('game',{key,rules})
      listings.set(key,{publisher,pending})
      pending.catch(() => listings.delete(key))
    }
    const listing = await listings.get(key).pending
    return matchMaker.reserveSeatFor(listing,{}, {subject})
  }, close:() => server.gracefullyShutdown(false)}
}
