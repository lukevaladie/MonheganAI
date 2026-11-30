# Front end

The React and TypeScript app serves the public arcade, game listings, getting-started guide and agent connection instructions. Signed-in creators manage projects, invitations, proposals, releases and exports in the workshop.

```bash
npm ci
npm run dev      # http://localhost:5173, with /api, /mcp and /git proxied to Django on :8000
npm run build    # writes dist/, which Django serves in production
npm run lint
```

- `src/brand.ts` holds the product name.
- `src/routes.tsx` lists every page. `/getting-started` walks through connecting a coding agent, building a paddle game, playtesting, publishing and exporting. Its keyboard- and touch-playable Paddle Rally preview runs entirely in the browser. Reach it from **Getting started** in the main navigation, the homepage’s first feature tile, Connect, or the footer. Public game pages have one **Play** action. Multiplayer invitations belong inside the game. Account links publisher verification and terms. The footer also links privacy information and player safety reporting.
- `src/styles/tokens.css` holds the colours, type and spacing everything else is built from.
- The homepage pier uses a 64-frame pixel-art sprite sheet and a still for reduced motion. The headline cycles through game types, holds on “any game” and repeats. The motion toggle pauses both animations. To redraw both WebP assets, run `python design/puffin-pier/build.py` from the repository root with Pillow installed. The assets are committed, so the frontend build can use them directly.
- `src/lib/api.ts` handles workshop API requests. The asset uploader also sends file bytes directly to the upload URL returned by the API.
