# Publication and recovery

## Before sharing the first game

1. Deploy the scanner and establish its isolated browser image first. Configure the verified sending domain and a monitored moderation mailbox. Confirm a real publisher receives a verification link, can accept the publisher terms, and can complete the getting-started guide.
2. Inspect a small game with a root index and an intentionally incomplete candidate with a missing local script. Only the healthy candidate should be playable. Check a second browser and the latest public link after a failed update.
3. Follow a direct game link and use its Report game link. Also try reporting from the platform footer and from the link beside a copied embed. Submit a report and confirm it reaches the operator. Check the private admin report, recall a disposable revision, then verify the game host, pinned URLs and new multiplayer admissions enforce the recall.
4. Confirm a full restore of the database, hash-verified asset snapshots, and a live save into an isolated environment. Set `OPERATOR_NAME` and `OPERATOR_EMAIL`, then read the terms and privacy pages as a visitor would. Have the terms, the minimum age and the copyright complaint procedure reviewed for the places you operate in before opening registration.

## Publisher and safety email

The platform sends publisher verification, password resets and moderation alerts through Resend. Verify the domain in `DEFAULT_FROM_EMAIL` with the DNS records shown for that domain in Resend. Keep existing mail records for the root domain and other senders intact. Set `RESEND_API_KEY` to a sending key for the verified domain and `MODERATION_EMAIL` to the monitored inbox. The maintenance cron inherits these settings from the platform service.

When adding an MX record, Squarespace can remove its Email Security preset automatically. In the production zone, the original root SPF, `_dmarc` and `_domainkey` policies are custom TXT records. Compare the authoritative DNS answers with the original values after editing mail settings. Resend’s sender SPF belongs on `send`, and its signing key belongs on `resend._domainkey`.

Before opening registration to outside creators, request a verification link from a test account and follow it. Submit a clearly labeled test safety report from a game page. Check that the report appears in admin, that Resend reports delivery, and that the operator receives the message. The link in the alert opens the report in admin. If delivery fails, the saved report remains there and the maintenance job retries it.

On November 29, 2026, publisher verification, a player report and a scan alert reached the monitored inbox with SPF, DKIM and DMARC passing. Publisher verification and terms acceptance were confirmed on a real account. The production DNS zone retained its root SPF and original DMARC and default DKIM protections alongside the Resend records. A verified publisher needs separate staff permissions to triage or act on a report.

## Recovery

PostgreSQL contains accounts, Git objects and refs, reviews, source references, invitations, save data and release history. Asset uploads and the exact approved snapshots are separate in R2. Protect backups as private player and creator data. Preserve the platform signing key in the host's secret store if existing grants must survive recovery.

Use `pg_dump` and `pg_restore` from the production server’s PostgreSQL major version (17 for this Blueprint). Take a consistent database backup using Render recovery or `pg_dump -Fc`. Retain the entire private object prefix, including every `.checked/<digest>` object. Coordinate snapshots with writes or enable retention covering the database backup time so deletions cannot race the copy. Restore to a new database and private bucket first. Verify the stored revision, compare every approved asset's SHA-256, open a published game, load a saved score and join a two-browser room before switching traffic. Existing open sockets reconnect after a host restart.

The release rehearsal creates two disposable local databases, clones a clean source checkout, tests creator collaboration and exports, restores a PostgreSQL dump and sealed files, then launches multiplayer against the restored database. Run with `QA_POSTGRES_URL` pointing to a local role with CREATEDB, the project Python environment, built frontend, installed runtime dependencies, PostgreSQL client tools and Playwright Chromium. Set `JOURNEY_BROWSER=msedge` to use installed Edge on Windows.

```sh
python scripts/verify_release.py
```

Owner project handoffs contain a Git bundle and an approved checkpoint's standalone game ZIP. Treat the handoff as private source material, including unpublished branch history. Verify the selected tag and editable-source record after a restore. Database and asset-store backups retain their separate role in recovering all hosted data.

## Compatibility and scale

When upgrading to revocable player tokens, signed-in players can reopen a public game from its workshop project to resume their existing saves. This issues a fresh account handoff. Existing guest tokens continue to open their saves.

Project creation selects the default runtime. When a checkpoint is saved or pushed, it records the project runtime, requested endpoints and asset IDs. Inspection records the exact asset digests. Hosted play, rules validation and exports resolve the checkpoint through the runtime registry. The production database migration assigns existing projects and receipts to v1.

To add a breaking runtime, preserve the registered v1 files and lockfile, install dependencies for each supported line on the game host, scanner and exporter, then register the new runtime and protocol together. Run the v1 fixture, room, export and save/restore tests against the shared services. Change the new-project default after both versions pass. Provide a tested opt-in migration before moving an existing project to a new runtime. Game authors retain a reader or migration for their own saved data.

The production Blueprint uses one platform process and one game-host process. Relay and authoritative rooms each enforce a per-publisher cap inside their process. The caps are independent. Before adding replicas, move admission counts to shared storage, and route authoritative seats to the process that owns the room. Player progress persists across process restarts. Active matches are transient.

Account → Hosting limits shows usage across all games created by the publisher. The defaults are 5 games, 2 additional collaborators per game, 100 MiB of storage, 50 upload operations per UTC day, 10 new build inspections per UTC day and 40 per calendar month. Each creator can host 2 relay rooms and 2 server-run matches at once. Reusing an existing inspection does not consume another allowance. Editing invites reserve places until accepted or withdrawn. Player invites do not use a collaborator place. Existing games, memberships and issued invitations remain valid when an operator lowers a limit.

#### Assigning hosting plans

All creators start with the installation defaults. To add a plan, open **Platform administration → Users → Manage hosting plans → Add**, name it and enter only the allowances you want to override. For example, enter 12 hosted games and leave the other fields blank to keep their defaults. A zero explicitly allows none of that resource. Relay rooms and server-run matches can have different allowances.

In **Platform administration → Users**, select a creator, click **Edit hosting plan**, choose the plan under **Publishing**, and save. The next request uses the new allowances for that creator's games, including work done by collaborators. Editing a plan updates everyone assigned to it. Clear a creator's plan to restore the defaults. Switching plans preserves usage, games, editing invitations and active rooms. A lower allowance takes effect on the next request for more capacity. Plans in use are protected from deletion. These changes take effect without a deployment.

For installation defaults, set `PUBLISHER_GAMES`, `PROJECT_COLLABORATORS`, `PUBLISHER_STORAGE_BYTES`, `PUBLISHER_DAILY_UPLOADS`, `PUBLISHER_DAILY_SCANS`, `PUBLISHER_MONTHLY_SCANS` and `PUBLISHER_ROOMS` consistently across services. Storage includes retained Git objects, registered assets and distinct sealed copies.

Monthly traffic estimates count successful game-origin response bodies and outgoing multiplayer payloads. They exclude browser cache hits, response headers and network overhead. The hourly maintenance job emails the operator when a creator reaches 1 GiB in a UTC month. `PUBLISHER_TRAFFIC_ALERT_BYTES` controls this installation-wide notification and zero disables it. Play continues at the threshold. Workflow and browser VM compute have separate monthly budgets and alert at 80%.

Git objects and saves share one database. Set `DATABASE_STORAGE_BYTES` to the size of its disk. Uploads, pushes and new saves pause at 80% of it, so sign-in, play and moderation keep working while you add room. The hourly maintenance job also removes Git objects nothing refers to.

Saves made through the SDK are limited to 1 MiB for each player in a game (`STORE_PLAYER_BYTES`), 8 MiB for a game’s shared values (`STORE_SHARED_BYTES`) and 64 MiB for a game in total (`STORE_GAME_BYTES`). A push may hold at most 20,000 objects and expand to 200 MiB.

Sign-in, password, report, save and agent sign-in limits count requests by visitor address. Behind a proxy, confirm the workshop sees each visitor’s own address: sign in as staff and open `/api/me`, which shows `seen_address`. If it shows the proxy, set `CLIENT_ADDRESS_HEADER` to the header your host overwrites with the visitor’s address, or correct `NUM_PROXIES`. A wrong value makes every visitor share one allowance, or gives every request a different address so no limit ever counts. On Render the header is `cf-connecting-ip`, and both Blueprints set it. To check without a staff account, post to `/admin/login/` twelve times in a minute with any username: the eleventh answer should be 429.

Browsers treat every game on the games domain as one site, so one game can set cookies that reach the others. Request a listing for your games domain on the [Public Suffix List](https://publicsuffix.org/submit/) to separate them.

## Review and suspension

Game Settings accepts exact HTTPS/WSS endpoints and a purpose. Record these before saving the checkpoint. A moderator approves that revision in Build reviews. Later changes need a new checkpoint and a new decision. Historical releases with external services require operator review on first migration.

The hourly maintenance job retries undelivered report alerts, queues released revisions for a weekly rescan and alerts the operator to stalled or failed inspections. Scans and mail delivery run independently. If either fails, the job records an error. Unsent reports stay in the queue for the next run. The cron log includes the count and up to ten review IDs, game slugs, revision IDs and release states for each inspection alert. Check those reviews in admin and the moderation inbox. Suspension in Projects removes the listing and blocks game content and new rooms. Active relay and authoritative connections recheck access every ten seconds. Suspension in Accounts prevents that account from authoring or publishing.
