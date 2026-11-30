# Send a game from your own coding agent

For a first game, follow [Make your first browser game](https://monheganai.com/getting-started). Open **Account → Publishing**, request a verification email, follow its link while signed in to that account, and accept the publisher terms. Public guests can play by link. Local development with `DEBUG=1` skips verification by default.

Copy the server URL from **Connect an agent** on the workshop where you want to publish. The terminal examples below use the live arcade, `https://monheganai.com/mcp`. For a self-hosted workshop, substitute its displayed URL. A terminal on the workshop machine can use `http://localhost:8000/mcp`. See the [self-hosting guide](self-hosting.md#make-and-publish-a-game-together). [Connect an agent](https://monheganai.com/connect)

- **Codex desktop.** In Settings, open **MCP servers**, choose **Add server**, name it `monhegan`, select **Streamable HTTP**, and paste the URL. Save and select **Restart** if prompted. Choose **Authenticate** and approve the connection with your MonheganAI account. [OpenAI desktop setup guide](https://learn.chatgpt.com/docs/extend/mcp)
- **Claude Desktop.** Under **Customize → Connectors**, choose **Add → Add custom connector**. Name it MonheganAI, paste the URL, and select **Register automatically** if asked about the OAuth client. Finish setup, connect, and enable the connector in your chat. For a managed team, an owner can add the web connector under organization settings. [Claude connector guide](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)
- **Terminal.** In Codex run `codex mcp add monhegan --url https://monheganai.com/mcp` and `codex mcp login monhegan`. In Claude Code run `claude mcp add --transport http monhegan https://monheganai.com/mcp`, then authenticate from `/mcp`.

Try “List my MonheganAI games” to check the connection. To send a local game, open its folder in a coding agent with file and Git access. Ask for a new project or name the existing game. “Put this in a new private game so I can play it with a friend” keeps even the first preview invite-only.

Your agent builds and tests in your workspace, sends the browser-ready files and returns a link to the inspected checkpoint. For multiplayer, share the same room link with both players. The SDK reads the room ID for relayed games (`joinRoom()`) and hosted authoritative matches (`joinMatch()`). Games that use their own server must handle the room ID themselves.

## What the agent does

1. Resolve an existing project with `list_projects`, or supply a new project name. Generate a UUID for this send. Call `prepare_game_transfer` with that UUID, title, and exactly one destination. Use `private: true` for a new invite-only game.
2. Use the returned Git URL, destination ref and base commit. The Basic credential lasts 15 minutes and authorizes this account to fetch this project and complete this send on the assigned ref. Supply it to Git through a temporary askpass helper or a URL-scoped, process-local HTTP header. Keep the credential out of remote URLs, source files, shell history and creator-facing output.
3. Work in a disposable checkout based on the supplied commit. For a plain folder, copy the intended runtime files. For a built game, copy the contents of the browser output directory so its `index.html` lands at the root. For a related local repository, apply the changes from the known common base, including the intended uncommitted changes, in that checkout. The original branches, history, working files, remotes and staging area stay in place. A new game can start with a single deployment snapshot. An existing game retains its MonheganAI history.
4. Inspect the pending diff for secrets, unrelated source, dependencies and unintended deletions. When bringing an unrelated folder to a shared game, compare overlapping files and establish which replacements or deletions the creator intends. Keep remote-only files unless their removal is part of that change. A clean temporary checkout lets the agent stage expected deletions without touching local work.
5. Push the staged commit by its SHA or `HEAD` to the returned ref. The project lock and expected base protect concurrent sends. On rejection, fetch the current game, compare the affected files, and start a new send after reconciliation. For example, “Sam changed the same finish-line rule. Should a tie replay the round or split the point?” Keep both versions available until that choice is made. Larger binaries use asset upload links. The Git endpoint caps individual objects at 5 MiB and a push at 50 MiB.
6. Call `finish_game_transfer` with the same UUID and the full local commit SHA. Check `get_revision_status` and wait for approval before describing the checkpoint as playable. Share its `url` or `room_url`, or its `info_url` for playtest notes. A dropped response can be recovered with the original UUID, including after proposal acceptance. Preparing the same unfinished request renews authorization. A repeated finish for a different SHA is refused.

For a server-authoritative game, include `server/rules.json` beside the browser build. Ask the agent for the two-player example with `get_multiplayer_example`. To take a checkpoint elsewhere, the owner can ask the agent to use `export_game` for an independent host or `export_for_desktop` for a Windows x64 app. For a private backup, use `export_project_handoff` or choose **History → Download private project handoff**. It includes the selected game ZIP, committed project history and any recorded link to the editable source. Keep the handoff private and share the nested `game.zip` with players. [Rules, hosting and Windows instructions](portable-games.md) · [Restore the project history and editable source](portable-games.md#take-your-project-history-and-editable-source)

Agents can still use direct MCP file operations for hosted drafts. A Git push preserves draft edits and can leave merge conflicts for the agent to resolve.

## Upload a single HTML file

Open **Upload an HTML file**, drop the file or select it in the picker, name the game, and choose who can play. The site creates an unpublished checkpoint with the selected access. Missing local references such as `images/ship.png` are reported before a project is created. Inline those files or ask your agent to send the game folder. The importer accepts UTF-8 HTML up to 2 MiB and can identify literal resource references. A game that builds resource URLs dynamically still needs a browser playtest.

## Share, embed and collect feedback

The checkpoint’s info page provides **Copy play link**. For a public or unlisted game, **Copy embed** supplies a responsive iframe with fullscreen support. Pin the checkpoint to keep that version, or follow the latest release after publication. Invite-only games require a top-level visit and current membership. Drafts can be framed by the workspace.

Owners can enable feedback in **Settings** or ask their agent to set `feedback_enabled` using `update_game_page`. The info page offers **Leave feedback** for that revision. Read the notes in the workspace’s **Feedback** tab or with `list_playtest_feedback`. **Report a safety concern** sends a separate report to platform moderators. Outside drafts, the host adds one small **Report game** link in the bottom-right corner of each game page. Everything else on the page is the game and its normal runtime instrumentation.

Ask your agent for `get_revision_status` after sending a build. A registered workflow checks the immutable Git tree and the registered uploads. Publication requires an approved checkpoint. A failed or flagged candidate leaves the current release in place. Bundle executable dependencies with your game. Before saving the checkpoint, owners can declare exact HTTPS and WSS origins and their purpose in Settings or through `update_game_page`. A moderator reviews the request for that checkpoint. Include a brief offline startup path for games that connect once the player starts a match. The built-in relay works without an extra declaration. [Scanner setup and inspection scope](scanner-operations.md)

## Roles, review and release

| Action | Player | Contributor or editor | Editor with review permission | Owner |
| --- | --- | --- | --- | --- |
| Play a shared game or preview | Yes | Yes | Yes | Yes |
| Read project history, edit a draft, upload assets | | Yes | Yes | Yes |
| Save or push directly to shared history | | | | Yes |
| Offer personal checkpoints as a proposal | | Yes | Yes | |
| Accept another person’s proposal | | | Yes | Yes |
| Delete an asset, manage access, publish or enable remixes | | | | Yes |

A local contributor send opens or updates their proposal. In **Proposals**, play it or inspect **What changed**. The page remembers that revision while polling. If it advances, inspect the difference and select the new revision before adding it. Through MCP, pass the full reviewed SHA from `list_proposals` or `get_changes` to `accept_proposal`. A stale approval returns the updated proposal, play link and changed files. The accepted checkpoint is a merge onto current shared history. Publishing that checkpoint is a separate owner action.

Existing projects keep their visibility, listing and history. Existing editor review grants still apply to others’ proposals. Future direct saves, main pushes and asset deletion require ownership. Previously accepted work remains in history.

## Private play and invitations

The owner chooses private play at creation or in **Settings**. Making a game private removes its listing. Link recipients sign in on the platform. A signed challenge binds the return navigation to the initiating browser and game host. Only game-specific HttpOnly cookies reach that host. Game requests check current membership and the lifetime of the platform login. Removing someone or signing out blocks further private requests. Open private previews in a top-level tab.

In **People**, choose the role and make a single-use invitation. A first-time friend can sign up directly from it. Account creation and membership creation commit together. A player can follow shared preview or room links. Editing, Git credentials and source-management tools require a higher role.

Use a private R2 bucket with public bucket endpoints disabled. Every game host serves the inspected snapshot of each uploaded asset through its revision's access checks. Changing visibility controls future access. A player can retain a copy they already downloaded.

## Remixing

Remixing defaults off. When enabled, a signed-in person can fork the published snapshot of a public game. On a private project, eligibility requires a source-capable membership. Source collaborators can fork the shared head before the first publication. Drafts and pending proposals are excluded. The snapshot must contain a root `index.html`.

The new project starts with one root checkpoint. Its credit records the original name, slug, creator and full source revision and survives deletion of the original. All registered uploads are copied byte-for-byte into distinct storage keys with the same game-relative paths. An incomplete upload that cannot be copied fails the fork. Editing or deleting either game’s assets leaves the other game’s copies intact.

The remixer is the sole owner. Private originals produce private forks. The fork has its own playable checkpoint, starts unpublished and unlisted, and defaults to remixing disabled. Memberships, invites, proposals, player identities, test and live stores, and room memberships stay with their original project.

For local startup, operator configuration and the two-agent acceptance journey, see [Self-host the workshop](self-hosting.md).

## Public arcade

From your agent, ask “Set the description, controls and cover on my game page,” then “Publish this checkpoint and list it in the arcade.” The agent can read the current page with `get_game_page`, edit fields with `update_game_page`, and publish with `publish_version`. The release returns the game page and play links for a public game. Later edits keep the published revision and address. The owner can unlist a release, make a private project public, allow remixes, create role-specific invitations, or withdraw the release with `unpublish_version`. Credits come from project ownership and remix history.

An owner can ask their agent to publish and list the game with a short description, controls, player mode and optional cover. The same details are editable in **Game page**. Choose a cover from the published files or an uploaded asset using its game-relative path. Older listings keep their existing details and can add these fields at any time.

Guests open **Arcade**, choose a game and press **Play**. The game supplies its lobby or invitation controls. Both SDK room APIs read a named room from the game address. Creators can also ask their agent for a room link to a specific revision.

To check a listed multiplayer release, open the game from **Play** in two signed-out profiles. Use its invitation flow if it has one. The local relay fixture joins a shared lobby on launch. Move in each profile and check the other guest sees it. After both play, verify two plays are counted and refreshing preserves the count. [Public arcade](https://monheganai.com/arcade)

The public total counts started sessions across releases, including visits that arrive directly at a shared link. The browser registers the first qualifying input and reuses the same random ID until 30 minutes pass without input. Normal tabs share this state. If IndexedDB is unavailable, the browser uses tab storage for refresh deduplication. If both are unavailable, the visit is skipped. Clearing browser storage starts fresh. Older visits have no historical records.

## Reproduce the browser journeys

Use a disposable local database and run both services with a built frontend. Install Python Playwright in the test environment and install its Chromium browser, or select an installed channel with `JOURNEY_BROWSER=msedge`. Run `python scripts/verify_collaboration.py` using the backend dependencies. Set `JOURNEY_PORT` if the localhost platform uses a port other than 8000.

The runner creates two new accounts and one game per run. It uses isolated browser sessions, the official Python MCP client over HTTP and the native Git executable. The test checks that a plain folder stays plain, a dirty Git checkout retains its status, remote and HEAD, completed sends keep the same receipt, an updated proposal rejects the old MCP approval, the web page requires re-review, private room admission works, both players exchange a game action, and publication serves the reviewed content.

For the public arcade journey, seed a fresh local database with `python manage.py demo` from `backend`. With both services and the built frontend running, use the same Playwright environment to run `python scripts/verify_public_arcade.py` from the repository root. Two signed-out browsers discover Shared Pond, share a room link, move and see each other's moves. The runner compares actual play totals before and after refresh, opens Puffin Dash from a shared published URL in two tabs, and checks the idle timeout. Each run adds test plays to these local demo games.

Run `python scripts/verify_hosting.py` with the local scanner available to exercise the HTML picker and drop target, mobile cross-origin embeds, pinned and latest releases, feedback, safety reporting and blocked fixtures. For server-side multiplayer and Windows packages, see the [export verification commands](#verify-an-export).

## Run the managed services in development

Install the Python requirements and run `npm ci --ignore-scripts` in `runtime/` as well as the usual frontend setup. Start both Django services with Daphne. The games service starts its loopback match engine on the first authoritative seat request. The platform, game service and scan worker need Node for validation. A single game-service process owns the active rooms. Restarting it ends those matches.

Run `python desktop/prepare.py` or `make desktop-runtime` to enable Windows exports on the local platform. It downloads the pinned Windows runtime from Electron, verifies the release checksum and prepares a reusable ZIP template. The Render platform build does this once per deployment. Game uploads cannot replace the Electron entry point, runtime or browser privileges.

Run `node --test` in `runtime/` to check the rule engine.

## Verify an export

- Run `python scripts/verify_air_hockey.py GAME_URL` against the example checkpoint or release. Add `--standalone` when testing an independent host to block requests to other origins. The test plays solo, joins a room from two browser sessions, moves both paddles and checks that both players see the same score.
- On Windows, export two successive revisions of the [save fixture](../scripts/fixtures/desktop-save.html) from the same project. Run `python scripts/verify_desktop_export.py solo FIRST.zip UPGRADE.zip` to open the packaged executable with a fresh profile, block network access and verify that a save survives the upgrade.
- For online play, export air hockey with the HTTPS origin of a host running the same revision. Run `python scripts/verify_desktop_export.py match GAME.zip --origin HTTPS_ORIGIN --peer-cdp CDP_ENDPOINT` with a second Chromium browser available over its debugging endpoint. The desktop player and the browser peer join a room and check the shared match. These checks cover the Windows package. Clean-machine installation and Steam distribution remain separate release tests.
