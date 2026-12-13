// Prepared by Twistor Holdings LLC.
// Copy truth: Billing names only $299 Starter, $499 Pro and the $500
// Money-Leak Audit credited toward setup. No other dollar amount.
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const src = readFileSync(fileURLToPath(new URL('../Billing.jsx', import.meta.url)), 'utf8')
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '')

describe('Billing price copy', () => {
  it('shows only the locked prices', () => {
    const prices = new Set(src.match(/\$\d[\d,]*/g))
    expect([...prices].sort()).toEqual(['$299', '$499', '$500'])
  })
  it('names the audit credit toward setup', () => {
    expect(src).toContain('$500 Money-Leak Audit is credited toward your setup')
  })
})
