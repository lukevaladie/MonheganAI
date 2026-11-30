# Run this game on your own host

You can copy, adapt and run the included MonheganAI host and SDK with your game on the infrastructure you choose. The archive preserves your game files and remix credit. Third-party components and assets retain their own licenses.

Install Node.js 22.23.4 or later. Unzip the archive and open a terminal in the folder containing `manifest.json` and `package.json`. If `manifest.json` has `"private": true`, set `GAME_ACCESS_KEY` in the host environment before running the commands below. [Invite-only archives](#invite-only-archives)

```sh
npm ci
npm start
```

Open `http://127.0.0.1:8080`. The host serves the exported revision, creates local guest identities and saves player and game data to `data/game.sqlite`. Two browsers visiting the same host can play together when the game implements multiplayer. Give both players the same URL, including the game's `?room=…` parameter.

The game, SDK and match client run from this installation. A game that uses its own external services still needs those services at its declared origins. Installing dependencies requires access to the npm registry. After installation the host can run offline.

## Invite-only archives

Generate a random key of at least 24 characters with a password manager. On a hosted service, save it as `GAME_ACCESS_KEY` in the service's secret settings. For a local game, enter it in the terminal that will run `npm start`. In Bash, use `read -rs -p 'Game access key: ' GAME_ACCESS_KEY`, then `export GAME_ACCESS_KEY`. In PowerShell 7.1 or later, use `$env:GAME_ACCESS_KEY = Read-Host 'Game access key' -MaskInput`. Players enter the same key on the game's unlock page. Give it only to people who may play. Unlocking preserves the room in the address.

Access on this host is independent of MonheganAI accounts and invitations. Anyone who has the local key has access. Rotate the key and restart the host to revoke prior grants. A grant expires after 12 hours. To assign individual accounts or roles, put an identity-aware proxy in front of the entire origin, including WebSocket upgrades, and restrict direct access to the Node listener. Keep the archive itself private. Someone who downloads the files can read them.

## Publish the host

Use one dedicated HTTPS origin per installation. Put a TLS reverse proxy in front of the Node process. Set `PUBLIC_ORIGIN` to the full browser-facing origin, such as `https://game.example.org`. The proxy must preserve the original `Host` header and pass WebSocket upgrades. Leave the listener at `127.0.0.1` for a proxy on the same machine. For a container network, set `HOST` and `PORT` to the address and port that the proxy should reach.

The host exposes only files under `public/`. Server rules, the archive manifest, `runtime/` and saves belong outside that directory. The game's content policy allows its own origin, the local room service and the external service origins recorded in the manifest. Private games disable framing. Keep each independent game on a dedicated origin so browser storage and access credentials stay isolated.

Single-process relay rooms use the SDK's existing `joinRoom()` API. Games with `server/rules.json` can additionally run authoritative Colyseus matches. The host starts this engine on a private loopback port and issues a short-lived seat to the current browser session. The public WebSocket proxy accepts connections for those seats. Run one Node process per game. Restarting ends active rooms.

## Keep player saves

`DATA_DIR` selects the installation's private data directory. Point it at persistent storage when hosting in a container. Keep the same data directory and game slug when upgrading the game files. For a consistent offline backup, stop the host and copy the entire data directory, including any SQLite journal files. Restore it with the host stopped. The directory contains saves and the installation's guest signing key. Protect it like a credential.

Guest sessions, player names and future saves belong to this installation. Platform logins, play counts and invitations are managed by their original platform.
