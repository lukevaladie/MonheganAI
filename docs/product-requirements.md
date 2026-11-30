# MonheganAI product requirements

Updated November 29, 2026. These requirements describe the creator and player experience. See the [README](../README.md#what-works) for implemented features and the [product and multiplayer roadmap](roadmap.md) for the six agreed priorities, the open-source direction and the acceptance tests for self-hosted and authoritative multiplayer.

## Bring a local game to MonheganAI

A creator works in their own coding agent, with its native file search, editor, and tests. From that same conversation they can ask “Put this game in a new MonheganAI project” or “Send this version to our existing racing game.” Both requests should end with a link to play the exact version they sent.

MCP is the creator's interface to Git. The MCP server identifies or creates the project and tells the signed-in agent where it may send a version. The agent has access to the local workspace and runs the transfer using Git. It handles repository setup, checkpoints, branches, and pushes, including for a game folder that has never used Git. The creator can complete the whole workflow without entering a Git command or choosing a remote or branch name. Existing MCP file-editing tools are secondary to this workflow.

### Hosted multiplayer and solo play

The agent sends the browser build and `server/rules.json` in one Git checkpoint. MonheganAI validates the rules and runs them on Colyseus. Players send inputs through `joinMatch()` and receive the same server-computed state. For games that simulate in the browser, `joinRoom()` exchanges messages between participants. Owners can export either kind with its working server. [Write and host a match](portable-games.md)

One release can offer both local practice and online play. The air-hockey example starts a fresh online match when the player chooses multiplayer. The public game page has one **Play** action. The game chooses how players switch modes or invite a friend. Continuing an existing solo round from a validated snapshot is future work. [Solo and multiplayer plans](roadmap.md#solo-and-multiplayer-in-the-same-game)

## Share a build

The source distribution includes a self-hostable workshop. Two creators must be able to review and publish a game using their agents on that installation, restore the released Git revision from an owner handoff, and play the same game together on an independent host. [Self-hosting and acceptance test](self-hosting.md)

The agent is the primary creation and publishing interface. The Getting started guide is linked from the main navigation and uses a playable paddle-game walkthrough. Players open games with one Play action. Multiplayer games provide invitations or a lobby inside the game. A creator with a self-contained HTML file can drop it or use the file picker, choose access, and share the resulting checkpoint. A shared checkpoint, a published release and a public arcade listing are separate decisions.

Public and unlisted games offer responsive embeds that follow a release or pin a revision. Feedback is an owner-controlled, per-game setting and defaults off. Only the info page accepts notes. Each note carries its revision and is read as player-supplied text. Moderators receive platform reports separately.

Hosted publishers verify their email and accept the publisher terms before authoring. ClamAV and static checks inspect game files and uploaded assets. An offline Chromium session exercises the sealed entry page. A moderator approves declared external origins per checkpoint. A new candidate must pass before play or publication. An already approved release can continue serving its sealed bytes during routine rescans. A confirmed adverse finding recalls the release. [Operating the scanner](scanner-operations.md)

Projects and checkpoints record their SDK/runtime version. Ongoing platform updates preserve old releases, and owners can export the matching runtime. See [SDK versioning](../sdk/README.md#what-happens-when-the-platform-updates) for update and save-data behavior.

## Collaborate and playtest

A friend can accept an invite, bring their own agent, try a change locally, and ask “Let’s test my version together.” For multiplayer games, one link should put both people in the same room on that revision. A contributor can then offer it to the owner, who can play it, see what changed, and accept the exact revision reviewed. Publishing is a separate owner decision, so friends can keep testing while players enjoy the current release.

Owners should be able to delegate proposal review while still requiring the reviewer's own work to go through a proposal. Direct writes to shared history, deleting assets used by a release, and publishing each need a clear owner control. A project invite should take a first-time friend through account creation and into the promised role in a single flow.

For projects whose owners allow remixing, a fork should give its creator an independently owned, playable game that credits the original. A fork starts from the published snapshot, or the shared head for collaborators before first publication. Its uploaded assets are copied. Player saves and multiplayer sessions belong to their respective games.

## Public arcade and private games

- **Public games.** An owner can publish to the arcade and share a stable link. A visitor can browse and play as a guest. With a single-digit catalog, the first arcade should show every listed game in one browsable list. Each entry should tell visitors what the game is, who made it, how many plays it has, and how to play. A cover image or screenshot and labels for the supported play modes help visitors choose.
- **Private games.** An owner can keep a game playable only by the owner and invited people. It stays out of the public arcade. Someone who receives a forwarded game, preview, or room link must still have play access. A play invitation alone grants no editing or publishing rights.
- **Play counts.** One play starts with a real primary pointer press or gameplay keypress in a visible, top-level public release. A shared link counts, including an unlisted game's link. Browsing, opening a room, refreshing and interacting with previews add zero. The game server supplies the listener for SDK and non-SDK games alike.
- **Session window.** Tabs of the same browser share a session for each game. After 30 minutes without qualifying input, the next action starts a new play. Each guest in a room can start their own play. Totals carry across releases, begin when counting is enabled and start at zero for a fork. The stored record contains a game ID and a random session ID.

For early discovery, a visitor should be able to scan the whole arcade, spot a game to play with a friend, and share it. itch.io shows how genre and player-count information help visitors choose among browser games. Roblox tracks deliberate play with friends as a discovery signal. At our initial size, these examples support clear game descriptions and an easy invitation to play together. More elaborate search, feeds, and ranking can wait for evidence that visitors struggle to find a game. [itch.io multiplayer arcade](https://itch.io/games/html5/tag-multiplayer) · [Roblox discovery guide](https://create.roblox.com/docs/discovery)

## Current creator capabilities

| What a maker can do today | Where to verify it |
| --- | --- |
| Bring a game folder from Claude Code or Codex. The agent sends browser-ready files through Git and returns a link to the exact checkpoint. A contributor’s send creates or updates a proposal. | [Transfer workflow](../backend/workspace/transfers.py) and [agent tools](../backend/mcp_server/server.py) |
| Drop or pick a self-contained HTML file, choose access and share its inspected checkpoint. | [Upload page](../frontend/src/pages/Upload.tsx) and [hosting verification](../scripts/verify_hosting.py) |
| Embed a public or unlisted game on another site. Choose a pinned version or the latest release. Enable playtest feedback on the info page and read notes through the workspace or agent. | [Sharing guide](local-development.md#share-embed-and-collect-feedback) and [hosting verification](../scripts/verify_hosting.py) |
| Inspect a revision's scan result before sharing it. Player safety reports go to moderators independently of the feedback setting. | [Scanner operations](scanner-operations.md) and [serving checks](../backend/serving/test_safety.py) |
| Invite players to private builds, give contributors their own drafts and delegate review to editors. Project owners control publishing, listing, access and remix permissions. | [Membership roles](../backend/projects/models.py), [private access](../backend/serving/access.py) and [project operations](../backend/workspace/service.py) |
| See a hosted draft reload while editing. Read browser errors for its current version, review text diffs, merge a specific reviewed revision and republish an earlier checkpoint at the same address. | [Workspace operations](../backend/workspace/service.py) and [game hosting](../backend/serving/views.py) |
| Share a room on a checkpoint or published game. Use relayed messages for browser-run games or send player inputs to a Colyseus match that owns the state and score. | [SDK guide](../sdk/README.md) and [air-hockey verification](../scripts/verify_air_hockey.py) |
| Export an inspected checkpoint, its assets and a standalone server with guest identities, persistent saves and cross-device multiplayer. An owner can also package the checkpoint as a Windows x64 app for offline play or configure a matching online host. | [Independent hosting](portable-games.md#download-and-run-a-checkpoint) and [Windows export](portable-games.md#export-a-windows-app) |
| Build export or import into a game using the SDK’s JSON stores. A running game can list keys and read or write the current player’s progress and the game’s shared state. Drafts and checkpoints use test data. Publishing or rolling code back preserves live saves. | [Data environments and store API](../backend/gamedata/views.py) and [SDK storage methods](../sdk/monhegan.js) |
| Publish a shareable game page with instructions, art and credits. Guests can play by link, and the arcade counts actual play sessions. Enable remixing to give another maker an independent copy with its own assets, a fresh history and credit for the source revision. | [Arcade pages](../frontend/src/pages/Arcade.tsx), [play counting](../backend/arcade/) and [fork creation](../backend/workspace/service.py) |

## Implementation

Local game sends now use MCP and Git. Reviewers approve an exact revision, first-time friends can join games through project invitations, and owners control private play and remixing. A fork starts with a single playable snapshot and independent uploaded assets. The [collaboration guide](local-development.md) describes the permissions, migration defaults and transfer behavior.

The public arcade shows all listed public releases, newest publication first. Owners can supply controls, player mode and a cover at publication or from the Game page tab. Every published public game has a shareable info page. Multiplayer pages create a shared room on the stable published address. The [local development guide](local-development.md#public-arcade) includes the two-guest browser check. The [compatibility investigation](game-compatibility.md) covers guidance before building and when importing an existing game.

The November 29 production playtest used two signed-out Chrome guests on the custom domains. They found Shared Pond in the arcade, opened one room link, saw each other move and recorded two plays. Refreshing and moving again added zero. The original Render room link also opened on the custom game host with its room ID intact. [Live arcade](https://monheganai.com/arcade)
