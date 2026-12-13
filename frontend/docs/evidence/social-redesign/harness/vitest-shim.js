// Minimal vitest stand-in so pure-logic test files run under plain Node
// in this sandbox (vitest itself is not installed and cannot be).
const tests = []
let prefix = []
export function describe(name, fn) { prefix.push(name); fn(); prefix.pop() }
export function it(name, fn) { tests.push([[...prefix, name].join(' > '), fn]) }
export const test = it
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b)
function make(actual, neg = false) {
  const ok = (cond, msg) => { if (neg ? cond : !cond) throw new Error((neg ? 'NOT ' : '') + msg) }
  const api = {
    toBe: (e) => ok(Object.is(actual, e), `expected ${String(actual)} to be ${String(e)}`),
    toEqual: (e) => ok(eq(actual, e), `expected ${JSON.stringify(actual)} to equal ${JSON.stringify(e)}`),
    toContain: (e) => ok(actual.includes(e), `expected ${JSON.stringify(actual)} to contain ${e}`),
    toBeGreaterThan: (e) => ok(actual > e, `expected ${actual} > ${e}`),
  }
  if (!neg) api.not = make(actual, true)
  return api
}
export const expect = (a) => make(a)
export async function __run() {
  let pass = 0, fail = 0
  for (const [name, fn] of tests) {
    try { await fn(); pass++; console.log('  ok  ', name) } catch (e) { fail++; console.log('  FAIL', name, '\n       ', e.message) }
  }
  console.log(`${pass} passed, ${fail} failed`)
  if (fail) process.exitCode = 1
}
