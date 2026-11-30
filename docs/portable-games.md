# Host a match and take it elsewhere

From a browser game folder, ask your connected agent to add two-player air hockey and share a room link. The agent can call `get_multiplayer_example` for a complete example. It sends the browser files and `server/rules.json` in one Git checkpoint. After inspection, two players can open the same room link in separate browsers. The example also offers local practice for one player.

## Write an authoritative game

Import `joinMatch` from `/_platform/sdk.js`. Calling it with no arguments reads the room from the address. Send only the current player's controls with `match.input({move: direction})`. Render the state received through `match.onState(state => draw(state))`. The server assigns each player a zero-based `match.slot` and runs collisions, turns and scoring. The SDK requests a fresh seat after a connection drops. If another player stays in the room, a returning player can reclaim their seat for 20 seconds.

The version 1 rules format supports 2–8 seats, 1–30 ticks per second, up to 64 numeric state fields and 12 inputs. Each input declares its minimum and maximum. State and inputs must be finite numbers within ±1 billion. A tick runs once two players are present. Inputs are applied in seat order, once per tick. Later inputs from a seat replace earlier inputs within the same tick.

`onInput` and `onTick` contain ordered assignments and conditions. An assignment such as `{"set":"score","value":["+","state.score",1]}` updates the declared state. A condition has an `if` expression, a `then` list and an optional `else` list. Expressions support numeric constants, state fields, arithmetic, comparisons, min, max, abs, and, and or. Input handlers can also read the assigned seat and declared input fields. The inspector compiles the rules before play and reports invalid fields, operations or limits. The rules run as bounded data inside Colyseus. For games that exchange messages between clients, the existing `joinRoom` API remains available.

See the [air-hockey browser game](../examples/air-hockey/index.html) and its [server rules](../examples/air-hockey/server/rules.json).

## Download and run a checkpoint

Ask your agent to export the checkpoint, or choose **Export game** in the workspace history. The owner receives a ZIP containing the playable Git files, that revision’s inspected assets, server rules, browser SDK, standalone Node host, dependency lockfile and attribution. A game built from another toolchain will contain the files the creator sent to MonheganAI. Keep the original local project for its editor files and build tools. To share a reproducible build, open **History → What changed → Editable source** and attach the repository URL, full commit and build instructions. Grant collaborators read access at your Git provider. Anyone with source access to the game can read the reference. An export contains the matching playable runtime. [SDK versions](../sdk/README.md#what-happens-when-the-platform-updates)

Unzip it into a new folder, install Node.js 22.23.4 or later and run `npm ci`. For a private export, set `GAME_ACCESS_KEY` to a fresh random secret of at least 24 characters. Run `npm start` and open `http://127.0.0.1:8080`. After installing dependencies, a game using the included services can run with MonheganAI unreachable. Games that declare external APIs still need those services. A public host needs a dedicated HTTPS origin and WebSocket forwarding. [Private game setup](../runtime/HOSTING.md#invite-only-archives)

The independent host supplies guest identity, player and game saves, relay rooms and authoritative matches. Each installation starts with its own player data and access settings. Keep its SQLite data directory across deployments. The ZIP includes [hosting instructions](../runtime/HOSTING.md).

## Export a Windows app

Ask your coding agent to export a particular checkpoint for Windows, or select **Export for desktop** in the workspace history. Extract the entire Windows x64 ZIP and open **Game.exe**. The package includes Electron, the playable files, inspected assets, SDK and attribution. Players can run the game without installing Node. Offline saves use a Windows app-data profile shared by later exports of the same project.

Leave the shared service address empty for an offline game. To offer multiplayer with browser players, enter the HTTPS origin of the matching game host. On the managed service, use the pinned checkpoint's origin. On an independent host, run the server ZIP for the same checkpoint with HTTPS and WebSocket forwarding. The desktop app starts offline. Choosing **Game → Play online** checks the host’s game and revision before opening its online game. The built-in player and game stores then use that service. An online game that relies on other external services still needs them. The build-identity endpoint must be accessible to the desktop session.

Owners may distribute their Windows folder directly. Downloading a private game gives the recipient an offline copy. Keep its ZIP within the intended audience. The archive includes the runtime licenses and [player instructions](../desktop/DESKTOP.md).

## Package your own build

Install Python 3.11 or later, Node.js 22.23.4 or later and the locked runtime dependencies with `npm ci --prefix runtime --ignore-scripts`. Point the packager at a dedicated browser build folder containing `index.html`, local assets and optional `server/rules.json`. Keep the output outside the build folder.

```sh
python scripts/package_game.py dist game.zip --slug my-game --name "My Game"
```

Extract the ZIP and follow HOSTING.md. Keep the slug stable across releases. The packager validates the server rules, includes the SDK, locked runtime dependencies list and upstream client notices, and generates a revision from the build contents and metadata. Use `--private` for a standalone host with an access key. Declare external services with a separate `--allow-origin` per HTTPS/WSS origin. Locally packaged games have not gone through workshop safety inspection.

For a Windows app, run `python desktop/prepare.py`, then use the same command with a new output ZIP and `--windows`. Add `--online-origin https://game.example.org` to connect to the matching standalone build. Offline saves persist across locally packaged releases with the same slug and Windows profile. Existing hosted Windows exports use a separate profile identifier.

## Take your project history and editable source

An owner can choose **History → Download private project handoff** or ask their agent to call `export_project_handoff`. The owner archive contains the selected playable release and its inspected assets in `game.zip`, the project’s reachable committed history in `history.bundle`, and the recorded editable-source repository, commit and rebuild instructions in `project.json`. The source link is optional. Keep the owner archive private. Distribute the nested game separately.

Run `git clone history.bundle restored-game` to work on the hosted Git files, or use `git clone --mirror history.bundle restored-game.git` to keep all refs. The archive's README identifies the exact checkpoint tag. For an external authoring repository, clone it with your own credentials and check out the commit in `project.json`. To keep an offline copy, mirror that repository and run `git -C authoring.git bundle create ../authoring.bundle --all`. Verify the recorded commit is reachable and keep the bundle beside the handoff. Back up Git LFS objects and submodule repositories individually when the authoring project uses them. Existing hosted player identities and saves stay with the original installation.

## Verify an export

Open the exported game from its own host in two separate browser profiles. For multiplayer, give both players the same revision and room. Move both players and compare the score. Save progress, restart the host with the same data directory and reopen the game in the original profile. Check the browser network panel for any game-specific services you still need to provide.
