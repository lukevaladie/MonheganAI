"""A small playable starting point shared by the web maker and demo seed."""
from html import escape
from pathlib import Path

from workspace import service


INDEX = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Puffin Dash</title>
<style>html,body{margin:0;height:100%;background:#111;overflow:hidden}canvas{display:block;width:100%;height:100%}</style>
<canvas id="game"></canvas>
<script type="module" src="js/game.js"></script>
</html>
"""

GAME = """// Puffin Dash: steer with the arrow keys or by touching either side of the screen.
const canvas = document.getElementById('game');
const ctx = canvas.getContext('2d');
let steer = 0, x = 0, score = 0, best = Number(localStorage.getItem('best') || 0), over = false;
const rocks = [];

addEventListener('keydown', (e) => { if (e.key === 'ArrowLeft') steer = -1; if (e.key === 'ArrowRight') steer = 1; if (over && e.key === ' ') restart(); });
addEventListener('keyup', () => { steer = 0; });
addEventListener('pointerdown', (e) => { if (over) restart(); else steer = e.clientX < innerWidth / 2 ? -1 : 1; });
addEventListener('pointerup', () => { steer = 0; });

function restart() { rocks.length = 0; score = 0; x = 0; over = false; }

function frame() {
  const w = (canvas.width = innerWidth), h = (canvas.height = innerHeight);
  const sea = Math.min(w * 0.7, 460), left = (w - sea) / 2;
  if (!over) {
    x = Math.max(-1, Math.min(1, x + steer * 0.035));
    score += 1;
    if (score % 34 === 0) rocks.push({ x: Math.random() * 2 - 1, y: -40 });
    for (const rock of rocks) rock.y += 5 + score / 600;
    while (rocks.length && rocks[0].y > h + 40) rocks.shift();
  }
  const px = left + sea / 2 + x * (sea / 2 - 24), py = h - 110;
  ctx.fillStyle = '#111'; ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = '#1d1d1d'; ctx.fillRect(left, 0, sea, h);
  ctx.fillStyle = '#fff'; ctx.fillRect(left - 6, 0, 6, h); ctx.fillRect(left + sea, 0, 6, h);
  for (const rock of rocks) {
    const rx = left + sea / 2 + rock.x * (sea / 2 - 24);
    ctx.fillStyle = '#fff'; ctx.fillRect(rx - 20, rock.y - 14, 40, 28);
    if (!over && Math.abs(rx - px) < 34 && Math.abs(rock.y - py) < 30) { over = true; best = Math.max(best, score); localStorage.setItem('best', best); }
  }
  ctx.fillStyle = '#fff'; ctx.fillRect(px - 16, py - 20, 32, 40);          // the puffin
  ctx.fillStyle = '#111'; ctx.fillRect(px - 16, py - 20, 32, 14);
  ctx.fillStyle = '#f2811d'; ctx.fillRect(px - 6, py - 30, 12, 10);
  ctx.fillStyle = '#fff'; ctx.font = '600 18px ui-monospace, monospace';
  ctx.fillText('SCORE ' + Math.floor(score / 10) + '   BEST ' + Math.floor(best / 10), 20, 34);
  if (over) { ctx.font = '700 28px ui-monospace, monospace'; ctx.fillText('Bumped. Tap or press space.', left + 16, h / 2); }
  requestAnimationFrame(frame);
}
frame();
"""


def seed_puffin(user, project):
    slug = project.slug
    service.write_file(user, slug, "index.html", INDEX.replace("<title>Puffin Dash</title>", f"<title>{escape(project.name)}</title>"))
    service.write_file(user, slug, "js/game.js", GAME)
    cover = Path(__file__).parent / "demo_covers" / "puffin-dash.png"
    service.write_file(user, slug, "cover.png", cover.read_bytes())
    service.save_checkpoint(user, slug, "First playable")
    fields = service.arcade_details(project, player_mode="solo", cover_path="cover.png",
                                    how_to_play="Steer with the arrow keys or touch either side of the screen.")
    project.save(update_fields=fields)
