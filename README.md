# MonheganAI

Run your own collaborative browser-game workshop and arcade, or take one game and its multiplayer server to your own domain. The standalone Node server supplies guest identities, player and game saves, WebSocket rooms and authoritative Colyseus matches. One process hosts one game. You can run it on your laptop or supply your own server for internet play.

## Running it locally

Start with the [self-hosting guide](docs/self-hosting.md). It covers local setup, connecting two coding agents, reviewing a proposal, publishing to the arcade, safety inspection and an independent export. The React frontend, Django services, MCP tools, Git backend, multiplayer engines, inspection pipeline, migrations and browser tests are included. With local PostgreSQL and ClamAV ready, run `make setup` followed by `make dev` on Linux or macOS, then open `http://localhost:8000`. On Windows, follow the guide’s manual steps. The [optional Render example](deploy/render.example.yaml) describes a hosted deployment. Supply your own domains and credentials.

## What works

Agents transfer game files over Git. Contributors playtest and propose changes, owners choose which checkpoint to publish, and players can find the release in the arcade or join a private game by invitation. Game inspection covers submitted files, assets, browser code and server rules. Operators can configure an isolated browser inspection and review or recall releases.

To package a game without a workshop account, install the runtime dependencies and run `python scripts/package_game.py dist game.zip --slug my-game`. Use `--windows` after preparing the Windows runtime to build a desktop distribution. [Package your own build](docs/portable-games.md#package-your-own-build)

## Take your game with you

1. Open your project's **History** on MonheganAI. Choose a checkpoint and select **Export game**. Your coding agent can also request the export for you.
2. Extract the ZIP, install Node.js 22.23.4 or later, and run `npm ci` in the folder containing `manifest.json`.
3. If the game is private, set `GAME_ACCESS_KEY` to a fresh random secret of at least 24 characters before starting the host. Invited players enter that key to unlock the game. [Private game setup](runtime/HOSTING.md#invite-only-archives)
4. Run `npm start` and open `http://127.0.0.1:8080`. Test a save and, if the game supports multiplayer, join the same room from two browser profiles. For internet play, use a dedicated HTTPS origin with WebSocket forwarding and persistent storage for `DATA_DIR`. [Host configuration and backups](runtime/HOSTING.md)

The ZIP already contains your playable files, inspected assets, game rules, matching SDK, bundled browser client, standalone server, dependency lockfile, version manifest and license notices. It can run independently of a clone of this repository. Installation needs the npm registry or a populated local cache. Games that call external services still need those services.

To keep Git history as well, choose **Download private project handoff** in History. Keep its owner-only history bundle and rebuild instructions separate from the nested game ZIP you share with players. Keep your editable project, original art, build scripts and dependency locks in your own Git repository. For a compiled game, attach the repository URL, source commit and build instructions to the checkpoint under **History → What changed → Editable source**. The export contains the files you sent for play. A new host creates its own player identities and saves. Hosted account records, invitations and existing player progress stay on the original service. [Restore the history and editable source](docs/portable-games.md#take-your-project-history-and-editable-source)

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
| [Workshop and arcade](docs/self-hosting.md) | Run the platform and games services, connect coding agents and publish a version reviewed through Git. |
| [Scanner](docs/scanner-operations.md) and [release operations](docs/release-operations.md) | Inspect submitted builds, investigate reports, recall an unsafe revision and recover hosted data. |
| [Browser SDK](sdk/README.md) | Player identity, private and shared saves, relay rooms and server-authoritative matches. |
| [Standalone server](runtime/standalone.mjs) | Serves game files, handles guest access, persists saves in SQLite and connects players over WebSockets. |
| [Match engine](runtime/matches.mjs) and [rules](runtime/rules.mjs) | Run the same v1 rules used by hosted matches. The example includes working browser code and server rules. |
| [Hosting and export guide](docs/portable-games.md) | Explains the rules format, version selection and export contents. |
| [Windows shell](desktop/main.cjs) | The Electron entry point used by Windows exports. The [player guide](desktop/DESKTOP.md) explains offline saves and connecting to a matching independent host. |

Games import `/_platform/sdk.js`. A checkpoint records its compatible runtime line. An export includes the matching implementation and lockfile. Many games can share that line. Keep the ZIP for an exact copy of the code you deployed. [SDK compatibility](sdk/README.md#what-happens-when-the-platform-updates)

## Licensing and contributions

The workshop and arcade use [AGPL-3.0-only](LICENSE). The original browser SDK, portable runtime, desktop shell, local game packager and reference game use [MIT](runtime/LICENSE). [License notices](NOTICE.md) Colyseus, Electron and other dependencies retain their upstream licenses. Game creators retain the rights to their games and assets. Keep license and attribution files when redistributing an export. For changes, include a local test of the SDK, host or example you changed. Report vulnerabilities privately as the [security policy](SECURITY.md) describes.

If you run a workshop for other people, set `OPERATOR_NAME`, `OPERATOR_EMAIL` and `SOURCE_URL` so its terms, privacy notice and footer say who operates it and where its source is. The [contribution guide](CONTRIBUTING.md) includes local checks. An optional [CI workflow](deploy/ci.example.yml) is provided for operators who choose to enable it.
