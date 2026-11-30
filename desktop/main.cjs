'use strict'
const {app, BrowserWindow, Menu, dialog, protocol, session} = require('electron')
const fs = require('node:fs')
const path = require('node:path')
const {Readable} = require('node:stream')

const manifest = JSON.parse(fs.readFileSync(path.join(__dirname, 'game.json'), 'utf8'))
const publicRoot = path.join(__dirname, 'public')
const localOrigin = 'game://play'
const onlineOrigin = manifest.onlineOrigin
const appData = path.isAbsolute(process.env.APPDATA || '') ? process.env.APPDATA : app.getPath('appData')
const profile = path.join(appData, 'MonheganAI', 'Games', manifest.profile)
fs.mkdirSync(profile, {recursive:true})
app.setPath('userData', profile)
app.setPath('sessionData', profile)
app.setName(manifest.name)
app.enableSandbox()
app.commandLine.appendSwitch('disable-background-networking')
app.commandLine.appendSwitch('force-webrtc-ip-handling-policy','disable_non_proxied_udp')
protocol.registerSchemesAsPrivileged([{scheme:'game', privileges:{
  standard:true, secure:true, supportFetchAPI:true, corsEnabled:true, stream:true,
}}])

const mime = {
  '.html':'text/html', '.htm':'text/html', '.js':'text/javascript', '.mjs':'text/javascript',
  '.json':'application/json', '.css':'text/css', '.wasm':'application/wasm', '.png':'image/png',
  '.gif':'image/gif', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.svg':'image/svg+xml',
  '.webp':'image/webp', '.avif':'image/avif', '.mp3':'audio/mpeg', '.wav':'audio/wav',
  '.ogg':'audio/ogg', '.mp4':'video/mp4', '.webm':'video/webm', '.woff':'font/woff',
  '.woff2':'font/woff2', '.ttf':'font/ttf', '.otf':'font/otf', '.gltf':'model/gltf+json',
  '.glb':'model/gltf-binary', '.txt':'text/plain', '.webmanifest':'application/manifest+json',
}
const csp = [
  "default-src 'self'", "base-uri 'self'", "object-src 'none'", "form-action 'none'",
  "frame-src 'none'", "frame-ancestors 'none'", "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'",
  "style-src 'self' 'unsafe-inline'", "connect-src 'self' blob: data:", "img-src 'self' data: blob:",
  "media-src 'self' data: blob:", "font-src 'self' data:", "worker-src 'self' blob:",
].join('; ')
async function localFile(request) {
  const url = new URL(request.url)
  if (url.host !== 'play' || !['GET','HEAD'].includes(request.method)) return new Response(null,{status:404})
  try {
    let relative = decodeURIComponent(url.pathname).slice(1)
    if (!relative || relative.endsWith('/')) relative += 'index.html'
    if (relative.split('/').some(part => !part || part === '.' || part === '..' || /[\\:\x00]/.test(part))) {
      return new Response(null,{status:404})
    }
    const file = await fs.promises.realpath(path.join(publicRoot,relative))
    const rel = path.relative(publicRoot,file)
    if (path.isAbsolute(rel) || rel === '..' || rel.startsWith('..'+path.sep)) return new Response(null,{status:404})
    const info = await fs.promises.stat(file)
    if (!info.isFile()) return new Response(null,{status:404})
    const headers = {
      'Content-Type':mime[path.extname(file).toLowerCase()] || 'application/octet-stream',
      'Content-Security-Policy':csp, 'X-Content-Type-Options':'nosniff', 'Cache-Control':'no-store',
      'Content-Length':String(info.size),
    }
    return new Response(request.method === 'HEAD' ? null : Readable.toWeb(fs.createReadStream(file)), {headers})
  } catch { return new Response(null,{status:404}) }
}

let window, offlineSession, onlineSession, switching = false
function secureSession(ses) {
  ses.setPermissionRequestHandler((_contents,permission,callback) => callback(permission === 'clipboard-sanitized-write'))
  ses.setPermissionCheckHandler((_contents,permission) => permission === 'clipboard-sanitized-write')
  ses.setDevicePermissionHandler(() => false)
  ses.on('will-download',event => event.preventDefault())
}
function samePage(url,online) {
  const u = new URL(url)
  return online ? u.origin === onlineOrigin && u.protocol === 'https:' : u.protocol === 'game:' && u.host === 'play'
}
async function showGame(online) {
  if (switching) return
  switching = true
  let next
  try {
    let target = localOrigin+'/'
    if (online) {
      if (!onlineOrigin) throw new Error('Export this checkpoint with its shared HTTPS game origin to enable online play.')
      const response = await onlineSession.fetch(onlineOrigin+'/_platform/build', {
        redirect:'error', cache:'no-store', signal:AbortSignal.timeout(8000),
      })
      if (!response.ok) throw new Error('The game host could not confirm this revision. Check its address and access settings.')
      const reader = response.body.getReader()
      let bytes = 0, chunks = []
      for (;;) {
        const {done,value} = await reader.read()
        if (done) break
        bytes += value.length
        if (bytes > 4096) { await reader.cancel(); throw new Error('The configured address did not return a game revision.') }
        chunks.push(Buffer.from(value))
      }
      const build = JSON.parse(Buffer.concat(chunks).toString('utf8'))
      if (build.revision !== manifest.revision || build.slug !== manifest.slug) {
        throw new Error('The server is hosting a different checkpoint. Start the matching exported server or get an updated desktop build.')
      }
      target = onlineOrigin+'/?release='+encodeURIComponent(manifest.revision)
    }
    next = new BrowserWindow({
      title:manifest.name, width:1050, height:740, minWidth:320, minHeight:300, show:false,
      backgroundColor:'#12151a', webPreferences:{
        session:online ? onlineSession : offlineSession, sandbox:true, contextIsolation:true,
        nodeIntegration:false, nodeIntegrationInWorker:false, webSecurity:true, webviewTag:false,
        navigateOnDragDrop:false, devTools:false,
      },
    })
    const contents = next.webContents
    contents.setWindowOpenHandler(() => ({action:'deny'}))
    contents.on('will-attach-webview',event => event.preventDefault())
    for (const event of ['will-navigate','will-redirect']) {
      contents.on(event,(event,url) => {
        try { if (!samePage(event.url || url,online)) event.preventDefault() }
        catch { event.preventDefault() }
      })
    }
    await next.loadURL(target)
    const old = window
    window = next
    window.show()
    old?.destroy()
  } catch (err) {
    next?.destroy()
    await dialog.showMessageBox({type:'error',title:'Could not open the game',message:String(err.message).slice(0,400)})
  } finally { switching = false }
}

app.whenReady().then(async () => {
  offlineSession = session.fromPartition('persist:offline')
  onlineSession = session.fromPartition('persist:online')
  secureSession(offlineSession)
  secureSession(onlineSession)
  offlineSession.protocol.handle('game',localFile)
  offlineSession.webRequest.onBeforeRequest((details,answer) => {
    answer({cancel:!['game:','data:','blob:'].includes(new URL(details.url).protocol)})
  })
  const allowed = new Set(manifest.serviceOrigins)
  if (onlineOrigin) {
    allowed.add(onlineOrigin)
    allowed.add(onlineOrigin.replace(/^https:/,'wss:'))
  }
  onlineSession.webRequest.onBeforeRequest((details,answer) => {
    const url = new URL(details.url)
    const allow = details.resourceType === 'mainFrame' ? samePage(details.url,true)
      : ['blob:','data:'].includes(url.protocol) || allowed.has(url.origin)
    answer({cancel:!allow})
  })
  Menu.setApplicationMenu(Menu.buildFromTemplate([{label:'Game',submenu:[
    {label:'Play offline',accelerator:'Control+Shift+L',click:() => showGame(false)},
    {label:'Play online',enabled:!!onlineOrigin,accelerator:'Control+Shift+O',click:() => showGame(true)},
    {type:'separator'},{role:'togglefullscreen'},{role:'quit'},
  ]}]))
  await showGame(false)
})
app.on('window-all-closed',() => { if (!switching) app.quit() })
