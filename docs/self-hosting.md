# Run your own MonheganAI workshop

The platform service serves the React workshop, Git endpoint, coding-agent tools, arcade and relay. The games service serves each game on an isolated origin. Both services use the same PostgreSQL database, asset storage and signing key. The standalone server in a game export is an alternative for hosting just that game.

## Start a local workshop

Install Git, Python 3.13, Node.js 22.23.4 or later, and PostgreSQL 17. Have a local PostgreSQL role that can create the workshop database. Start a private ClamAV daemon with current signatures on loopback port 3310. The [scanner guide](scanner-operations.md#local-verification) includes the local container command.

On Linux or macOS with Bash and Make, run `make setup`, then `make dev` from the root. If PostgreSQL needs credentials or a different database, create that database and set its connection string in `.env` first. On Windows or for a manual install:

1. Create a virtual environment with `python -m venv .venv` and activate it. Install `pip install -r backend/requirements.txt`.
2. Run `npm ci --prefix runtime --ignore-scripts`, `npm ci --prefix frontend`, and `npm --prefix frontend run build`.
3. Copy `.env.example` to `.env`. Set `DATABASE_URL` to your local database and run `python backend/manage.py migrate`.
4. Open two activated terminals in `backend/`. Start the workshop with `daphne -b 127.0.0.1 -p 8000 config.asgi:application`. In the second terminal, set `DJANGO_SETTINGS_MODULE=config.settings_games` (PowerShell: `$env:DJANGO_SETTINGS_MODULE='config.settings_games'`) and start the game host with `daphne -b 127.0.0.1 -p 8001 config.asgi:application`.

Open `http://localhost:8000` and register. Direct game links use subdomains of `games.localhost:8001`. Local development stores assets in `backend/asset-store/`, sends revisions through inline inspection and permits local authors to test without a mail provider. To exercise offline Chromium inspection locally, build the inspector image and set `BROWSER_CHECK_MODE=docker`. The default development mode skips that browser check.

## Make and publish a game together

1. Both creators sign in to their own accounts. Open **Connect an agent** on your workshop and use its displayed MCP address. A desktop or terminal client running on the same machine can use `http://localhost:8000/mcp`. An agent running remotely needs a reachable HTTPS workshop.
2. Ask the first agent to send a browser-ready game. Once inspection passes, invite the second creator as a contributor. Their agent can submit a checkpoint or a proposal. The owner opens the proposal, plays the revision, reviews the diff and accepts it.
3. Publish the accepted checkpoint and enable the arcade listing. Open it from a separate browser session. To leave the workshop, choose **History → Download private project handoff**. Extract the nested `game.zip` and run `npm ci` there. If the game's manifest has `"private": true`, set `GAME_ACCESS_KEY`. Run `npm start` to play on the new server. [Private game setup](../runtime/HOSTING.md#invite-only-archives)
4. To build later releases directly from your own files or distribute a Windows app, follow the [local packaging instructions](portable-games.md#package-your-own-build).

## Set up the first administrator

After migrations finish, open a trusted shell on the platform service. On Render, use **workshop-platform → Shell**. For a local installation, activate the workshop's Python environment. From the repository root, use the platform's database settings and choose the command for your account.

- To create a new administrator, run `python backend/manage.py createsuperuser` and follow the prompts. Choose a lowercase username for workshop sign-in.
- To use your existing workshop account, run `python backend/manage.py promote_admin YOUR_USERNAME`, substituting your username, and enter your workshop password at the prompt.

Sign in to your workshop as that user and open **Admin** in the main navigation, or visit `/operator` on the workshop domain. The overview shows account and game counts.

## Operate an internet-facing workshop

Use separate registrable domains for the workshop and untrusted games. Terminate HTTPS and forward WebSocket upgrades on both services. Route the wildcard games domain to the games service. Give every installation its own database, signing secret, storage and mail settings. Production uses `DEBUG=0`, requires publisher verification, and requires an isolated browser inspection mode.

For your own Render installation, select `deploy/render.example.yaml` as the Blueprint path from the MonheganAI source checkout. VibeArcade maintainers can find the same example at `packaging/portable/render.example.yaml`. It defines the platform, games service, database, scan workflow and maintenance cron. Review service names and paid plans, supply your own verified sender, moderation inbox, private bucket and keys, and configure your custom domains. The platform's workflow-dispatch credential and the scanner's sandbox credential have different permissions. Set both in your own workspace. Follow the [scanner setup](scanner-operations.md) and [recovery and moderation guide](release-operations.md) before opening registration. Other hosts can run the same services and use a private inline scanner with ClamAV and isolated Docker browser checks.

Run `python desktop/prepare.py` to enable Windows exports. A self-hosted game needs neither a workshop installation nor a mail provider. Keep persistent game data under the standalone host's `DATA_DIR`. [Game hosting](../runtime/HOSTING.md)

## Rehearse the installation

Install Playwright with `pip install playwright==1.65.2` and `python -m playwright install chromium`. On Windows, `JOURNEY_BROWSER=msedge` selects installed Edge. With the runtime dependencies and frontend built, set `QA_POSTGRES_URL` to a disposable **local** PostgreSQL administrator connection, start ClamAV, put matching `pg_dump` and `pg_restore` on PATH and run `python scripts/verify_release.py` from a Git clone.

The rehearsal creates and drops its own databases. It connects two MCP clients, playtests and accepts a proposal, lists the release, retrieves its owner handoff, restores its Git history and plays that same game in two browsers with other origins blocked. It separately tests authoritative matches, asset snapshots, saved data and database recovery. Run `python scripts/verify_desktop_export.py --help` for Windows offline upgrade and online multiplayer checks. The release rehearsal runs locally. Enabling hosted CI is optional.
