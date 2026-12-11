// Prepared by Twistor Holdings LLC.
//
// Twistor-facing copy carries no em-dash (house rule). Pins the public
// Trades landing page and the sections it renders. Comments are skipped.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

const src = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
const code = (s) =>
  s
    .replace(/\{\/\*[\s\S]*?\*\/\}/g, '')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

describe('Trades landing copy', () => {
  it.each(['pages/MarketingHome.jsx', 'components/StoryArc.jsx', 'components/marketing/SampleCharts.jsx'])(
    '%s has no em-dash in copy',
    (file) => {
      expect(code(readFileSync(join(src, file), 'utf8'))).not.toContain('—')
    },
  )
})
