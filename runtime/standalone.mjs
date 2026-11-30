import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { mkdir, readFile, realpath, stat } from 'node:fs/promises';
import http from 'node:http';
import { dirname, extname, isAbsolute, join, relative, resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';
import { WebSocket, WebSocketServer } from 'ws';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const manifest = JSON.parse(await readFile(join(root, 'manifest.json'), 'utf8'));
const publicRoot = await realpath(join(root, 'public'));
const host = process.env.HOST || '127.0.0.1';
const port = Number(process.env.PORT || 8080);
const localHost = ['127.0.0.1', 'localhost', '::1'].includes(host);
if (!localHost && !process.env.PUBLIC_ORIGIN) throw new Error('Set PUBLIC_ORIGIN to the full HTTPS origin for this host.');
const origin = new URL(process.env.PUBLIC_ORIGIN || `http://${host === '::1' ? '[::1]' : host}:${port}`);
if (!['http:', 'https:'].includes(origin.protocol) || origin.href !== origin.origin + '/') throw new Error('PUBLIC_ORIGIN must be an HTTP(S) origin without credentials or a path.');
if (!['localhost', '127.0.0.1', '[::1]'].includes(origin.hostname) && origin.protocol !== 'https:') throw new Error('Use an HTTPS reverse proxy for public hosting.');
const wsOrigin = origin.origin.replace(/^http/, 'ws');
const privateKey = process.env.GAME_ACCESS_KEY || '';
if (typeof manifest.private !== 'boolean') throw new Error('The manifest must declare whether this game is private.');
if (manifest.private && privateKey.length < 24) throw new Error('Private game. Set GAME_ACCESS_KEY to a fresh secret of at least 24 characters before starting.');
const game = String(manifest.slug);
const scope = `${game}/${manifest.revision}`;

const data = resolve(process.env.DATA_DIR || join(root, 'data'));
const inside = (base, target) => {
  const rel = relative(base, target);
  return rel === '' || (!isAbsolute(rel) && rel !== '..' && !rel.startsWith('../') && !rel.startsWith('..\\'));
};
await mkdir(data, { recursive: true, mode: 0o700 });
if (inside(publicRoot, await realpath(data))) throw new Error('DATA_DIR must be outside public/.');
const db = new DatabaseSync(join(data, 'game.sqlite'));
db.exec(`PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS names (game TEXT NOT NULL, player TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(game,player));
CREATE TABLE IF NOT EXISTS saves (game TEXT NOT NULL, owner TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(game,owner,key));`);
db.prepare("INSERT OR IGNORE INTO config VALUES ('signing-key', ?)").run(randomBytes(32).toString('hex'));
const secret = Buffer.from(db.prepare("SELECT value FROM config WHERE key='signing-key'").get().value, 'hex');
const nonce = () => randomBytes(16).toString('hex');
const sign = (type, value) => createHmac('sha256', secret).update(JSON.stringify([game, type, value])).digest('base64url');
const equal = (a, b) => timingSafeEqual(createHash('sha256').update(a).digest(), createHash('sha256').update(b).digest());
const guestToken = id => id + '.' + sign('guest', id);
function guest(token) {
  if (typeof token !== 'string' || !/^[a-f0-9]{32}\.[\w-]{43}$/.test(token)) return null;
  const id = token.split('.')[0];
  return equal(token, guestToken(id)) ? id : null;
}
function player(id) {
  const row = db.prepare('SELECT name FROM names WHERE game=? AND player=?').get(game, id);
  return { id, name: row?.name || 'Guest ' + (1000 + parseInt(id.slice(0, 8), 16) % 9000), guest: true };
}
function cookie(req, key) {
  return (req.headers.cookie || '').split(';').map(s => s.trim()).find(s => s.startsWith(key + '='))?.slice(key.length + 1);
}
function setCookie(res, key, value, maxAge) {
  const flags = origin.protocol !== 'https:' ? 'SameSite=Lax' :
    (key === 'mh_access' ? 'SameSite=Lax; Secure' : 'SameSite=None; Secure; Partitioned');
  res.setHeader('Set-Cookie', `${key}=${value}; Path=/; Max-Age=${maxAge}; HttpOnly; ${flags}`);
}
function mayPlay(req) {
  if (!manifest.private) return true;
  const token = cookie(req, 'mh_access') || '';
  const [expiry, mac] = token.split('.');
  return /^\d{13}$/.test(expiry) && Number(expiry) > Date.now() && mac && equal(mac, sign('access-' + privateKey, expiry));
}
function error(code, message) { return Object.assign(new Error(message), { status: code }); }
function json(res, status, value) {
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(value));
}
async function body(req, limit = 64 * 1024 + 64) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > limit) throw error(413, 'Request body is too large.');
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}
async function object(req) {
  let value;
  try { value = JSON.parse(await body(req)); } catch (e) { throw e.status ? e : error(400, 'Send a JSON object.'); }
  if (value === null || typeof value !== 'object' || Array.isArray(value)) throw error(400, 'Send a JSON object.');
  return value;
}
function method(req, name) {
  if (req.method !== name) throw error(405, 'Use ' + name + '.');
}

const services = manifest.service_origins || [];
if (!Array.isArray(services) || services.some(s => typeof s !== 'string' || !/^(https|wss):\/\/[a-zA-Z0-9.-]+(:\d{1,5})?\/?$/.test(s))) throw new Error('Invalid external service origin in manifest.');
const external = services.map(s => new URL(s).origin).join(' ');
const policy = [
  "sandbox allow-scripts allow-same-origin allow-pointer-lock", "default-src 'self'", "base-uri 'self'", "object-src 'none'",
  "form-action 'none'", "frame-src 'none'", "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'", "style-src 'self' 'unsafe-inline'",
  `connect-src 'self' blob: data: ${wsOrigin} ${external}`, `img-src 'self' blob: data: ${external}`,
  `media-src 'self' blob: data: ${external}`, "font-src 'self' data:", "worker-src 'self' blob:",
  "frame-ancestors " + (manifest.private ? "'none'" : '*'),
].join('; ');
const mime = {
  html: 'text/html', htm: 'text/html', js: 'text/javascript', mjs: 'text/javascript', css: 'text/css', json: 'application/json',
  webmanifest: 'application/manifest+json', wasm: 'application/wasm', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg',
  svg: 'image/svg+xml', gif: 'image/gif', webp: 'image/webp', avif: 'image/avif', ico: 'image/x-icon', mp3: 'audio/mpeg',
  wav: 'audio/wav', ogg: 'audio/ogg', oga: 'audio/ogg', mp4: 'video/mp4', webm: 'video/webm', woff: 'font/woff', woff2: 'font/woff2',
  ttf: 'font/ttf', otf: 'font/otf', gltf: 'model/gltf+json', glb: 'model/gltf-binary', txt: 'text/plain', xml: 'application/xml',
};
async function serveFile(req, res, path) {
  if (!['GET', 'HEAD'].includes(req.method)) throw error(405, 'Use GET or HEAD.');
  if (/[\\:\0]/.test(path)) throw error(404, 'File not found.');
  let file = resolve(publicRoot, '.' + path);
  if (!inside(publicRoot, file)) throw error(404, 'File not found.');
  try {
    if ((await stat(file)).isDirectory()) file = join(file, 'index.html');
    file = await realpath(file);
    if (!inside(publicRoot, file) || !(await stat(file)).isFile()) throw new Error();
  } catch { throw error(404, 'File not found.'); }
  const extension = extname(file).slice(1).toLowerCase();
  res.writeHead(200, {
    'Content-Type': Object.hasOwn(mime, extension) ? mime[extension] : 'application/octet-stream',
    'Content-Security-Policy': policy, 'Cache-Control': 'no-store',
  });
  if (req.method === 'HEAD') return res.end();
  await pipeline(createReadStream(file), res);
}

let matches, rules;
try { rules = JSON.parse(await readFile(join(root, 'server/rules.json'), 'utf8')); }
catch (e) { if (e.code !== 'ENOENT') throw e; }
if (rules !== undefined) {
  const { startMatches } = await import('./matches.mjs');
  matches = await startMatches(0);
}
// A reservation is valid for this browser and origin. The proxy forwards only
// the exact room, process and SDK session assigned by the trusted backend.
const seats = new Map(), tickets = new Map(), rooms = new Map();
const roomName = name => typeof name === 'string' && /^[\w-]{1,60}$/.test(name);
const collect = setInterval(() => {
  for (const registry of [seats, tickets]) {
    for (const [key, entry] of registry) if (entry.expires < Date.now()) registry.delete(key);
  }
}, 30_000);
collect.unref();

async function store(req, res, id, match) {
  const [, area, key] = match;
  const owner = area === 'game' ? '' : id;
  if (key === undefined) {
    method(req, 'GET');
    return json(res, 200, { keys: db.prepare('SELECT key FROM saves WHERE game=? AND owner=? ORDER BY key').all(game, owner).map(r => r.key) });
  }
  if (!/^[\p{L}\p{N}_.:/-]{1,120}$/u.test(key)) throw error(400, 'Use 1–120 letters, digits, or . - _ : / for a key.');
  const args = [game, owner, key];
  const get = db.prepare('SELECT value FROM saves WHERE game=? AND owner=? AND key=?');
  if (req.method === 'GET') {
    const row = get.get(...args);
    return json(res, 200, { found: !!row, value: row ? JSON.parse(row.value) : null });
  }
  if (!['DELETE', 'PUT'].includes(req.method)) throw error(405, 'Use GET, PUT or DELETE.');
  const value = req.method === 'DELETE' ? null : (await object(req)).value;
  if (value === undefined) throw error(400, 'Supply a value.');
  if (value === null) db.prepare('DELETE FROM saves WHERE game=? AND owner=? AND key=?').run(...args);
  else {
    const encoded = JSON.stringify(value);
    if (Buffer.byteLength(encoded) > 65536) throw error(413, 'Each save can use up to 64 KiB.');
    const limit = area === 'game' ? 2000 : 200;
    if (!get.get(...args) && db.prepare('SELECT count(*) AS n FROM saves WHERE game=? AND owner=?').get(game, owner).n >= limit) throw error(409, 'This store is full.');
    db.prepare('INSERT INTO saves VALUES (?,?,?,?) ON CONFLICT(game,owner,key) DO UPDATE SET value=excluded.value').run(...args, encoded);
  }
  return json(res, 200, { found: value !== null, value });
}

const server = http.createServer(async (req, res) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=(), usb=()');
  try {
    if (req.headers.host !== origin.host) throw error(403, 'Use the configured game origin.');
    if (req.headers['service-worker'] === 'script') throw error(403, 'Service workers are disabled for hosted games.');
    let path;
    try { path = decodeURIComponent(new URL(req.url, origin).pathname); }
    catch { throw error(400, 'Invalid request path.'); }
    if (req.headers.origin && req.headers.origin !== origin.origin) throw error(403, 'Open this game from its own origin.');
    if (manifest.private && path === '/_platform/access') {
      method(req, 'POST');
      if (req.headers.origin !== origin.origin) throw error(403, 'Open the game to enter its access key.');
      if (!equal(new URLSearchParams(await body(req, 4096)).get('key') || '', privateKey)) throw error(403, 'That access key did not match.');
      const expiry = String(Date.now() + 12 * 3600_000);
      setCookie(res, 'mh_access', expiry + '.' + sign('access-' + privateKey, expiry), 12 * 3600);
      const next = new URL(new URL(req.url, origin).searchParams.get('next') || '/', origin);
      const back = next.origin === origin.origin && !next.pathname.startsWith('//') ? next.pathname + next.search : '/';
      res.writeHead(303, { Location: back, 'Cache-Control': 'no-store' }); return res.end();
    }
    if (!mayPlay(req)) {
      if (req.method !== 'GET' || !String(req.headers.accept).includes('text/html')) throw error(401, 'Unlock this private game in your browser.');
      res.writeHead(401, {
        'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin',
        'Content-Security-Policy': "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
      });
      const next = encodeURIComponent(req.url);
      return res.end(`<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>Private game</title><main><h1>This game is private.</h1><form method="post" action="/_platform/access?next=${next}"><label>Access key <input name="key" type="password" required></label> <button>Unlock game</button></form></main>`);
    }
    if (path === '/_platform/build') {
      method(req, 'GET');
      return json(res, 200, {slug:game, revision:manifest.revision});
    }
    if (path === '/' && new URL(req.url,origin).searchParams.has('release') &&
        new URL(req.url,origin).searchParams.get('release') !== manifest.revision) {
      throw error(409, 'This host is serving a different revision. Open the matching desktop build.');
    }
    if (path === '/_platform/session') {
      method(req, 'POST');
      const payload = await object(req);
      const id = guest(payload.token) || guest(cookie(req, 'mh_player')) || nonce();
      const token = guestToken(id);
      setCookie(res, 'mh_player', token, 400 * 86400);
      return json(res, 200, { player: player(id), environment: 'live', token });
    }
    const storePath = /^\/_platform\/store\/(player|game)(?:\/(.*))?$/.exec(path);
    if (storePath || ['/_platform/player', '/_platform/room-ticket', '/_platform/match-seat'].includes(path)) {
      const id = guest(/^Bearer (\S+)$/i.exec(req.headers.authorization || '')?.[1]);
      if (!id) throw error(401, 'Start a game session first.');
      if (storePath) return await store(req, res, id, storePath);
      if (path === '/_platform/player') {
        method(req, 'PUT');
        const name = String((await object(req)).name || '').trim().replace(/\s+/g, ' ').slice(0, 40);
        if (!name) throw error(400, 'Enter a player name.');
        db.prepare('INSERT INTO names VALUES (?,?,?) ON CONFLICT(game,player) DO UPDATE SET name=excluded.name').run(game, id, name);
        return json(res, 200, { player: player(id), token: guestToken(id) });
      }
      method(req, 'POST');
      const { room } = await object(req);
      if (!roomName(room)) throw error(400, 'Choose a room name of 1–60 letters, digits, underscores or hyphens.');
      if (path === '/_platform/room-ticket') {
        if (tickets.size >= 4096) throw error(429, 'The host is busy. Retry shortly.');
        const ticket = nonce();
        tickets.set(ticket, { id, room, expires: Date.now() + 60_000 });
        return json(res, 200, { url: wsOrigin + '/_platform/relay', ticket });
      }
      if (!matches) throw error(409, 'This game has no authoritative match rules.');
      if (seats.size >= 4096) throw error(429, 'The host is busy. Retry shortly.');
      let seat;
      try { seat = await matches.reserve({ scope, room, subject: id, rules }); }
      catch { throw error(409, 'The match could not reserve another seat. Try a new room.'); }
      seats.set(seat.sessionId, { id, path: `/${seat.processId}/${seat.roomId}`, expires: Date.now() + 60_000 });
      return json(res, 200, { seat, endpoint: origin.origin + '/_platform/match' });
    }
    if (path.startsWith('/_platform/match/') || path.startsWith('/matchmake/')) throw error(404, 'Use the game SDK to join a match.');
    return await serveFile(req, res, path);
  } catch (e) {
    if (res.headersSent) return res.destroy();
    json(res, e.status || 500, { error: e.status ? e.message : 'The game host could not finish this request.' });
  }
});

const relay = new WebSocketServer({ noServer: true, maxPayload: 16 * 1024 + 256, perMessageDeflate: false });
const send = (ws, event) => {
  if (ws.bufferedAmount > 256 * 1024) return ws.terminate();
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(event));
};
function joinRelay(ws, grant) {
  ws.on('error', () => ws.terminate());
  const peers = rooms.get(grant.room) || new Map();
  if (peers.size >= 32) {
    send(ws, { type: 'error', error: 'This room is full.' });
    return ws.close(4409);
  }
  const me = { id: nonce(), playerId: grant.id, name: player(grant.id).name, guest: true };
  send(ws, { type: 'welcome', you: me });
  for (const [peer, other] of peers) {
    send(peer, { type: 'join', player: me });
    send(ws, { type: 'join', player: other });
  }
  peers.set(ws, me);
  rooms.set(grant.room, peers);
  let second = 0, sent = 0, lastPresence = 0;
  ws.on('message', (buf, binary) => {
    if (binary) return;
    let msg;
    try { msg = JSON.parse(buf.toString()); } catch { return; }
    if (!msg || typeof msg !== 'object') return;
    const now = Date.now();
    if (Math.floor(now / 1000) !== second) {
      second = Math.floor(now / 1000);
      sent = 0;
    }
    if (++sent > 90) return;
    if (msg.type === 'here' && now - lastPresence >= 5000) {
      lastPresence = now;
      for (const peer of peers.keys()) if (peer !== ws) send(peer, { type: 'here', player: me });
    } else if (msg.type === 'send' && Object.hasOwn(msg, 'data')) {
      for (const [peer, other] of peers) {
        if (peer !== ws && (!msg.to || msg.to === other.id)) {
          send(peer, { type: 'message', from: me.id, data: msg.data });
        }
      }
    }
  });
  ws.on('close', () => {
    peers.delete(ws);
    for (const peer of peers.keys()) send(peer, { type: 'leave', player: me });
    if (!peers.size) rooms.delete(grant.room);
  });
}

server.on('upgrade', (req, socket, head) => {
  const deny = () => socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');
  if (req.headers.host !== origin.host || req.headers.origin !== origin.origin || !mayPlay(req) ||
    req.headers['sec-websocket-version'] !== '13' || !/^[a-zA-Z0-9+/]{22}==$/.test(req.headers['sec-websocket-key'] || '')) return deny();
  let url;
  try { url = new URL(req.url, origin); } catch { return deny(); }
  const browser = guest(cookie(req, 'mh_player'));
  if (!browser) return deny();
  if (url.pathname === '/_platform/relay') {
    const token = url.searchParams.get('ticket'), grant = tickets.get(token);
    if (!grant || grant.id !== browser || grant.expires < Date.now()) return deny();
    tickets.delete(token);
    return relay.handleUpgrade(req, socket, head, ws => joinRelay(ws, grant));
  }
  const id = url.searchParams.get('sessionId'), seat = seats.get(id);
  if (!matches || !seat || seat.id !== browser || seat.expires < Date.now() ||
    url.pathname !== '/_platform/match' + seat.path) return deny();
  // joinMatch requests a fresh reservation for the same guest on reconnect.
  seats.delete(id);
  const upstream = http.request({
    host: '127.0.0.1', port: matches.port, path: seat.path + url.search, method: 'GET',
    headers: { connection: 'Upgrade', upgrade: 'websocket', 'sec-websocket-version': '13', 'sec-websocket-key': req.headers['sec-websocket-key'] }
  });
  socket.on('error', () => socket.destroy());
  socket.once('close', () => upstream.destroy());
  upstream.on('error', () => socket.destroy());
  upstream.on('response', response => { response.resume(); socket.destroy(); });
  upstream.setTimeout(5000, () => upstream.destroy());
  upstream.on('upgrade', (response, remote, first) => {
    remote.setTimeout(0);
    remote.on('error', () => socket.destroy());
    remote.on('close', () => socket.destroy());
    socket.on('close', () => remote.destroy());
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${response.headers['sec-websocket-accept']}\r\n\r\n`);
    if (first.length) socket.write(first);
    if (head.length) remote.write(head);
    remote.pipe(socket).pipe(remote);
  });
  upstream.end();
});

server.listen(port, host, () => console.log(`Game available at ${origin.origin}`));
