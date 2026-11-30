"""Creates a demo account with two small published games, one of them multiplayer,
so a fresh install has something to look at and to copy from.

    python manage.py demo                # user "demo", password "puffin-demo-pass"
    python manage.py demo --password …   # choose the password

Safe to run again: it leaves an existing demo account and game alone.
"""

from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from projects.models import Project
from projects.starter import seed_puffin
from workspace import service

POND_INDEX = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shared Pond</title>
<style>html,body{margin:0;height:100%;background:#09090b;overflow:hidden;touch-action:none}canvas{display:block;width:100%;height:100%}</style>
<canvas id="pond"></canvas>
<script type="module" src="js/pond.js"></script>
</html>
"""

POND = """// Shared Pond: everyone who opens the same link is a square in the same pond.
// Move with the arrow keys, or drag. Open the page in a second tab to see it work.
import * as monhegan from '/_platform/sdk.js';

const canvas = document.getElementById('pond');
const ctx = canvas.getContext('2d');
const keys = new Set();
const others = new Map();            // participant id -> { name, x, y }
const me = { x: 0.3 + Math.random() * 0.4, y: 0.3 + Math.random() * 0.4 };
let status = 'connecting', sent = '';

addEventListener('keydown', (e) => keys.add(e.key));
addEventListener('keyup', (e) => keys.delete(e.key));
addEventListener('pointermove', (e) => { if (e.buttons) { me.x = e.clientX / innerWidth; me.y = e.clientY / innerHeight; } });

const room = await monhegan.joinRoom();
room.onStatus((next) => { status = next; });
room.onJoin((someone) => { others.set(someone.id, { name: someone.name, x: 0.5, y: 0.5 }); sent = ''; });
room.onLeave((someone) => others.delete(someone.id));
room.onMessage((position, from) => { const other = others.get(from.id); if (other) Object.assign(other, position); });

// Tell the others where we are, a dozen times a second, and only when it has changed.
setInterval(() => {
  const position = JSON.stringify({ x: +me.x.toFixed(3), y: +me.y.toFixed(3) });
  if (position !== sent && room.send(JSON.parse(position))) sent = position;
}, 80);

const colour = (id) => 'hsl(' + ([...id].reduce((sum, c) => sum + c.charCodeAt(0), 0) * 47) % 360 + ' 80% 62%)';

function square(x, y, fill, label) {
  const px = x * innerWidth, py = y * innerHeight;
  ctx.fillStyle = fill; ctx.fillRect(px - 14, py - 14, 28, 28);
  ctx.fillStyle = '#a1a1aa'; ctx.font = '12px system-ui, sans-serif'; ctx.textAlign = 'center';
  ctx.fillText(label, px, py - 22);
}

function frame() {
  canvas.width = innerWidth; canvas.height = innerHeight;
  const step = 0.006;
  if (keys.has('ArrowLeft')) me.x -= step; if (keys.has('ArrowRight')) me.x += step;
  if (keys.has('ArrowUp')) me.y -= step; if (keys.has('ArrowDown')) me.y += step;
  me.x = Math.max(0.02, Math.min(0.98, me.x)); me.y = Math.max(0.05, Math.min(0.97, me.y));
  for (const [id, other] of others) square(other.x, other.y, colour(id), other.name);
  square(me.x, me.y, '#ff8a1f', (room.me ? room.me.name : '') + ' (you)');
  ctx.textAlign = 'left'; ctx.fillStyle = '#ededf0'; ctx.font = '14px system-ui, sans-serif';
  const count = others.size + 1;
  ctx.fillText(status === 'connected' ? count + (count === 1 ? ' here. Open this link in another tab.' : ' here') : status + '...', 16, 28);
  requestAnimationFrame(frame);
}
frame();
"""


COVERS = Path(__file__).resolve().parents[2] / "demo_covers"


class Command(BaseCommand):
    help = "Seed the public arcade with a solo game and a multiplayer game."

    def add_arguments(self, parser):
        login = parser.add_mutually_exclusive_group()
        login.add_argument("--password", default="puffin-demo-pass")
        login.add_argument("--no-login", action="store_true", help="Give the new demo owner an unusable password.")

    @transaction.atomic
    def handle(self, *args, password, no_login, **options):
        user, created = User.objects.get_or_create(username="demo")
        if created:
            user.set_password(None if no_login else password)
            user.save()
        if not Project.objects.filter(slug="puffin-dash").exists():
            service.create_project(user, "Puffin Dash", "puffin-dash", "Steer the puffin between the rocks.")
            seed_puffin(user, Project.objects.get(slug="puffin-dash"))
            service.publish_version(user, "puffin-dash", listed=True)
        if not Project.objects.filter(slug="pond").exists():
            service.create_project(user, "Shared Pond", "pond", "Meet your friends in a pond where each player moves a colored square.")
            service.write_file(user, "pond", "index.html", POND_INDEX)
            service.write_file(user, "pond", "js/pond.js", POND)
            service.write_file(user, "pond", "cover.png", (COVERS / "pond.png").read_bytes())
            service.save_checkpoint(user, "pond", "A pond to share")
            service.publish_version(user, "pond", listed=True, player_mode="multiplayer", cover_path="cover.png",
                                    how_to_play="Move with the arrow keys or drag your square across the pond.")
        note = "sign-in disabled" if created and no_login else "password set" if created else "existing account"
        self.stdout.write(
            f'Demo account "demo" is ready ({note}), with two published games: '
            "puffin-dash, and pond, a multiplayer example."
        )
