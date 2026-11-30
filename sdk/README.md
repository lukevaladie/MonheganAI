# Game SDK

## What happens when the platform updates

Create a game once and keep importing `/_platform/sdk.js`. MonheganAI currently ships one SDK and multiplayer runtime, v1. Games created before version tracking enter the registry on the compatible v1 baseline. The platform did not retain a separate SDK for every earlier deployment. Each project remembers its runtime. Every saved checkpoint on that project records it automatically, including checkpoints you publish after a future default changes.

For example, if you publish a v1 game today and a year later change one level, both releases still use v1. A pinned checkpoint link opens the original level. Your published link opens the update when you choose to publish it. Downloading either checkpoint includes its matching SDK, rules runtime and dependency lockfile. The release manifest identifies the versions.

The operator maintains the supported runtime versions and the shared hosting service. One runtime can serve many games. A future breaking SDK needs a separate registered runtime before new games can use it. On a standalone host, keep the exported package and its lockfile. The game owns the format of its saved scores and progress, so a game update that changes that format must read or migrate earlier saves. Safety recalls can still disable a release.

## Using the SDK

`joinMatch()` connects independent players to a server that applies your game's rules and sends authoritative state. The export includes the SDK and a standalone host. The browser SDK, standalone server and rules engine also ship as source in the separate MonheganAI distribution. [Write and host a multiplayer match](../docs/portable-games.md)

`monhegan.js` is what a running game imports to know who is playing, save
data and join multiplayer rooms. A game can import it as a browser module with
no local SDK installation. Only `joinMatch()` loads the bundled Colyseus client.

```js
import * as monhegan from '/_platform/sdk.js'

const player = await monhegan.getPlayer()             // { id, name, guest }
await monhegan.setPlayerName('Ada')

await monhegan.playerStore.set('progress', { level: 3 })   // private to this player
const town = await monhegan.gameStore.get('town')           // shared by everyone
// each store has get(key), set(key, value), delete(key) and keys()

const room = await monhegan.joinRoom()                // the ?room= in the address, or 'lobby'
room.me                                               // you, as the others see you
room.players                                          // a Map of everyone else, by participant id
room.onJoin((someone) => {})                          // everyone there, and everyone who arrives
room.onLeave((someone) => {})
room.onMessage((data, from) => {})
room.send({ x: 10, y: 4 })                            // to everyone else
room.send({ secret: true }, { to: someone.id })       // to one participant
room.onStatus((status) => {})                         // 'connected', 'reconnecting' or 'closed'
room.leave()
```

## How it behaves

- **Players.** A member who opens a game from its workspace, and anyone
  playing a private game, arrives as their account. Everyone else, including
  a signed-in person who presses Play in the arcade, is a guest remembered by
  that browser for that game. A game learns a player ID and display name,
  never an email address.
- **Environments.** Drafts and checkpoints read and write test data. The
  published game reads and writes live data. A game cannot choose: the
  platform decides from the address it was loaded from.
- **Saved data belongs to the game, not to a version of its code.** Restoring
  an older checkpoint does not remove what players saved since.
- **Relay rooms.** With `joinRoom()`, participants exchange messages and their browsers decide the outcome.
- **Authoritative matches.** With `joinMatch()`, players send controls and render the state computed by the server from that revision's `server/rules.json`.
- **Limits.** A value is at most 64 KB of JSON; a player has up to 200 keys
  and a game 2,000. A room message is at most 16 KB, a participant may send
  90 a second, and each relay server process admits up to 32 participants
  per room. A room spanning several processes can exceed 32 in total.

## Relay rooms in more detail

- **Participants.** Everyone in a room is `{ id, playerId, name, guest }`.
  `id` belongs to one connection, so two tabs of the same person are two
  participants: key what you draw by `id`. `playerId` is the person, the same
  id `getPlayer()` gives: key what you save by that.
- **Trying it.** Open the same link in two tabs. They are two participants.
- **Which room.** `joinRoom()` with no argument uses `?room=` from the page's
  address, so one link puts everyone in the same room. People on different
  versions of a game (a draft, a checkpoint, the published game) are never in
  the same room, even with the same room name.
- **Messages can be lost.** Send the current state ("I am at 10, 4") rather
  than changes ("I moved right"), and send it again when someone joins.
  Messages that arrive before you call `onMessage` are kept for you.
- **Dropped connections.** The SDK reconnects by itself, waiting longer after
  each failure and giving up after a few minutes. While it is reconnecting,
  `send` returns false and the room is empty; when it is back, everyone joins
  again, with new ids. Someone whose connection dies without a goodbye is
  reported as having left within a minute.
- **A full room** makes `joinRoom()` reject with "This room is full."

## Authoritative matches

Both players can open the same checkpoint and room link. For an air-hockey game,
the browser sends paddle movement and draws the server's positions and score.

```js
import { joinMatch } from '/_platform/sdk.js'

const match = await joinMatch()
match.onState(state => drawRink(state)) // drawRink is the game's renderer
match.input({ move: -1 })              // move is declared in server/rules.json
```

Read `match.slot` for the assigned seat, subscribe to `match.onStatus()` for connection changes and call `match.leave()` when the player exits. The [air-hockey example](../examples/air-hockey/index.html) includes the renderer, controls and local practice mode. The [rules guide](../docs/portable-games.md#write-an-authoritative-game) describes supported operations and limits.

## Running a game somewhere else

Choose **Export game** for the playable files, inspected assets, SDK, rules and standalone Node host. The host provides its own guest identities, SQLite saves, cross-device relay rooms and Colyseus matches. A bare static site can use the SDK's browser-storage fallback and relay between tabs in the same browser. Cross-device play needs a running game service. Keep your authoring project, asset originals, build commands and lockfiles to rebuild a compiled game. A new independent installation starts its own guest identities and saves. [Independent hosting instructions](../runtime/HOSTING.md)

Choose **Export for desktop** for a Windows x64 app. Offline games use local storage under the game's Windows profile. For online play, configure the HTTPS origin of a host serving the matching checkpoint. [Windows export instructions](../docs/portable-games.md#export-a-windows-app)
