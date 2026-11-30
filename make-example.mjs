// Assemble the reference game using the same layout as a browser game export.
import { createHash } from 'node:crypto'
import { copyFile, mkdir, mkdtemp, readFile, readdir, rename, rm, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(fileURLToPath(import.meta.url))
const runtime = join(root, 'runtime')
const destination = join(runtime, 'example-host')
const example = join(root, 'examples/air-hockey')
const deps = join(runtime, 'node_modules')
const staging = await mkdtemp(join(runtime, '.example-'))

async function copy(source, target) {
  const output = join(staging, target)
  await mkdir(dirname(output), { recursive: true })
  await copyFile(source, output)
}

try {
  await copy(join(example, 'index.html'), 'public/index.html')
  await copy(join(example, 'server/rules.json'), 'server/rules.json')
  await copy(join(root, 'sdk/monhegan.js'), 'public/_platform/sdk.js')
  await copy(join(deps, '@colyseus/sdk/dist/colyseus.js'), 'public/_platform/colyseus.js')
  for (const file of ['standalone.mjs', 'matches.mjs', 'rules.mjs']) {
    await copy(join(runtime, file), 'runtime/' + file)
  }
  for (const file of ['package.json', 'package-lock.json', 'HOSTING.md']) {
    await copy(join(runtime, file), file)
  }
  await copy(join(runtime, 'LICENSE'), 'licenses/MonheganAI-MIT.txt')
  for (const dep of ['@colyseus/sdk', '@colyseus/schema', 'msgpackr', 'ws', 'tslib']) {
    const folder = join(deps, dep)
    for (const entry of await readdir(folder, { withFileTypes: true })) {
      if (entry.isFile() && /^(license|notice|copyright)/i.test(entry.name)) {
        await copy(join(folder, entry.name), 'licenses/' + dep.replace('@', '').replace('/', '-') + '-' + entry.name)
      }
    }
  }
  const revision = createHash('sha1')
  for (const path of ['index.html', 'server/rules.json']) revision.update(await readFile(join(example, path)))
  const manifest = {
    version: 1, slug: 'air-hockey', name: 'Air Hockey', revision: revision.digest('hex'),
    creator: 'MonheganAI contributors', attribution: '', private: false, service_origins: [],
    sdk_version: '1', runtime_version: '1', protocol_version: 1, assets: {},
  }
  await writeFile(join(staging, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n')
  await rename(staging, destination)
  console.log('Example ready. Run npm --prefix runtime/example-host start and visit http://127.0.0.1:8080.')
} finally {
  await rm(staging, { recursive: true, force: true })
}
