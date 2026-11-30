// This control interface and the match transport listen exclusively on loopback.
import http from 'node:http'
import { writeFileSync, renameSync } from 'node:fs'
import { startMatches } from './matches.mjs'
const matches = await startMatches()
const control = http.createServer(async (req,res) => {
  if (req.method !== 'POST' || req.url !== '/reserve' || req.headers.authorization !== process.env.MATCH_CONTROL) {
    res.writeHead(403).end()
    return
  }
  try {
    let body = ''
    for await (const chunk of req) {
      body += chunk
      if (body.length > 40000) throw new Error('Use a rules file smaller than 32 KiB.')
    }
    const seat = await matches.reserve(JSON.parse(body))
    res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(seat))
  } catch (error) {
    res.writeHead(409,{'Content-Type':'application/json'}).end(JSON.stringify({error:String(error.message).slice(0,200)}))
  }
})
control.listen(0,'127.0.0.1',() => {
  const ready = process.env.MATCH_READY
  writeFileSync(ready+'.tmp',JSON.stringify({control:control.address().port,transport:matches.port}))
  renameSync(ready+'.tmp',ready)
})
process.stdin.resume()
process.stdin.on('end', () => process.exit(0))
