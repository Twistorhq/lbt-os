// Prepared by Twistor Holdings LLC.
//
// In-app upgrade copy names only the plans checkout sells, at the locked
// prices (founder, 2026-11-16): Trades Starter $299/mo, Trades Pro
// $499/mo. Pins that the retired $49/$129 tiers do not come back.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

const pages = join(dirname(fileURLToPath(import.meta.url)), '..')
const read = (name) => readFileSync(join(pages, name), 'utf8')
// Comments may record history (for example "TW-1149 fixed $49/$129");
// only code and copy are checked.
const code = (src) => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '')

describe('upgrade copy prices', () => {
  it.each(['AIInsights.jsx', 'Strategy.jsx', 'MarketingHome.jsx', 'Billing.jsx'])(
    '%s has no retired tier price',
    (name) => {
      const src = code(read(name))
      expect(src).not.toMatch(/\$129\b/)
      expect(src).not.toMatch(/\$49\b/)
    },
  )

  it('AIInsights knows the trades tiers audit caps', () => {
    const src = read('AIInsights.jsx')
    expect(src).toMatch(/trades_starter: 20/)
    expect(src).toMatch(/trades_pro: null/)
  })
})
