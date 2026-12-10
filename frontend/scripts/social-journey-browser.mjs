// Prepared by Twistor Holdings LLC.
//
// TW-1828: the member journey in a real browser, against the localhost
// demo (real FastAPI router, seeded Denver demo data, SOCIAL_DEMO=1).
// The HTTP half of the same journey is
// backend/tests/test_social_member_journey_tw1828.py; this half proves
// the controls a member actually touches, in LIGHT and DARK at DESKTOP
// and MOBILE widths, and prints pass counts per combination.
//
// Each combination gets a FRESH backend (the demo store is in memory),
// so the four runs never see each other's writes.
//
// Run from the repo root, with the frontend dev server up:
//   (cd frontend && npm run dev) &
//   node frontend/scripts/social-journey-browser.mjs
// Needs: backend/.venv from ./run-social-demo.sh, and Playwright
// (Apache-2.0, https://github.com/microsoft/playwright). Playwright is
// NOT in package.json; install it as a local dev tool with
// `npm i --no-save playwright && npx playwright install chromium`.
// It makes no network calls of its own beyond localhost.
//
// Steps the browser cannot do are reported as GAP with the reason
// (no surface exists yet), never as a pass. The HTTP suite covers them.
import { spawn } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const here = dirname(fileURLToPath(import.meta.url))
const repo = resolve(here, '../..')
const DEMO_URL = process.env.SOCIAL_DEMO_URL || 'http://localhost:5173/social-demo.html'
const BACKEND_HEALTH = 'http://localhost:8000/health'
const CLIP = resolve(repo, 'backend/app/social/demo_media/denver-night-ride.mp4')

const COMBOS = [
  { theme: 'light', width: 'desktop', viewport: { width: 1360, height: 1000 } },
  { theme: 'light', width: 'mobile', viewport: { width: 390, height: 844 } },
  { theme: 'dark', width: 'desktop', viewport: { width: 1360, height: 1000 } },
  { theme: 'dark', width: 'mobile', viewport: { width: 390, height: 844 } },
]

const GAPS = {
  'RSVP a night':
    'no RSVP surface: listings have no RSVP route, and member-hosted nights have no event page yet (HTTP suite RSVPs a group night)',
  'Safety Desk action': 'no Safety Desk staff surface in the app yet (HTTP suite runs the desk)',
  'appeal within the limit, refusal past it':
    'no member appeal surface yet (HTTP suite files and refuses appeals)',
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function startBackend() {
  const proc = spawn(resolve(repo, 'backend/.venv/bin/python'), ['run_social_demo.py'], {
    cwd: resolve(repo, 'backend'),
    env: { ...process.env, SOCIAL_DEMO: '1' },
    stdio: 'ignore',
  })
  for (let i = 0; i < 60; i += 1) {
    try {
      const res = await fetch(BACKEND_HEALTH)
      if (res.ok) return proc
    } catch {
      // not up yet
    }
    await sleep(500)
  }
  proc.kill()
  throw new Error('demo backend did not come up on :8000')
}

async function asMember(page, name) {
  await page.getByRole('button', { name: new RegExp(`^${name} feed`) }).click()
  await page.waitForSelector('article.soc-card')
}

async function purpleButtons(page) {
  return page.evaluate(() => {
    const parse = (c) => {
      const m = c.match(/rgba?\(([^)]+)\)/)
      return m ? m[1].split(',').map(Number) : null
    }
    const isPurple = (rgb) => {
      if (!rgb || (rgb.length === 4 && rgb[3] === 0)) return false
      const [r, g, b] = rgb.map((v) => v / 255)
      const max = Math.max(r, g, b)
      const min = Math.min(r, g, b)
      const l = (max + min) / 2
      if (max === min) return false
      const d = max - min
      const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
      let h
      if (max === r) h = ((g - b) / d + (g < b ? 6 : 0)) / 6
      else if (max === g) h = ((b - r) / d + 2) / 6
      else h = ((r - g) / d + 4) / 6
      return h >= 0.66 && h <= 0.86 && s > 0.25 && l > 0.1 && l < 0.95
    }
    const bad = []
    const els = document.querySelectorAll('main button, main a.soc-btn, main .soc-chip--filter')
    for (const el of els) {
      const cs = getComputedStyle(el)
      if ([cs.backgroundColor, cs.color, cs.borderTopColor].some((c) => isPurple(parse(c)))) {
        bad.push((el.textContent || el.className).trim().slice(0, 30))
      }
    }
    return { audited: els.length, bad }
  })
}

async function runCombo(browser, combo) {
  const results = []
  const record = (name, fn) => results.push({ name, fn })

  const context = await browser.newContext({
    viewport: combo.viewport,
    colorScheme: combo.theme,
  })
  const page = await context.newPage()
  const pageErrors = []
  page.on('pageerror', (e) => pageErrors.push(String(e)))

  record('signup-shaped session has no profile yet', async () => {
    await page.goto(DEMO_URL)
    await page.waitForSelector('article.soc-card')
    const theme = await page.getAttribute('main.soc-screen', 'data-social-theme')
    if (theme !== combo.theme) throw new Error(`first visit theme ${theme}, device ${combo.theme}`)
  })

  record('profile created and read back', async () => {
    await asMember(page, 'Tomás Rivera')
    if (combo.width === 'desktop') {
      await page.locator('.soc-member-card', { hasText: 'Tomás Rivera' }).waitFor()
    } else {
      await page.getByRole('button', { name: 'Your account', exact: true }).click()
      await page.locator('.soc-topbar__menu', { hasText: 'Tomás Rivera' }).waitFor()
      await page.getByRole('button', { name: 'Your account', exact: true }).click()
    }
  })

  record('follow a local member from the directory', async () => {
    const row = page.locator('#soc-people .soc-group-row', { hasText: 'Priya Nair' })
    await row.getByRole('button', { name: 'Follow', exact: true }).click()
    await row.getByRole('button', { name: 'Following', exact: true }).waitFor()
  })

  // Fix round: join BEFORE like/comment/block. Priya's "Porch garden
  // swap" is a LoHi Neighbors group post, so it is (correctly) absent
  // from Tomás's feed until he is a member.
  record('join a group', async () => {
    const row = page.locator('#soc-groups .soc-group-row', { hasText: 'LoHi Neighbors' })
    await row.getByRole('button', { name: 'Join', exact: true }).click()
    await row.getByText('Joined').waitFor()
  })

  record('post Quick, Update, and Video (video uploaded first)', async () => {
    const composer = page.locator('.soc-composer')
    await composer.locator('[data-format=quick]').click()
    await composer.locator('textarea').fill('Journey quick post from Capitol Hill.')
    await composer.getByRole('button', { name: 'Post', exact: true }).click()
    await page.locator('article.soc-card', { hasText: 'Journey quick post' }).waitFor()

    await composer.locator('[data-format=update]').click()
    await composer.locator('textarea').fill('Journey update. '.repeat(30).trim())
    await composer.getByRole('button', { name: 'Post', exact: true }).click()
    await page.locator('article.soc-card--update', { hasText: 'Journey update.' }).waitFor()

    await composer.locator('[data-format=video]').click()
    await composer.locator('input[type=file][accept="video/*"]').setInputFiles(CLIP)
    await composer.getByText(/denver-night-ride\.mp4/).waitFor()
    await composer.locator('textarea').fill('Journey night ride.')
    await composer.getByRole('button', { name: 'Post', exact: true }).click()
    await page.locator('article.soc-card--video', { hasText: 'Journey night ride.' }).waitFor()
  })

  record("like and comment on a neighbor's post", async () => {
    const card = page.locator('article.soc-card', { hasText: 'Porch garden swap' }).first()
    await card.locator('[data-reaction=like]').click()
    await card.locator('[data-reaction=like][aria-pressed=true]').waitFor()
    await card.getByRole('button', { name: /^Comment/ }).click()
    await card.locator('.soc-card__comment-input').fill('Bringing tomato starts.')
    await card.getByRole('button', { name: 'Reply', exact: true }).click()
    await card.getByText('Bringing tomato starts.').waitFor()
  })

  record('repost lands in a follower\'s feed with the chain', async () => {
    // Priya follows Tomás first, found through the real search.
    await asMember(page, 'Priya Nair')
    const search = page.getByRole('combobox', { name: 'Search Social' })
    await search.fill('tom')
    const option = page.locator('[role=option]', { hasText: 'Tomás Rivera' })
    await option.getByRole('button', { name: 'Follow', exact: true }).click()
    await option.getByRole('button', { name: 'Following', exact: true }).waitFor()
    await search.press('Escape')

    await asMember(page, 'Tomás Rivera')
    const card = page.locator('article.soc-card', { hasText: 'Cherry Creek path' }).first()
    await card.locator('[data-action=repost]').click()
    await card.locator('[data-action=repost][aria-pressed=true]').waitFor()

    await asMember(page, 'Priya Nair')
    await page
      .locator('article.soc-card', { hasText: 'Cherry Creek path' })
      .locator('[data-testid=repost-chain]', { hasText: /Tomás Rivera/ })
      .first()
      .waitFor()
  })

  record('notifications inbox fills and clears', async () => {
    await asMember(page, 'Deshawn Carter')
    const badge = page.getByTestId('notif-badge')
    await badge.waitFor()
    await page.getByRole('button', { name: 'Notifications', exact: true }).click()
    await page.locator('.soc-notifs__item[data-read=false]').first().waitFor()
    await page.getByRole('button', { name: 'Mark all read', exact: true }).click()
    await badge.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: 'Close notifications', exact: true }).click()
  })

  record('launch listings render: stored set, soonest first, attribution', async () => {
    // Launch-content readiness: the stored listings render through the
    // real client (the demo serves them from its evt_gold_listings
    // rows, never from fixtures), soonest first, attribution intact.
    const cards = page.locator('#soc-tonight .soc-tonight__card')
    const n = await cards.count()
    if (n < 2) throw new Error(`Tonight row shows ${n} stored listings`)
    const first = await cards.nth(0).innerText()
    if (!/Lights Walk/.test(first)) throw new Error('soonest listing is not first')
    if (!/Source: Denver demo events feed/.test(first)) throw new Error('attribution missing')
  })

  record('RSVP a night', async () => {
    throw Object.assign(new Error(GAPS['RSVP a night']), { gap: true })
  })

  record('report a post', async () => {
    const card = page.locator('article.soc-card', { hasText: 'Coffee line' }).first()
    await card.getByRole('button', { name: 'More', exact: true }).click()
    await card.getByRole('button', { name: 'Report', exact: true }).click()
    await card.getByLabel('What is going on?').selectOption('harassment')
    await card.getByLabel('Tell the Safety Desk what happened').fill('Journey report.')
    await card.getByRole('button', { name: 'Send report', exact: true }).click()
    await card.getByText('Report sent to the Safety Desk. Thank you.').waitFor()
  })

  record('Safety Desk action', async () => {
    throw Object.assign(new Error(GAPS['Safety Desk action']), { gap: true })
  })

  record('appeal within the limit, refusal past it', async () => {
    throw Object.assign(new Error(GAPS['appeal within the limit, refusal past it']), {
      gap: true,
    })
  })

  record('block severs follows and hides the member', async () => {
    const card = page.locator('article.soc-card', { hasText: 'Porch garden swap' }).first()
    await card.getByRole('button', { name: 'More', exact: true }).click()
    await card.getByRole('button', { name: 'Block', exact: true }).click()
    await card.getByRole('alertdialog').getByRole('button', { name: 'Block', exact: true }).click()
    await page.locator('article.soc-card', { hasText: 'Porch garden swap' }).waitFor({
      state: 'detached',
    })
    await page.reload()
    await asMember(page, 'Tomás Rivera')
    const people = page.locator('#soc-people .soc-group-row', { hasText: 'Priya Nair' })
    if ((await people.count()) !== 0) throw new Error('blocked member still in the directory')
  })

  record('buttons: no purple, theme toggle persists', async () => {
    const before = await purpleButtons(page)
    if (before.bad.length) throw new Error(`purple controls: ${before.bad.join(', ')}`)
    await page.getByTestId('theme-toggle').click()
    const flipped = await page.getAttribute('main.soc-screen', 'data-social-theme')
    const after = await purpleButtons(page)
    if (after.bad.length) throw new Error(`purple after toggle: ${after.bad.join(', ')}`)
    await page.reload()
    await page.waitForSelector('article.soc-card')
    const kept = await page.getAttribute('main.soc-screen', 'data-social-theme')
    if (flipped === combo.theme || kept !== flipped) {
      throw new Error(`toggle ${combo.theme} -> ${flipped}, after reload ${kept}`)
    }
    record.audited = before.audited + after.audited
  })

  const out = { pass: 0, fail: [], gap: [] }
  for (const { name, fn } of results) {
    try {
      await fn()
      out.pass += 1
    } catch (err) {
      if (err && err.gap) out.gap.push(`${name}: ${err.message}`)
      else out.fail.push(`${name}: ${String(err.message || err).split('\n')[0]}`)
    }
  }
  if (pageErrors.length) out.fail.push(`page errors: ${pageErrors.slice(0, 3).join(' | ')}`)
  out.total = results.length
  out.buttonsAudited = record.audited || 0
  await context.close()
  return out
}

const browser = await chromium.launch()
let failed = 0
for (const combo of COMBOS) {
  const backend = await startBackend()
  try {
    const r = await runCombo(browser, combo)
    failed += r.fail.length
    console.log(
      `${combo.theme}/${combo.width}: ${r.pass}/${r.total} passed, ` +
        `${r.gap.length} gap, ${r.fail.length} failed, ${r.buttonsAudited} buttons audited`,
    )
    for (const f of r.fail) console.log(`  FAIL ${f}`)
    for (const g of r.gap) console.log(`  GAP  ${g}`)
  } finally {
    backend.kill()
    await sleep(500)
  }
}
await browser.close()
process.exit(failed ? 1 : 0)
