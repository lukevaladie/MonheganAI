import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {compileRules} from './rules.mjs'

const fixture = JSON.parse(await readFile(new URL('../examples/air-hockey/server/rules.json', import.meta.url)))
test('a player can move their own paddle while the server awards goals', () => {
  const game = compileRules(fixture)
  const y = game.state.right
  assert.equal(game.input(game.state,{move:1},1),true)
  game.tick(game.state)
  assert.ok(game.state.right > y)
  assert.equal(game.state.left,y)
  assert.equal(game.input(game.state,{move:0,red:15},0),false)
  assert.equal(game.input(game.state,{move:100},0),false)
  const repeat = compileRules(fixture)
  const control = compileRules(fixture)
  for (let n=0; n<600; n++) { repeat.tick(repeat.state); control.tick(control.state) }
  assert.deepEqual(repeat.state,control.state)
  assert.ok(repeat.state.red + repeat.state.blue > 0)
})
test('unsupported rules fail validation before a match opens', () => {
  assert.throws(() => compileRules({...fixture, tickRate:1000}))
  assert.throws(() => compileRules({...fixture, onTick:[{set:'red',value:'input.move'}]}))
  assert.throws(() => compileRules({...fixture, onTick:[{set:'missing',value:1}]}))
  assert.throws(() => compileRules({...fixture, onTick:Array(700).fill({set:'red',value:1})}))
})
