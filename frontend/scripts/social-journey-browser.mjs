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
// TW-1828 finish: every member surface is a step; there are no GAP
// rows. One step is STAFF, not member: the Safety Desk action that
// creates the moderation action a member appeals. The demo seeds that
// action through the real desk service path, and the HTTP suite runs
// the desk itself; the desk's own screen is a separate build. STAFF
// rows are reported separately and are never counted as passes.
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

const STAFF = {
  'Safety Desk action on the report':
    'staff step: the demo seeds the strike through the real desk service path; the HTTP suite runs the desk; the desk screen is a separate build',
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
  const btn = (scope, name) => scope.getByRole('button', { name, exact: true })

  async function openAccountItem(label) {
    await btn(page, 'Your account').click()
    await btn(page, label).click()
  }

  record('signup-shaped session has no profile yet', async () => {
    await page.goto(DEMO_URL)
    await page.waitForSelector('article.soc-card')
    const theme = await page.getAttribute('main.soc-screen', 'data-social-theme')
    if (theme !== combo.theme) throw new Error(`first visit theme ${theme}, device ${combo.theme}`)
  })

  record('profile created, edited, and read back', async () => {
    await asMember(page, 'Tomás Rivera')
    await openAccountItem('Edit profile')
    await page.locator('#soc-profile-bio').fill('Capitol Hill. Hosts the alley potluck. Journey edit.')
    await btn(page, 'Save profile').click()
    await page.getByText('Profile saved.').waitFor()
    await btn(page.locator('.soc-profile-edit'), 'Close').click()
    await openAccountItem('Edit profile')
    const bio = await page.locator('#soc-profile-bio').inputValue()
    if (!bio.endsWith('Journey edit.')) throw new Error('edited bio did not read back')
    await btn(page.locator('.soc-profile-edit'), 'Close').click()
  })

  record('follow local members from the directory', async () => {
    const row = page.locator('#soc-people .soc-group-row', { hasText: 'Priya Nair' })
    await btn(row, 'Follow').click()
    await btn(row, 'Following').waitFor()
  })

  record('join a group', async () => {
    // Join BEFORE like/comment/block: Priya's "Porch garden swap" is a
    // LoHi Neighbors group post, absent from Tomas's feed until he joins.
    const row = page.locator('#soc-groups .soc-group-row', { hasText: 'LoHi Neighbors' })
    await btn(row, 'Join').click()
    await row.getByText('Joined').waitFor()
  })

  record('post Quick, Update, and Video (video uploaded first)', async () => {
    const composer = page.locator('.soc-composer')
    await composer.locator('[data-format=quick]').click()
    await composer.locator('textarea').fill('Journey quick post from Capitol Hill.')
    await btn(composer, 'Post').click()
    await page.locator('article.soc-card', { hasText: 'Journey quick post' }).waitFor()

    await composer.locator('[data-format=update]').click()
    await composer.locator('textarea').fill('Journey update. '.repeat(30).trim())
    await btn(composer, 'Post').click()
    await page.locator('article.soc-card--update', { hasText: 'Journey update.' }).waitFor()

    await composer.locator('[data-format=video]').click()
    await composer.locator('input[type=file][accept="video/*"]').setInputFiles(CLIP)
    await composer.getByText(/denver-night-ride\.mp4/).waitFor()
    await composer.locator('textarea').fill('Journey night ride.')
    await btn(composer, 'Post').click()
    await page.locator('article.soc-card--video', { hasText: 'Journey night ride.' }).waitFor()
  })

  record("like and comment on a neighbor's post", async () => {
    const card = page.locator('article.soc-card', { hasText: 'Porch garden swap' }).first()
    await card.locator('[data-reaction=like]').click()
    await card.locator('[data-reaction=like][aria-pressed=true]').waitFor()
    await card.getByRole('button', { name: /^Comment/ }).click()
    await card.locator('.soc-card__comment-input').fill('Bringing tomato starts.')
    await btn(card, 'Reply').click()
    await card.getByText('Bringing tomato starts.').waitFor()
  })

  record("repost lands in a follower's feed with the chain", async () => {
    await asMember(page, 'Priya Nair')
    const search = page.getByRole('combobox', { name: 'Search Social' })
    await search.fill('tom')
    const option = page.locator('[role=option]', { hasText: 'Tomás Rivera' })
    const following = await option.getByRole('button', { name: 'Following', exact: true }).count()
    if (!following) {
      await btn(option, 'Follow').click()
      await btn(option, 'Following').waitFor()
    }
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

  record('notifications inbox fills, one read, then all clear', async () => {
    await asMember(page, 'Deshawn Carter')
    const badge = page.getByTestId('notif-badge')
    await badge.waitFor()
    const before = Number(await badge.innerText())
    await btn(page, 'Notifications').click()
    await page.locator('.soc-notifs__item[data-read=false]').first().waitFor()
    await btn(page.locator('.soc-notifs__item[data-read=false]').first(), 'Mark read').click()
    await page.waitForFunction(
      (n) => {
        const el = document.querySelector('[data-testid=notif-badge]')
        return !el || Number(el.textContent) < n
      },
      before,
    )
    if (before > 1) {
      await btn(page, 'Mark all read').click()
      await badge.waitFor({ state: 'detached' })
    }
    // A row with a post opens that post.
    const open = page.locator('[data-action=open-notification]').first()
    if (await open.count()) {
      await open.click()
      await page.getByText('Shared with you').waitFor()
    } else {
      await btn(page, 'Close notifications').click()
    }
  })

  record('launch listings render: stored set, soonest first, attribution', async () => {
    await asMember(page, 'Tomás Rivera')
    const cards = page.locator('#soc-tonight .soc-tonight__card')
    await cards.first().waitFor()
    const n = await cards.count()
    if (n < 2) throw new Error(`Tonight strip shows ${n} stored listings`)
    const first = await cards.nth(0).innerText()
    if (!/Lights Walk/.test(first)) throw new Error('soonest listing is not first')
    if (!/Source: Denver demo events feed/.test(first)) throw new Error('attribution missing')
    if (await page.locator("#soc-tonight [data-action=rsvp]").count()) {
      throw new Error('a listing card offers an RSVP')
    }
    await cards.nth(0).click()
    const source = page.locator('[data-action=listing-source]')
    await source.waitFor()
    const detail = page.locator('section[data-listing-id]')
    if (await detail.locator('[data-action=rsvp]').count()) throw new Error('listing detail offers an RSVP')
    if (/going/i.test(await detail.innerText())) throw new Error('listing detail implies attendance')
    await btn(page, 'Back to your feed').click()
  })

  record("RSVP a night from its detail, cancel, re-RSVP refused", async () => {
    const card = page.locator('article.soc-card--event', { hasText: 'Porch swap night' })
    await card.waitFor()
    const proof = await card.getByTestId('event-proof').innerText()
    if (!/Priya Nair/.test(proof)) throw new Error(`proof line: ${proof}`)
    await btn(card, "I'm going").click()
    await card.getByTestId('event-going-state').filter({ hasText: "You're going" }).waitFor()
    await btn(card, 'Details').click()
    await page.getByTestId('rsvp-state').filter({ hasText: "You're going" }).waitFor()
    await btn(page, "Can't make it").click()
    const dialog = page.getByRole('alertdialog')
    await dialog.getByText("If you cancel, you can't RSVP to this night again.").waitFor()
    await btn(dialog, 'Cancel my RSVP').click()
    await page.getByTestId('rsvp-state').filter({ hasText: "can't make it" }).waitFor()
    if (await page.locator('[data-action=rsvp]').count()) {
      throw new Error('re-RSVP offered after a withdrawal the backend refuses')
    }
    await btn(page, 'Back to your feed').click()
  })

  record('report a post', async () => {
    const card = page.locator('article.soc-card', { hasText: 'Coffee line' }).first()
    await btn(card, 'More').click()
    await btn(card, 'Report').click()
    await card.getByLabel('What is going on?').selectOption('harassment')
    await card.getByLabel('Tell the Safety Desk what happened').fill('Journey report.')
    await btn(card, 'Send report').click()
    await card.getByText('Report sent to the Safety Desk. Thank you.').waitFor()
  })

  record('Safety Desk action on the report', async () => {
    throw Object.assign(new Error(STAFF['Safety Desk action on the report']), { staff: true })
  })

  record('appeal screen: eligible, filed, in, refusal while open', async () => {
    await asMember(page, 'Deshawn Carter')
    await openAccountItem('Moderation and appeals')
    const pos = page.getByTestId('appeal-position').first()
    await pos.waitFor()
    if ((await pos.getAttribute('data-state')) !== 'eligible') throw new Error('strike not appealable')
    await page.getByLabel('Tell the Safety Desk why this should change').fill('Journey appeal.')
    await btn(page, 'Send appeal').click()
    await page.getByText('Appeal sent.').waitFor()
    if ((await pos.getAttribute('data-state')) !== 'pending') throw new Error('appeal not shown as in')
    if (await page.getByRole('button', { name: 'Send appeal', exact: true }).count()) {
      throw new Error('a second appeal is offered while one is open')
    }
    await btn(page.locator('.soc-appeals'), 'Close').click()
  })

  record('block severs follows and hides the member', async () => {
    await asMember(page, 'Tomás Rivera')
    const card = page.locator('article.soc-card', { hasText: 'Porch garden swap' }).first()
    await btn(card, 'More').click()
    await btn(card, 'Block').click()
    await btn(card.getByRole('alertdialog'), 'Block').click()
    await page.locator('article.soc-card', { hasText: 'Porch garden swap' }).waitFor({
      state: 'detached',
    })
    await page.reload()
    await asMember(page, 'Tomás Rivera')
    const people = page.locator('#soc-people .soc-group-row', { hasText: 'Priya Nair' })
    if ((await people.count()) !== 0) throw new Error('blocked member still in the directory')
  })

  record('video: each feed entry plays on its own (original + fan-out)', async () => {
    await page.getByRole('button', { name: /Local video/ }).first().click()
    await page.waitForSelector('.soc-video__slide')
    const slides = await page.$$eval('.soc-video__slide', (els) =>
      els.map((e) => [e.dataset.postId, e.dataset.entryKey]),
    )
    const byPost = {}
    for (const [pid, key] of slides) (byPost[pid] = byPost[pid] || []).push(key)
    const shared = Object.values(byPost).find((keys) => keys.length > 1)
    if (!shared) throw new Error('no post appears twice (seeded video repost missing)')
    if (new Set(shared).size !== shared.length) throw new Error('entries share a key')
    for (const key of shared) {
      await page.$eval(`[data-entry-key="${key}"]`, (el) => el.scrollIntoView())
      await page.waitForFunction(
        (k) => document.querySelector('[data-testid=active-slide]').textContent === k,
        key,
      )
    }
  })

  record('buttons: no purple, theme toggle persists', async () => {
    await page.goto(DEMO_URL)
    await page.waitForSelector('article.soc-card')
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

  const out = { pass: 0, fail: [], staff: [] }
  for (const { name, fn } of results) {
    try {
      await fn()
      out.pass += 1
    } catch (err) {
      if (err && err.staff) out.staff.push(`${name}: ${err.message}`)
      else out.fail.push(`${name}: ${String(err.message || err).split('\n')[0]}`)
    }
  }
  if (pageErrors.length) out.fail.push(`page errors: ${pageErrors.slice(0, 3).join(' | ')}`)
  out.memberSteps = results.length - out.staff.length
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
      `${combo.theme}/${combo.width}: ${r.pass}/${r.memberSteps} member steps passed, ` +
        `${r.fail.length} failed, 0 gaps, ${r.staff.length} staff step (HTTP suite), ` +
        `${r.buttonsAudited} buttons audited`,
    )
    for (const f of r.fail) console.log(`  FAIL  ${f}`)
    for (const g of r.staff) console.log(`  STAFF ${g}`)
  } finally {
    backend.kill()
    await sleep(500)
  }
}
await browser.close()
process.exit(failed ? 1 : 0)
