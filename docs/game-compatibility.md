# How an agent should check whether a game will run

For SDK versions, updates to an existing game, and the runtime included in a download, see [What happens when the platform updates](../sdk/README.md#what-happens-when-the-platform-updates).

## Recommendation

Identify what must run during play. For an existing game, build the intended browser output, serve those files over HTTP and try a representative play session. The agent can do this from the creator’s folder using its existing tools. Then choose the services the game actually needs.

The MCP instructions describe local builds, the root entry point, storage, relay rooms and declarative match rules. The transfer tool also tells the agent to include `server/rules.json` for a managed match. The client-discovery trials below remain a proposed way to evaluate how agents apply that guidance.

## What runs today

The game host resolves the address to a published commit, checkpoint or draft and serves files in its tree. A directory can resolve to its own `index.html`. Client-side routes need a corresponding entry file. The host reserves `/_platform/` and `/_assets/`. The SDK provides identity, test/live storage, relay rooms and authoritative matches for supported declarative rules. [File serving](../backend/serving/views.py) · [Routes](../backend/serving/urls.py) · [SDK](../sdk/README.md)

Build tools run before upload. Bundle executable browser dependencies with the game. A managed Colyseus match runs the revision’s `server/rules.json`. Games that need their own Node process, Python application, database or other API during play require a separately operated service. Owners can declare its HTTPS or WSS origin. Inspection covers the uploaded build and rules. [Managed rules and limits](portable-games.md#write-an-authoritative-game) · [Browser policy](../backend/serving/policy.py)

## What the hosted browser sandbox refuses

An agent can read this list from the connector with `get_game_requirements`. The getting-started guide has creators ask for it before the first build prompt.

Every hosted game page is served with a restrictive policy, whether it is opened directly or embedded. Check a game against this list before sending it.

- `alert`, `confirm` and `prompt` do nothing. Draw dialogs in the page.
- Forms cannot submit and the page cannot open popups, new tabs or downloads. Read input values in script.
- Scripts, styles, fonts, images and media load from the game’s own files. Requests go to the game’s own address, the relay, its managed match, and external origins a moderator approved for that revision. Bundle libraries and fonts with the build.
- `eval` and `new Function` are blocked. WebAssembly compiles normally.
- Service workers, WebRTC peer connections, camera, microphone, location, screen capture, USB, HID, serial, Bluetooth and MIDI are unavailable.
- Pages are not cross-origin isolated, so `SharedArrayBuffer` and threaded WebAssembly builds do not run. Export engine builds without threads.
- Other games’ pages cannot be framed, and a private game cannot be embedded.

Size limits: 2 MiB for a file written through MCP, 5 MiB for a file in Git, 50 MiB and 20,000 objects for one push, 100 MiB and 2,000 files for a build, and 25 MB for an uploaded asset. Saves are limited to 64 KB a value, 1 MiB a player and 8 MiB of shared values for each game. [Browser policy](../backend/serving/policy.py)

## Three decisions an agent can explain

| Game | Before building | What to verify on import | What the creator hears |
| --- | --- | --- | --- |
| One HTML file | Use browser APIs. Add the SDK only for a feature the game needs. | Identify root `index.html`, serve the file over HTTP, open it, play a turn and inspect console and network errors. Check any external dependencies. | “I played a round from the single HTML file. It’s ready to send.” No question is needed when the game is self-contained and the destination is clear. |
| Vite browser project | Keep Vite and npm in the local build. Plan to send the finished browser files. | Inspect the project’s actual build script and configured output directory. Build with its package manager, serve only the output root, load a nontrivial scene, and check generated JS, CSS, images and URL bases. Stop the dev server so a proxy cannot mask a missing API. | “The production build runs from static files. I’ll send the contents of its output folder and keep your source checkout intact.” Ask which build mode or external API to use only if configuration leaves it ambiguous. [Vite deployment guide](https://vite.dev/guide/static-deploy.html) |
| Multiplayer game | Determine who owns shared state. Choose relay messages, managed authoritative rules, or an external server according to the game. | Play a round in two isolated sessions on the same revision and room. Check who decides the outcome and whether both players see it. For an existing custom server, identify any required endpoints. | For a managed match, report the actions and server-updated state you observed. For a missing service, explain what failed and ask where the creator wants to host it. |

During this investigation, headless Edge played a one-file score game from a static HTTP root. A separate Vite fixture built locally, then a click advanced its score and its generated stylesheet loaded with only `dist` served. A third fixture used an HTTP match process to share a move between two browser contexts. Serving the same HTML without that process loaded the page in both contexts and failed both match requests. The full MonheganAI journey separately verified a two-browser relay game on a private checkpoint.

A successful build or first page load cannot establish that every level, dynamically loaded asset, login, multiplayer path, or external API works. Report exactly what ran. For games using the SDK, a local fallback can mask missing platform services. Confirm platform identity, relay and saves on an actual checkpoint with two isolated sessions when those features matter.

## Discovery in Claude Code and Codex

| Option | Connected before building | First connected after the game exists | Cost and blind spot |
| --- | --- | --- | --- |
| Existing MCP guidance | Both clients receive server instructions on initialization, including the runtime contract. | The transfer tool describes the files and managed rules to send. | Reuses the local workspace and normal send request. Guidance can be overlooked or truncated. |
| Local compatibility checker | The same instructions could direct either client to run a documented, versioned checker when a project first has files. A remote MCP call alone cannot inspect a local folder. | The send tool could point the agent to the checker before transfer. Report the candidate output directory, missing local assets, likely backend dependencies and evidence of a static smoke test. | More repeatable for common stacks, with packaging, updates and false positives. Static scans cannot resolve every dynamically assembled service URL or decide who will host it. |
| Optional starter | Either client could discover a starter through the initial guidance when the creator asks for a new game. A static entry point and a small relay example would establish a working starting point. | A starter adds little to an existing game. The agent would still need to inspect the delivered artifact and runtime services. | Good for learning the SDK. Choosing a template per import adds friction and cannot diagnose an existing server dependency. |

Claude Code documents that with tool search, tool names and server instructions can be available before full tool descriptions. It also documents truncation limits, which favor putting critical guidance first. Codex documents support for initialization instructions alongside MCP tools. These are discovery mechanisms. Whether a model acts on the guidance for a particular prompt still needs client-level evaluation. [Claude Code MCP tool search](https://code.claude.com/docs/en/mcp#scale-with-mcp-tool-search) · [Codex MCP support](https://developers.openai.com/codex/mcp/)

An agent building before MCP is connected cannot receive those instructions at design time. Make connecting the agent the first onboarding step and describe static hosting there. On a late connection, the normal send path is the first reliable opportunity to catch runtime dependencies. Try all three fixtures in fresh conversations with each client, once connected from the start and once connected only for sharing. Record whether the agent runs the build, selects the right directory, and surfaces the server dependency before saying the game is ready. Consider a local checker if these trials repeatedly miss the same detectable issue.
