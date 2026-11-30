# Product direction and multiplayer roadmap

Updated November 29, 2026. MonheganAI is the product in the VibeArcade repository. Agent publishing, HTML upload, embeds, playtest feedback and private inspection have shipped. Owners can also run authoritative matches, export a standalone game server and package a Windows app. The self-hostable workshop and SDK are packaged together in the private MonheganAI repository. Public access awaits the owner’s decision. [Current requirements](product-requirements.md) · [Scanner runbook](scanner-operations.md)

## What creators and players should be able to do

A creator builds a browser game in their own coding agent and asks for a link. A friend opens it on a phone or computer. The creator can invite someone to contribute, offer a remixable version, embed the game on their own site, or list it for people browsing the arcade. A self-contained interactive comic or classroom simulation fits the same hosting model. Browser games remain the focus. The first audience is a small group making games for each other. Their first playtest should work with an empty public catalog and no commercial launch.

The longer-term direction is a social arcade for the open web. A creator chooses a toolchain that produces a compatible browser build. Games using the supported rules format can publish the client and match rules from one conversation and run the same revision on the creator’s infrastructure.

Two observations will tell us whether this is useful. First, measure the time from a ready game to a second person actually playing on another device. Record initial account and agent setup separately, and try the same task with the HTML uploader. Second, see whether a group comes back to play another game or a friend's credited remix. The first measures publishing convenience. The second tells us whether the arcade has value beyond file hosting.

## The six product priorities

| Priority | Decision and current status |
| --- | --- |
| 1. Publish from a coding agent | **Primary path, implemented.** Connect Codex or Claude Code once. The agent builds locally, sends browser-ready files through Git and checks the inspection result before sharing the playable checkpoint. The owner can publish a stable release and choose whether to list it. A new game needs no separate dashboard setup. [Agent workflow](local-development.md#what-the-agent-does) |
| 2. Drop an HTML file | **Secondary path, implemented.** Drop or pick one self-contained HTML file, choose access, and copy its checkpoint link. The same Git, access and inspection rules apply. Games with separate art, scripts or build steps belong in the agent workflow. [HTML uploader](local-development.md#upload-a-single-html-file) |
| 3. Embed the playable game | **Implemented.** Public and unlisted games offer responsive iframe code beside the play link. Use the latest release for a puzzle that updates on a creator's website, or pin a revision for a lesson that must stay reproducible. Private play requires membership and a top-level visit. Branding and extra controls around an embed remain design choices for the creator-facing experience. [Embeds and access](local-development.md#share-embed-and-collect-feedback) |
| 4. Receive playtest feedback | **Implemented, off by default.** The owner enables notes per game. A player leaves feedback on the info page for the version they played. The creator reads it in the workspace or from their agent as untrusted player text. Direct play, fullscreen and embeds show only the game and a small Report game link in one corner. A separate safety-report action on the info page reaches moderators even with feedback turned off. [Player and creator flows](../scripts/verify_hosting.py) |
| 5. Inspect every playable revision | **Implemented.** Private ClamAV and deterministic browser checks cover the Git tree and uploaded asset snapshots before they can be played. Decisions record the revision, scanner and outcome. A failed or flagged candidate cannot displace an approved release. Browser restrictions apply to direct links and embeds, and moderators can disable a revision. Describe exactly what passed. Outside services can change after a scan. [Inspection scope and operations](scanner-operations.md) · [Browser policy](../backend/serving/policy.py) |
| 6. Open-source the platform and make games portable | **Game and Windows exports have shipped.** The game archive includes the SDK, standalone host and multiplayer runtime. The Windows archive includes the playable revision and Electron. The separate private [MonheganAI repository](https://github.com/lukevaladie/MonheganAI) contains the self-hostable workshop, agent and Git integrations, safety checks, portable components, local game packager and verification suite. VibeArcade hosts the production source and operations. Public repository access awaits the owner’s decision. [Independent hosting](portable-games.md#download-and-run-a-checkpoint) · [Windows export](#export-for-desktop) |

Git collaboration underpins both publishing paths. A contributor can propose a change, a reviewer can play the exact revision and inspect the diff, and the owner decides what reaches the public release. New commits require fresh review. A player invitation grants play access. Remixing is a separate owner choice and produces an independent project with attribution, copied assets, fresh history and separate saves. [Roles and release](local-development.md#roles-review-and-release) · [Remixing](local-development.md#remixing)

The homepage leads with building a game with friends and a coding agent. Two pixel-art puffins toss a fish between harbour platforms beside the headline. Visitors can pause the scene and typing together. A reduced-motion preference shows a still frame and the complete headline. **Connect your agent** opens the primary workflow, and a secondary link opens the HTML uploader.

The hero cycles through game types and pauses on “any game” before repeating. Six linked pixel-art tiles introduce agent publishing, hosted multiplayer, Git collaboration, sharing and remixes, standalone exports and safety inspection. Game detail pages keep the cover, creator and play actions together, followed by controls, game notes and sharing. [Landing page](../frontend/src/pages/Landing.tsx)

### Check the existing experience

- Send a fresh game folder from a connected agent, share its approved revision, invite a contributor and try a proposed change. Verify that an edit after review requires approval of the new revision. Guests should still reach the published release during the playtest. [Collaboration verification](../scripts/verify_collaboration.py)
- Upload a single HTML game and try it from a second device. Embed the release and a pinned version on another origin, publish an update, and check which one changes. Toggle feedback and read a note from the agent. Check the revision attribution, the separate safety report, and that only the corner Report game link is added to the playing surface, including fullscreen. [Hosting verification](../scripts/verify_hosting.py)
- Confirm that an uninspected build is withheld, a harmless antivirus test fixture is flagged, and the previous approved release remains playable. Verify a listed multiplayer game separately with two guests opening the same room link. [Scanner checks](../backend/serving/test_safety.py) · [Public arcade verification](../scripts/verify_public_arcade.py)

## Multiplayer delivery plan

### Current relay

Two devices can play together through a WebSocket relay room. The relay admits a participant with a short-lived ticket and forwards messages within the project, revision environment and room. Browsers simulate the game and supply late joiners with state. The standalone export also provides cross-device relay rooms. A bare static deployment falls back to in-browser storage and same-browser rooms. [Relay](../backend/relay/consumers.py) · [SDK](../sdk/README.md)

### Milestone 1. Run the relay independently

**Shipped.** Export an inspected checkpoint and start the included Node host with `npm ci` and `npm start`. The host provides guest admission, room tickets, local saves and relay rooms without MonheganAI accounts. Use one origin per game and configure HTTPS and WebSocket forwarding for a public host. [Standalone setup](../runtime/HOSTING.md)

**Field check still to run:** Move a two-player relay game and its assets to an independent host. Join the same room from physical devices on different networks with MonheganAI unreachable. Repeat with a second game using the same room name to verify separation.

### Milestone 2. Host authoritative matches

**Shipped for declarative games.** MonheganAI hosts the open-source Colyseus runtime. Each game supplies bounded rules with its browser files. The air-hockey example sends paddle inputs to the server, which moves the puck and awards goals. The same rules and runtime ship in the independent server ZIP. [Air-hockey rules](../examples/air-hockey/server/rules.json) · [Runtime](../runtime/matches.mjs)

#### Developer workflow for hosted matches

From a local folder in a connected coding agent, the creator can ask, “Give me a private link to try the multiplayer version.” The agent sends the browser files and `server/rules.json` in one Git revision. MonheganAI validates the rules and returns the checkpoint’s status and room link. The owner can publish the tested pair later. A pinned checkpoint retains its matching rules.

The platform serves the SDK and pinned match client from the game origin and operates the match runtime. Hosted playtesting requires an internet connection. An independent playtest can use the exported Node host after installing its dependencies. [Authoring and export instructions](portable-games.md)

#### Solo and multiplayer in the same game

A single build can offer both modes today. Air hockey runs local practice until a player chooses **Invite a player** and starts a new online round. Owners can label their release Solo or Multiplayer. Both open through the same **Play** action, and the game supplies its lobby or invitation controls. [Current game settings](../frontend/src/pages/game/GameInfoEditor.tsx)

**Planned drop-in play.** A solo session could continue while an invitation is pending. Allocate the authoritative match once a second player accepts. The current example opens a room when the first player invites a friend and begins ticking with two connected seats.

The developer chooses whether joining starts a fresh round or continues the solo session. To continue, the game defines a bounded snapshot such as the level, player positions and round timer. At a transition point the host pauses local simulation, the server validates and initializes the room once, and both players receive the same starting state. Once admitted they send inputs to the server. A local snapshot can carry casual progress; a competitive score or reward needs a fresh start or a trusted checkpoint. If admission fails, solo play can resume. The developer also chooses whether the last remaining player finishes in the room or returns to solo.

#### Gameplay rules and capacity

The shipped format supports 2–8 seats, bounded numeric inputs and state, ordered assignments, conditions and fixed simulation ticks. A game can implement movement, collisions and scoring with those operations. Per-player state, richer event hooks and arbitrary creator modules are outside the current format. [Rules and limits](portable-games.md#write-an-authoritative-game)

The managed and standalone hosts use the same validated rules. A configured seat limit controls admission. Sustained capacity depends on the rules, tick rate, state size and bandwidth. An eight-client load test is still needed before making a performance guarantee. [Validator](../runtime/rules.mjs) · [Rule tests](../runtime/rules.test.mjs)

**Verification and remaining field tests**

- The hosted agent workflow sends browser files and match rules together. Two independent browser sessions can join the air-hockey checkpoint, move both paddles and observe the server's score. [Browser verification](../scripts/verify_air_hockey.py)
- After implementing drop-in continuation, test a pending invitation, expiry, interrupted joins and the developer's last-player policy on two phones.
- Play a complete match, confirm the server awards goals and recover the current score after one player reconnects. Load-test a representative ruleset with eight active clients before promising a supported cap. Persistence through a server restart is a separate decision.
- Run the independent-host check with `--standalone` to restrict both players to the exported host and verify that they agree on the score.

### Milestone 3. Serve multiple creators

**Further isolation and scale.** Creators can already declare an external service origin. Running arbitrary creator-written server modules on shared infrastructure requires isolated workloads, credentials, network access, storage and resource limits. Keep membership, revision identity, test/live separation, moderation and rollback consistent across any future execution model.

**Acceptance:** Run two games concurrently, including a private playtest and a public release. Players, state and credentials stay within their authorized game and version. A busy or failed game can be limited or stopped while the other remains playable. A moderator can withdraw a blocked revision from new sessions. Define what happens to active rooms at deploy, rollback and withdrawal before opening managed hosting to creators.

## Ownership and the exit test

The platform's license and each game's license are separate decisions. Public play delivers HTML, scripts, WebAssembly and assets to a player's browser. A private Git project still protects access to history and authoring materials kept out of the playable build. Invite-only play controls who can receive the build. Remix permission and asset licenses govern what others may reuse. Make those distinctions legible in the product.

Choose **History → Download private project handoff** for the workshop’s committed Git history, the selected checkpoint’s playable ZIP and its inspected assets. For a compiled game, the editable source can live in a separate repository. The handoff records its URL, commit and rebuild instructions when the creator has supplied them. Back up that repository separately. [Restore a project handoff](portable-games.md#take-your-project-history-and-editable-source)

The SDK can read the current player's and game's JSON values, which a game can use to implement save export. The service does not yet offer a general migration of every player's data. [Creator requirements](product-requirements.md) · [SDK](../sdk/README.md)

The current **Export game** ZIP contains the playable build, inspected assets, SDK and standalone host. A multiplayer export carries the game's rules and compatible runtime. The new host starts with fresh player identities and saves. Existing player profiles and progress stay on the original host. A player-initiated transfer could be considered later and is outside the current release scope. A self-contained solo build should also be easy to upload to a static host or itch.io. Owners can attach the original repository, full source commit and build instructions to each checkpoint. Collaborators need access to both the game source and the external repository. [Export contents and hosting instructions](portable-games.md#download-and-run-a-checkpoint) · [itch.io HTML upload format](https://itch.io/docs/creators/html5)

The private release uses AGPL-3.0-only for the platform and MIT for the original portable components. The repository includes local setup, contribution and security reporting instructions. Publisher terms and privacy information are accessible on the site. Before making the workshop source repository public, the rights holder should confirm the grants and third-party artwork rights. Public support commitments remain open. [License notices](../NOTICE.md) · [Release operations](release-operations.md)

### Export for desktop

**Shipped for Windows x64.** An owner can request an inspected checkpoint from a coding agent or choose **Export for desktop** in workspace history. Extract the ZIP and launch `Game.exe`. Creators can distribute the extracted folder. Steam submission and store integration remain future work. [Windows guide](portable-games.md#export-a-windows-app)

The package bundles Electron, the playable revision, inspected assets, SDK, attribution and runtime licenses. The launcher runs browser game scripts in a sandbox with Node integration disabled. [Launcher](../desktop/main.cjs) · [Player instructions](../desktop/DESKTOP.md)

- **Single-player.** A self-contained game can run offline. Later Windows exports of the same project reuse the local save profile.
- **Online multiplayer.** The creator can configure the HTTPS origin of an independent or managed host serving the matching revision. **Game → Play online** checks the game and revision before connecting. Desktop and browser players can share a room.
- **Steam integration.** Store installation, achievements and Steam Cloud remain outside the verified Windows export. The creator would handle submission and Valve’s review. [Steam build review](https://partner.steamgames.com/doc/store/review_process)

**Desktop verification**

1. The [package verifier](../scripts/verify_desktop_export.py) exercises a Windows export with a fresh user profile, blocked network access and no Node on the child process path. It saves progress, extracts a newer revision and checks that progress returns. A fresh Windows OS image remains a separate installation check.
2. The online check opens an exported air-hockey app and connects a second Chromium player to the matching host. Both see the same match. Repeat on two physical machines as a field test. [Verification commands](local-development.md#verify-an-export)
3. Before advertising Steam support, install a test build through Steam on a clean Windows machine and launch it from the library's **Play** button.

## Competitive rationale

- **itch.io** offers browser hosting, private playtests and playable embeds. Butler updates an existing project. For games using MonheganAI’s supported rules, the agent can publish both the client and match rules to managed hosting. [Butler setup](https://itch.io/docs/butler/troubleshooting.html) · [Game embeds](https://itch.io/updates/introducing-game-embeds) · [itch.io on server hosting](https://itch.io/post/3294805)
- **Roblox** combines social discovery and managed multiplayer. Creators can save place files, and published experiences use its runtime. MonheganAI’s export includes a standalone host for the game. [Place files](https://create.roblox.com/docs/projects/place-files) · [Client-server runtime](https://create.roblox.com/docs/projects/client-server)
- **modd.io** also has an agent publishing workflow for multiplayer games. Its documented portal exports use modd.io room servers, hooks and saves. The MonheganAI server ZIP starts with its own guest identities and saves. [Agent publishing](https://www.modd.io/docs) · [SDK and portal export](https://www.modd.io/docs/sdk)
- **OriginGame and Playgama** already document agent-to-play-link workflows, and Colyseus offers managed game-server hosting. The combination to demonstrate is a working match shared from the creator's agent, revision-specific playtests and an independently runnable export. [OriginGame publishing](https://www.origingame.ai/docs/publish) · [Playgama MCP](https://playgama.com/mcp/) · [Colyseus Cloud](https://docs.colyseus.io/cloud)
