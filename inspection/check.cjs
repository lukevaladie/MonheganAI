// This process runs only inside a disposable, network-isolated container or VM.
const { chromium } = require('playwright-core')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const path = require('node:path')

async function main() {
  const server = spawn('python3', [path.join(__dirname, 'serve.py'), process.argv[2]], {
    stdio: ['ignore', 'pipe', 'ignore']
  })
  let browser
  try {
    const [chunk] = await Promise.race([
      once(server.stdout, 'data'),
      once(server, 'exit').then(() => { throw new Error('Fixture server exited') }),
    ])
    const port = Number(chunk.toString().trim())
    if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Missing local port')
    const origin = 'http://127.0.0.1:' + port
    process.stdout.write('inspection: server ready\n')
    browser = await chromium.launch({timeout: 45000, args: ['--disable-background-networking']})
    process.stdout.write('inspection: browser ready\n')
    const context = await browser.newContext({serviceWorkers: 'block', acceptDownloads: false})
    const page = await context.newPage()
    let issue = ''
    page.on('response', response => {
      const request = response.request()
      if (!response.ok() && new URL(response.url()).origin === origin &&
          ['script', 'stylesheet'].includes(request.resourceType())) issue ||= 'missing browser asset'
    })
    page.on('download', () => { issue = 'download' })
    page.on('popup', () => { issue = 'popup' })
    await context.routeWebSocket('**/*', socket => socket.close())
    await context.route('**/*', async route => {
      const request = route.request()
      const url = new URL(request.url())
      if (request.isNavigationRequest() && url.origin !== origin) issue = 'redirect'
      if (url.origin !== origin || !['GET', 'HEAD'].includes(request.method())) return route.abort()
      return route.continue()
    })
    let response
    try {
      response = await page.goto(origin + '/', { waitUntil: 'domcontentloaded', timeout: 8000 })
      await page.waitForTimeout(750)
      if (!response?.ok() || new URL(page.url()).origin !== origin) issue ||= 'entry'
    } catch {
      issue ||= 'entry'
    }
    process.stdout.write('inspection: page checked\n')
    if (issue) {
      process.stderr.write('Browser inspection flagged ' + issue + '\n')
      process.exitCode = 2
    }
  } finally {
    await browser?.close()
    server.kill()
  }
}
main().catch(() => { process.stderr.write('Browser inspector unavailable\n'); process.exitCode = 1 })
