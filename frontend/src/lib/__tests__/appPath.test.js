// Prepared by Twistor Holdings LLC.
//
// In-app links keep the deploy base. On GitHub Pages the app lives under
// /lbt-os/, so a plain "/social" link or a shared "/social?post=" URL
// left the app and hit a Pages 404.
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { appPath } from '../appPath'

const social = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'components', 'social')

describe('appPath', () => {
  it('keeps the Pages base', () => {
    expect(appPath('/social', '/lbt-os/')).toBe('/lbt-os/social')
    expect(appPath('/social/video', '/lbt-os/')).toBe('/lbt-os/social/video')
    expect(appPath('social', '/lbt-os')).toBe('/lbt-os/social')
  })

  it('is a no-op at the root base', () => {
    expect(appPath('/social', '/')).toBe('/social')
    expect(appPath('/social')).toBe('/social')
  })

  it.each(['SocShell.jsx', 'SocFeedScreen.jsx', 'SocVideoScreen.jsx', 'SocPostCard.jsx'])(
    '%s has no plain /social link',
    (name) => {
      const src = readFileSync(join(social, name), 'utf8')
      expect(src).not.toMatch(/href="\/social/)
      expect(src).not.toMatch(/href: '\/social/)
      expect(src).not.toMatch(/origin\}\/social/)
    },
  )
})
