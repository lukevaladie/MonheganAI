# MonheganAI

Run a browser game on your own domain with the same SDK and multiplayer rules it used on MonheganAI. The standalone Node server supplies guest identities, player and game saves, WebSocket rooms and authoritative Colyseus matches. One process hosts one game. You can run it on your laptop or supply your own server for internet play.

## Take your game with you

1. Open your project's **History** on MonheganAI. Choose a checkpoint and select **Export game**. Your coding agent can also request the export for you.
2. Extract the ZIP. Install Node.js 22.23.4 or later. Open a terminal beside `manifest.json`, run `npm ci`, then `npm start`.
3. Open `http://127.0.0.1:8080`. Test a save and, if the game supports multiplayer, join the same room from two browser profiles. For internet play, use a dedicated HTTPS origin with WebSocket forwarding and persistent storage for `DATA_DIR`. [Host configuration and backups](runtime/HOSTING.md)

The ZIP already contains your playable files, inspected assets, game rules, matching SDK, bundled browser client, standalone server, dependency lockfile, version manifest and license notices. It can run independently of a clone of this repository. Installation needs the npm registry or a populated local cache. Games that call external services still need those services.

Keep your editable project, original art, build scripts and dependency locks in your own Git repository. For a compiled game, attach the repository URL, source commit and build instructions to the checkpoint under **History → What changed → Editable source**. The export contains the files you sent for play. A new host creates its own player identities and saves. Hosted account records, invitations and existing player progress stay on the original service.

## Try multiplayer from this checkout

Use Node.js 22.23.4 or later. Run these commands from the root of a fresh clone.

```sh
npm ci --prefix runtime --ignore-scripts
node --test runtime/rules.test.mjs
node make-example.mjs
npm --prefix runtime/example-host start
```

Open `http://127.0.0.1:8080/?room=practice` in two browser profiles. The room link joins both players automatically. Move each paddle. To create a different room from solo practice, choose **Invite a player** and share its link. The game server decides when a goal counts. The example lives in `runtime/example-host/`. Run the last command again to restart it and keep its local saves. To run that folder elsewhere, copy it and run `npm ci` and `npm start` inside the copy.

## What you can build on

| Source | What it does |
| --- | --- |
| [Browser SDK](sdk/README.md) | Player identity, private and shared saves, relay rooms and server-authoritative matches. |
| [Standalone server](runtime/standalone.mjs) | Serves game files, handles guest access, persists saves in SQLite and connects players over WebSockets. |
| [Match engine](runtime/matches.mjs) and [rules](runtime/rules.mjs) | Run the same v1 rules used by hosted matches. The example includes working browser code and server rules. |
| [Hosting and export guide](docs/portable-games.md) | Explains the rules format, version selection and export contents. |
| [Windows shell](desktop/main.cjs) | The Electron entry point used by Windows exports. The [player guide](desktop/DESKTOP.md) explains offline saves and connecting to a matching independent host. |

Games import `/_platform/sdk.js`. A checkpoint records its compatible runtime line. An export includes the matching implementation and lockfile. Many games can share that line. Keep the ZIP for an exact copy of the code you deployed. [SDK compatibility](sdk/README.md#what-happens-when-the-platform-updates)

## Licensing and contributions

Original code, the reference game and the portable documentation in this repository use the [MIT license](LICENSE). Colyseus, Electron and other dependencies retain their upstream licenses. Game creators retain the rights to their games and assets. Keep license and attribution files when redistributing an export. For changes, include a local test of the SDK, host or example you changed. Report vulnerabilities privately to a repository maintainer.

This repository is private during release preparation. The hosted workshop, production configuration and creators' projects are maintained separately.
