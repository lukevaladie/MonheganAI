# AI-first browser game platform: v1 scope and setup

Historical design notes. For implemented behavior and current setup, use the [product requirements](product-requirements.md), [creator guide](local-development.md) and [release operations](release-operations.md).

> Historical snapshot of the [original plan](https://claude.ai/artifact/WhoJny42GaEfANGsKWAqAV), exported at revision 14. For what ships today, see the [current requirements](product-requirements.md), [hosted multiplayer and game exports](portable-games.md) and [roadmap](roadmap.md).

2026-11-28

## Summary

This is a platform where a small group builds a browser game together with their own coding agents, plays it together, and keeps it online. V1 is for you and a few friends, and it should be worthwhile at that size.

V1 delivers one loop: connect an agent by MCP, have it write a game directly on the platform, see a playable preview at a link, invite a friend to contribute with their own agent, accept their change, and publish a version to a simple arcade.

The stack is Django and Postgres on Render, a React front end, Cloudflare R2 for assets, and a separate domain that serves each game on its own subdomain. Games are static JavaScript with no build step.

## Vision and motivation

People keep posting good small games on Reddit that they made in one or a few sessions with a coding agent. The games end up scattered across personal sites, repos and social posts. A creator who makes something fun still has to work out hosting, sharing, letting a friend contribute, and adding accounts or saved progress.

The first motivation is personal: a good place to make these experiments, collaborate with friends, and keep the games around. If the tooling proves useful, it opens to other creators. Monetization is not a concern at this stage.

**References**

- **Miniclip:** follow a link, play immediately, discover another game.
- **Roblox:** the social experience of making and playing things together. The technical model is different: creators write ordinary code, choose their own libraries, and can run what they build outside the platform.

**What using it should feel like**

1. I start a private game and connect my agent through MCP.
2. I ask it for a Three.js racing game. The playable preview updates as the game takes shape, at a link that works on any device.
3. I invite a friend. They use their own agent to build a track while I work on driving physics.
4. We try their version together, decide we like it, and add it to the shared game.
5. Someone else joins only to play, with no access to the source.
6. We keep it private, share it with a few people, or publish a version to a public arcade. The published link stays stable while we keep experimenting privately.

The organizing idea is making something together and then playing it together. Feedback collection, bug reports and automated testing are supporting features at most.

## V1 scope

V1 is the smallest version that makes the build, play and share loop work for a handful of trusted people.

**In v1**

- Accounts, projects (one project is one game), and collaborator permissions.
- A remote MCP server that an agent connects to by URL and login, with nothing to install.
- Workspace tools so an agent reads and edits game files directly on the platform.
- `git push` and `git clone` over HTTPS, for CLI agents and for importing existing games.
- A playable preview link for every draft and checkpoint.
- Checkpoints with linear history, proposals from collaborators, and accepting a proposal into the game.
- Publishing a chosen version to a stable link.
- A bare-bones arcade: a showcase page of published games, with no discovery features.
- A small game SDK with a JSON store per player and per game.
- Relay rooms for real-time multiplayer.
- Asset uploads (images, audio, models) stored in Cloudflare R2.

**Deferred**

- Build steps (npm, Vite, bundlers). Games are static JavaScript only.
- Creator-written server code and continuously running simulations.
- Hosted development sandboxes.
- A local sync tool.
- Leaderboard integrity and anti-cheat.
- Discovery, feeds, ratings and recommendations in the arcade.
- Moderation, takedown process and terms of service. These are needed before strangers can publish.
- Self-hostable versions of platform services and a full export of player data.
- Simultaneous editing of the same file by several people.

## Settled decisions

Sixteen decisions are settled and four are recommendations you have not yet confirmed.

| Area | Decision | Status | Why |
| --- | --- | --- | --- |
| Hosting | Render | Settled | Your preference. |
| Back end | Django with Django REST Framework | Settled | Your experience. |
| Database | Postgres | Settled | Your preference. |
| Front end | React with TypeScript | Settled | Your lean; nothing argued against it. |
| Game runtime | Static JavaScript, no build step. Three.js first; single-file HTML, Canvas and Phaser also fit. | Settled | Matches the Reddit-style games this is for, and avoids running untrusted builds. |
| Primary code path | The platform is the workspace: agents read and edit files through MCP tools. | Settled | Closest to the original vision and works for agents with no file system. |
| Second code path | `git push` and `git clone` over HTTPS, built alongside. | Settled | Needed for importing existing games; CLI agents are fluent in Git. |
| MCP connection | Remote server, connected by URL and login, set up from the platform's own pages. | Settled | No zip or plugin to install. |
| Version storage | Real Git objects stored in Postgres. | Settled | One database; real history that developers can clone. |
| Asset storage | Cloudflare R2 for imported assets; code stays in Postgres. | Settled | Binary files do not belong in Postgres or in MCP calls. |
| Game isolation | A purchased domain used only for games, one subdomain per game. | Settled | Game code is untrusted and must not share a site with platform logins. |
| Multiplayer | Relay rooms in v1. | Settled | Creators write no server code, so nothing untrusted runs on the platform. |
| Collaboration model | Simplified GitHub: owners, per-person permissions, forking allowed or not per project. | Settled | Familiar model, far less granular. |
| Who runs Git | The agent, for the most part. People see checkpoints and proposals. | Settled | The audience is not traditional developers. |
| Conflicts | The project owner resolves them, through their agent. | Settled | The owner decides what goes into the game. |
| Arcade | A simple showcase of published games. | Settled | Enough for a small catalog. |
| Drafts | MCP edits go to a personal draft; a checkpoint tool commits. | Recommended | Keeps history clean and gives the preview something to show between commits. |
| Merging | The server performs merges. | Recommended | An agent working only through MCP has no local copy to merge in. |
| Relay implementation | Django Channels with Redis, in the same codebase. | Recommended | One language and one deploy pipeline. A small Node service is the alternative. |
| Platform address | The platform app stays on its free `onrender.com` address for now. | Recommended | Only one domain to buy; it is never placed on the games domain. |

## Architecture

Two web services share one Django codebase and one Postgres database: the platform service, which people and agents log in to, and the games service, which only serves game files on a separate domain.

_Diagram (architecture · 3 clients, 2 services, 3 stores): see the [living doc](https://claude.ai/artifact/WhoJny42GaEfANGsKWAqAV)._

Agents and creators talk only to the platform service. Players load a game from its own subdomain, and the game's SDK calls back to the platform for saves and rooms. Asset uploads go straight to R2 through a link the platform issues.

| Part | Technology | Holds or does |
| --- | --- | --- |
| Workspace front end | React, TypeScript | Projects, history, proposals, permissions, arcade |
| Platform service | Django, Django REST Framework, ASGI | API, MCP server, Git over HTTPS, relay WebSockets |
| Games service | Same Django code, games-only settings | Serves a game's files at a draft, checkpoint or published version |
| Database | Postgres | Accounts, permissions, Git objects, drafts, player and game data, catalog |
| Asset storage | Cloudflare R2 | Images, audio, 3D models and other binary files |
| Cache | Redis | Relay room membership and message fan-out |
| Game SDK | Plain JavaScript | Identity, JSON stores, rooms |

## How code reaches the platform

Code arrives two ways, and both write to the same Git storage: an agent edits files through MCP tools, or anyone pushes with Git.

**Path 1: the platform is the workspace (primary)**

The agent has no local copy. It works on the project through MCP tools shaped like a coding agent's own file tools. This stays usable on large games only if the tools avoid whole-file rewrites:

- **Targeted edits:** replace a specific snippet in a file.
- **Search:** find text across the project.
- **Partial reads:** read a line range, so a 5,000-line single-file game does not flood the agent's context.
- **Listing:** list files and folders.

Each call adds a network round trip. Expect it to feel somewhat slower than local editing, with the agent's own thinking time still dominant.

A starting tool list, to be refined:

| Tool | What it does |
| --- | --- |
| `create_project` | Creates a game and returns its ids, preview link and Git remote. |
| `list_files`, `read_file`, `search_files` | Explore the draft. `read_file` takes an optional line range. |
| `write_file`, `edit_file`, `delete_file`, `move_file` | Change the draft. `edit_file` replaces an exact snippet. |
| `get_preview_url` | Returns the playable link for the current draft or a checkpoint. |
| `save_checkpoint` | Commits the draft with a message. |
| `list_checkpoints`, `restore_checkpoint` | History and undo. |
| `propose_change` | Offers a contributor's checkpoints to the owner. |
| `list_proposals`, `accept_proposal` | Review and merge, for people allowed to accept. |
| `get_asset_upload_url` | Returns a link for uploading a binary asset to R2. |
| `publish_version` | Makes a checkpoint the public version. |
| `create_room` | Starts a shared multiplayer play session. |

**Path 2: Git over HTTPS**

`create_project` returns a remote URL and a token. A CLI agent, or a person, runs `git push` and `git clone` as usual. This is the import path for games that already exist and the escape hatch for experienced developers.

**Drafts and checkpoints (recommended)**

- Each person has a personal draft per project. MCP edits change the draft, and the preview shows it immediately.
- `save_checkpoint` turns the draft into a commit. History is a linear list of checkpoints, like a commit log.
- A Git push creates checkpoints directly, so the two paths meet at the commit.

**Git in Postgres**

Git is content-addressed objects (files, folders, commits) plus named pointers to commits. Both fit in tables. The work is speaking Git's HTTP protocol so standard clients can push and clone.

Dulwich, a pure-Python Git library, has an HTTP server and pluggable storage, so it is the first thing to try. If it falls short on merging, the fallback is running the real `git` program against a temporary checkout. Large binary assets stay out of Git: the repo records a reference and the file lives in R2.

## Collaboration and permissions

Collaboration follows a simplified GitHub model: a project has owners, and owners decide what each other person may do.

**What you specified**

- A project can have more than one owner. An owner can make another person an owner.
- Owners grant permissions per person. The set is much smaller than GitHub's.
- Forking is a per-project choice the owner makes.
- Who may accept a change depends on the permissions the owner sets.
- Each collaborator brings their own agent and connects it through MCP.
- The agent runs the Git operations. People see checkpoints and proposals.
- History is linear checkpoints, read like a commit history.
- When two contributions conflict, the owner resolves it.

**A starting set of roles, to be refined**

| Role | Play | See source | Edit own draft and propose | Accept proposals | Manage people and settings |
| --- | --- | --- | --- | --- | --- |
| Owner | Yes | Yes | Yes | Yes | Yes |
| Editor | Yes | Yes | Yes | If the owner allows | No |
| Contributor | Yes | Yes | Yes | No | No |
| Player | Yes | No | No | No | No |

Permission to play, permission to edit, source visibility and permission to fork stay separate settings, as in the original overview.

**The contribution flow**

1. A collaborator's agent edits their draft and saves checkpoints.
2. The agent calls `propose_change`. The proposal gets its own preview link.
3. The owner plays the proposed version, alone or with the contributor.
4. The owner accepts. The server merges the proposal into the game.
5. If the merge conflicts, the owner's agent is given the conflicting files and resolves them, then the owner accepts the result.

**Friendly names over Git**

| What people see | What happens underneath |
| --- | --- |
| Try an idea | A personal draft or branch |
| Save a checkpoint | A commit |
| Play this version | A preview of a specific commit |
| Propose a change | A merge request from a branch |
| Add to game | A merge into the main branch |
| Publish | Marking a commit as the public version |

## Game SDK and relay multiplayer

The SDK is a small JavaScript library a game imports to talk to the platform while it runs. MCP is for the creator's agent at development time; the SDK is for the running game. Most simple games need none of it.

**V1 SDK surface (proposed)**

| Call | Purpose |
| --- | --- |
| `getPlayer()` | Returns the current player: an account or a guest. |
| `playerStore.get(key)`, `playerStore.set(key, value)` | JSON saved per player per game: progress, inventory, settings. |
| `gameStore.get(key)`, `gameStore.set(key, value)` | JSON shared by everyone in a game: a shared island or town. |
| `joinRoom(roomId)` | Joins a relay room. |
| `room.send(message)`, `room.onMessage(handler)` | Sends to and receives from the others in the room. |
| `room.onJoin(handler)`, `room.onLeave(handler)` | Tracks who is present. |

Values are arbitrary JSON, so creators decide their own save shapes. That keeps the flexibility you asked for without the platform defining game data models.

**Design rules that keep later options open**

- The SDK talks to its back end through one small adapter. A second adapter backed by browser storage lets a game run off the platform, which is the cheapest proof of portability.
- Stored data is tagged with an environment, test or live. Previews of drafts use test data and published versions use live data, so an experiment cannot damage a real world.
- Player data is keyed to the game, not to a code version. Restoring last week's code does not erase a town built yesterday.

**Relay rooms**

The platform forwards messages between the players in a room. All game logic stays in the browsers. Creators write no server code, so the platform runs nothing untrusted.

- A room for tonight's session is temporary and lives in memory. Anything that must survive goes through `gameStore`.
- One player's browser can act as host and decide outcomes. This is cheatable, which is accepted for v1.
- A game on its own subdomain connects to the relay service across sites, so the room connection authenticates with a short-lived token, not the platform's login cookie.

Creator-written server logic, such as enforcing rules or simulating a world while nobody is online, is the expensive tier and is deferred.

## Game hosting and isolation

Games are served from a purchased domain used for nothing else, with one subdomain per game. Game code is untrusted JavaScript; on the platform's own address it could act as whoever is logged in.

**What is settled**

- Buy one domain up front, for games only.
- Add it to Render as a wildcard custom domain on a single games-serving service. Render issues the certificates.
- The service reads the subdomain from each request and serves that game's files.
- The platform app never lives on the games domain.

**Render constraints, checked on November 28, 2026**

- Wildcards work only on a domain you own. The default `onrender.com` addresses cannot take an extra subdomain level.
- One wildcard can point to only one service.
- A wildcard does not cover the bare domain. Add the bare domain separately if it should resolve.
- Check your plan's limit on custom domains before adding both.
- If the domain's DNS is on Cloudflare, wildcards need extra setup. See [Render's Cloudflare DNS guide](https://render.com/docs/configure-cloudflare-dns) and [Render's custom domains page](https://render.com/docs/custom-domains).

**Address scheme (proposed)**

| Address | Serves | Data environment |
| --- | --- | --- |
| `racer.yourgames.example` | The published version of the game "racer" | Live |
| `racer--draft-ab12.yourgames.example` | One person's draft | Test |
| `racer--cp-9f3e.yourgames.example` | A specific checkpoint or proposal | Test |

Giving previews their own subdomains keeps their browser storage apart from the published game's.

**Rules for the games service**

- It runs the same Django codebase with a separate settings file whose only routes serve game files. No account, project or admin page is reachable on the games domain.
- It never sets a cookie for the whole games domain.
- The platform's login cookie stays scoped to the platform's own address.
- Private previews cannot rely on the platform login, because that cookie is not sent to the games domain. Access uses a signed link that the game's subdomain exchanges for its own short-lived cookie.
- The SDK and relay connections use short-lived tokens issued by the platform.

**Hardening to do before strangers publish**

Games on sibling subdomains can still set cookies for the shared parent domain and so interfere with each other. Registering the games domain on the Public Suffix List closes that gap. It is not needed among trusted friends.

## Initializing the repo

Start with one repository holding the Django back end, the React front end and the game SDK. The names below are suggestions.

**Layout**

```text
gameplatform/
  backend/
    config/          settings, urls, asgi (plus settings_games.py)
    accounts/        users, guest players, tokens
    projects/        games, memberships, permissions, publishing
    gitstore/        Git objects and refs in Postgres; HTTP push and clone
    workspace/       drafts, file operations, checkpoints, proposals, merges
    mcp_server/      MCP tools and agent login
    serving/         serves game files on the games domain
    gamedata/        SDK store API (player and game JSON)
    relay/           WebSocket relay rooms
    arcade/          published games showcase
    requirements.txt
  frontend/          React and TypeScript (Vite)
  sdk/               game SDK, plain JavaScript, no build step
  docs/              this rundown, open questions, decisions
  render.yaml
  README.md
  .gitignore
  .env.example
```

**Commands**

```bash
mkdir gameplatform && cd gameplatform
git init

# Back end
python3 -m venv .venv && source .venv/bin/activate
pip install django djangorestframework "psycopg[binary]" dj-database-url \
    dulwich channels channels-redis daphne boto3
mkdir backend
django-admin startproject config backend
cd backend
for app in accounts projects gitstore workspace mcp_server serving gamedata relay arcade; do
  python manage.py startapp $app
done
pip freeze > requirements.txt
cd ..

# Front end
npm create vite@latest frontend -- --template react-ts

# SDK and docs
mkdir sdk docs
```

**Before the first migration**

1. Define a custom user model in `accounts` and set `AUTH_USER_MODEL`. Changing it after the first migration is painful.
2. Read the database from a `DATABASE_URL` environment variable, and run Postgres locally so development matches Render.
3. Create `config/settings_games.py`: it imports the base settings and sets a URL configuration that includes only `serving`.
4. Add the MCP server library. The official MCP Python SDK is the starting point; confirm how it mounts inside a Django ASGI app during the MCP spike.
5. Add `.env`, `.venv`, `node_modules` and `__pycache__` to `.gitignore`. Commit `.env.example` with names only.

**Render services**

| Service | Type | Runs | Address |
| --- | --- | --- | --- |
| Platform | Web service | Django over ASGI: API, MCP, Git HTTP, relay WebSockets | Default `onrender.com` address |
| Games | Web service | Same code with `settings_games` | Wildcard on the purchased domain |
| Front end | Static site | The built React app | Default `onrender.com` address, or served by the platform service |
| Database | Postgres | All platform data and Git objects | Internal |
| Cache | Render's Redis-compatible store | Channels layer for relay rooms | Internal |

Define these in `render.yaml` once the first deploy works by hand, so the setup is reproducible.

**Cloudflare**

1. Create an R2 bucket for assets and an access key limited to that bucket.
2. Use the S3-compatible API from Django through `boto3`.
3. Decide whether the games domain's DNS lives on Cloudflare. If so, follow Render's wildcard instructions linked above.

**Environment variables**

| Name | Used by | Purpose |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | Both web services | `config.settings` or `config.settings_games` |
| `SECRET_KEY` | Both | Django signing key |
| `DATABASE_URL` | Both | Postgres connection |
| `REDIS_URL` | Platform | Relay rooms |
| `PLATFORM_ORIGIN` | Both | The platform's address, for links and allowed origins |
| `GAMES_BASE_DOMAIN` | Both | The purchased domain; never hardcoded |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | Both | Asset storage |

## Build order

Run three short spikes before committing to the design, because each tests an assumption the rest depends on.

**Spikes**

1. **Git in Postgres.** Store Git objects in Postgres through Dulwich. Prove `git push`, `git clone`, and a server-side merge with a conflict.
2. **Remote MCP.** Stand up a remote MCP server with one tool and a login. Connect it from Codex and from Claude Code, and note exactly what each requires of the login flow.
3. **Wildcard serving.** Point the purchased domain's wildcard at a Render service and serve a different file per subdomain.

**Milestones**

1. **Solo loop.** Accounts, projects, MCP workspace tools, drafts, and a preview link. Done when your agent builds a Three.js game on the platform and you play it at a link.
2. **History.** Checkpoints, restore, and Git push and clone. Done when you import an existing game by pushing it.
3. **Collaboration.** Invites, roles, proposals with their own previews, accept, and conflict handling. Done when a friend's agent contributes a change and you accept it after playing it.
4. **Publishing.** Stable published links, play-only access, and the arcade page.
5. **Assets.** Uploads to R2 and references from game code.
6. **Player data.** The SDK with player and game stores, guest players, and test and live environments.
7. **Relay rooms.** WebSocket relay, room calls in the SDK, and `create_room` in MCP. Done when you and a friend see each other in the same game.

Nothing before milestone 7 depends on multiplayer, so it comes last even though it is in v1.

## Open questions

None of these blocks starting. The first group should be answered during the spikes; the rest can wait until the milestone that needs them.

**Answer during the spikes**

- [ ] Does Dulwich handle server-side merges well enough, or does merging run the real `git` program?
- [ ] What login flow do Codex and Claude Code require of a remote MCP server? Which agents must work on day one?
- [ ] Are drafts confirmed as the model, or should every MCP edit be a commit?
- [ ] Does the relay run in Django Channels or a small Node service?
- [ ] Is the React app a separate static site or served by Django?

**Collaboration**

- [ ] What are the final roles and the exact permission switches?
- [ ] What does a non-developer see during a conflict, and how is the owner's agent handed the conflicting files?
- [ ] What does forking copy: code only, or assets and history too?
- [ ] Can the agent see the running game, such as console errors or screenshots? Useful, with no strong opinion yet.

**Preview and access**

- [ ] How exactly do private preview links authenticate on the games domain?
- [ ] What is the access model: owner-only, invited players, unlisted link, public listing?
- [ ] What preview latency is acceptable? Not a concern yet.

**Player data**

- [ ] Is the generic JSON store enough, or do creators need structured options too?
- [ ] What happens to old saves when game code changes their shape?
- [ ] How do guest players become accounts without losing progress?
- [ ] When do cheatable leaderboards start to matter?

**Portability**

- [ ] What does an export contain, and in what format do saves leave?
- [ ] Does a self-hostable adapter ship in v1, or only the browser-storage one?
- [ ] What happens to player identity when a game moves off the platform?
- [ ] How much of the platform is open source?

**Infrastructure**

- [ ] What are the size limits for a project, a file and an asset?
- [ ] What is the monthly cost ceiling? No limit set yet, within reason.
- [ ] Does the platform app get its own domain later?
- [ ] Which other game stacks are supported beyond static JavaScript, such as WebAssembly exports?

**Before opening to strangers**

- [ ] Moderation, takedowns, minors and terms of service.
- [ ] License terms: narrow operating permissions, deletion and unpublishing behavior, and separate choices for marketing, model training and remixing.
- [ ] Public Suffix List registration for the games domain.
- [ ] Whether to host creator-written server code or connect external back ends.

## Longer-term direction

V1 is deliberately narrow, but the original overview sets a direction that v1 should not close off.

**What creators should eventually be able to make**

- **Persistent characters and saves:** resume a campaign on another device with inventory and progress intact.
- **Persistent shared worlds:** return to the same island after everyone has logged off and find other players' changes.
- **Multiplayer sessions:** a room for tonight and a campaign that survives for months are distinct things.
- **Custom game logic:** some games need only static hosting, others shared storage, and ambitious ones a server that enforces rules or simulates a world.

A one-evening experiment is the easiest case and should not be the ceiling.

**Ownership and portability**

- The platform is a convenience creators can leave. They keep the rights they have in their games.
- For a simple game, leaving means editable source, assets, history and a runnable build. Real Git and static files already provide this.
- For a game using platform services, a ZIP of the front end is only a partial export. The real test: move the game to another host, restore its saves and leaderboard, and play another round with our service disconnected.
- A documented SDK, exportable data formats and self-hostable core services are the candidate ways to meet that test.
- Asset licenses travel with the assets. The platform cannot grant rights a creator does not hold.

**Three lifecycles kept separate**

Game source, published builds and live player data each change on their own schedule. V1 already separates them: source in Git, published versions as marked commits, and player data keyed to the game with test and live environments.

**Ideas considered and not chosen for v1**

- **Forgejo** as the Git host. Replaced by Git objects in Postgres, which avoids a persistent disk on Render.
- **Colyseus** for multiplayer. Replaced by relay rooms, which need no creator-written server code.
- **Hosted development sandboxes.** Replaced by the platform-as-workspace model.

**Where this sits among incumbents**

No single feature is new. Roblox has collaborative creation, team playtesting and MCP support for outside agents. PlayCanvas combines browser collaboration, MCP and exportable builds. Fortnite's UEFN shows the appeal of editing and playing together. Astrocade pairs AI-assisted creation with a discovery feed. Itch.io is a strong baseline for hosting and restricted sharing. Summoned Games and OriginGame cover parts of the agent workflow.

The proposed value is the combination: a group brings its own agents and web-game stack, collaborates on a private project, plays the same revision together, uses shared game services, optionally reaches players through an arcade, and keeps a credible path to independent hosting. Whether that combination is differentiated enough remains an open question.
