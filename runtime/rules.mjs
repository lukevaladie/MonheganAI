// Creator rules are data. The compiler only emits operations from this table.
const binary = Object.freeze({
  '+': (a,b) => a+b, '-': (a,b) => a-b, '*': (a,b) => a*b,
  '/': (a,b) => b === 0 ? 0 : a/b, min: Math.min, max: Math.max,
  '<': (a,b) => +(a<b), '>': (a,b) => +(a>b), '<=': (a,b) => +(a<=b),
  '>=': (a,b) => +(a>=b), '==': (a,b) => +(a===b),
  and: (a,b) => +(!!a && !!b), or: (a,b) => +(!!a || !!b),
})
const finite = n => Number.isFinite(n) && Math.abs(n) <= 1e9
const record = x => !!x && typeof x === 'object' && !Array.isArray(x)
function check(test, message) {
  if (!test) throw new Error('server/rules.json: ' + message)
}
function fields(object, names) {
  return record(object) && Object.keys(object).every(key => names.includes(key))
}
function names(object, max) {
  check(record(object) && Object.keys(object).length <= max, 'Too many fields or an invalid object.')
  for (const key of Object.keys(object)) {
    check(/^[A-Za-z][A-Za-z0-9_]{0,31}$/.test(key) && !(key in Object.prototype), 'Invalid field name.')
  }
}
export function compileRules(rules) {
  check(fields(rules, ['version','players','tickRate','state','inputs','onTick','onInput']) && rules.version === 1, 'Use version 1.')
  check(Number.isInteger(rules.players) && rules.players >= 2 && rules.players <= 8, 'Choose 2 to 8 players.')
  check(Number.isInteger(rules.tickRate) && rules.tickRate >= 1 && rules.tickRate <= 30, 'Choose a tick rate from 1 to 30.')
  names(rules.state, 64)
  names(rules.inputs, 12)
  check(Object.values(rules.state).every(finite), 'State must contain finite numbers within ±1 billion.')
  const limits = Object.entries(rules.inputs)
  for (const [,range] of limits) {
    check(Array.isArray(range) && range.length === 2 && range.every(finite) && range[0] <= range[1], 'Each input needs a numeric [minimum, maximum].')
  }
  let budget = 600
  function expr(x, inputAllowed, depth) {
    check(--budget >= 0 && depth <= 24, 'Simplify the rule expressions.')
    if (finite(x)) return () => x
    if (typeof x === 'string') {
      if (x === 'seat' && inputAllowed) return (_state,_input,seat) => seat
      const [scope,key,...extra] = x.split('.')
      if (!extra.length && scope === 'state' && Object.hasOwn(rules.state,key)) return s => s[key]
      if (!extra.length && inputAllowed && scope === 'input' && Object.hasOwn(rules.inputs,key)) return (_s,i) => i[key]
    }
    check(Array.isArray(x) && typeof x[0] === 'string', 'Unknown field or expression.')
    if (x[0] === 'abs' && x.length === 2) {
      const arg = expr(x[1],inputAllowed,depth+1)
      return (s,i,p) => Math.abs(arg(s,i,p))
    }
    check(x.length === 3 && Object.hasOwn(binary,x[0]), 'Unknown operator or incorrect operand count.')
    const op = binary[x[0]], a = expr(x[1],inputAllowed,depth+1), b = expr(x[2],inputAllowed,depth+1)
    return (s,i,p) => Math.max(-1e9, Math.min(1e9, op(a(s,i,p),b(s,i,p))))
  }
  function block(actions, inputAllowed, depth=0) {
    check(Array.isArray(actions) && depth <= 12, 'Expected a bounded list of actions.')
    const compiled = actions.map(action => {
      check(--budget >= 0, 'Simplify the actions.')
      if (fields(action,['set','value']) && typeof action.set === 'string' && Object.hasOwn(rules.state,action.set)) {
        const value = expr(action.value,inputAllowed,0)
        return (s,i,p) => { s[action.set] = value(s,i,p) }
      }
      check(fields(action,['if','then','else']) && 'if' in action, 'Use a state assignment or condition.')
      const condition = expr(action.if,inputAllowed,0)
      const yes = block(action.then,inputAllowed,depth+1), no = block(action.else ?? [],inputAllowed,depth+1)
      return (s,i,p) => (condition(s,i,p) ? yes : no)(s,i,p)
    })
    return (s,i,p) => { for (const action of compiled) action(s,i,p) }
  }
  const tick = block(rules.onTick,false), apply = block(rules.onInput,true)
  return {state:{...rules.state},tick,input(state,input,seat) {
    if (!record(input) || Object.keys(input).length !== limits.length) return false
    for (const [key,[min,max]] of limits) {
      if (!Object.hasOwn(input,key) || !finite(input[key]) || input[key]<min || input[key]>max) return false
    }
    apply(state,input,seat)
    return true
  }}
}

if (process.argv.includes('--validate')) {
  try {
    let data = ''
    process.stdin.setEncoding('utf8')
    for await (const chunk of process.stdin) data += chunk
    compileRules(JSON.parse(data))
  } catch (error) {
    console.error(error.message.slice(0, 250))
    process.exitCode = 1
  }
}
