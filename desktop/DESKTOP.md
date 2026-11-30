# Play on Windows

Extract the entire ZIP into a folder and double-click **Game.exe** on 64-bit Windows. Keep the adjacent runtime files with the executable. The app opens the bundled game offline. It needs no Node installation and starts no local server.

Use **Game → Play online** when the creator has configured a shared HTTPS game service. This opens the matching revision on that service. Use the game’s invite control or start a room and share its link with a browser player. **Game → Play offline** returns to the installed files. Ctrl+Shift+O and Ctrl+Shift+L switch modes. Online play requires a running service and a matching revision. The server's own identity, access and save settings apply there.

The offline game’s browser storage lives in your Windows application data under `MonheganAI/Games/`. An updated export of the same project reuses that profile. To update, close the game, extract the newer ZIP into a fresh folder and launch its Game.exe. Keep the application data directory to retain progress. Games must implement saving for progress to survive a restart.

The creator can distribute this folder directly. Electron and Chromium notices travel with the executable. The included credits identify the project, revision and original creator. Store submission and code signing are separate steps for the creator.

## Maintain your own Windows build

In a Windows export, `resources/app/` holds the Electron entry point, `package.json`, `game.json` and the playable `public/` directory. The separate MonheganAI source distribution includes the original shell and `desktop/prepare.py`. Run that script with Python 3.11 or later to download and checksum the matching Electron runtime. To rebuild the exported app, extract the prepared template into a fresh directory, copy your exported `resources/app/` and `source/` into it, and keep the upstream license files. Preserve `profile` in `game.json` across updates so players can reuse their offline saves. To point online play to your own service, set `onlineOrigin` to the HTTPS origin serving that revision.
