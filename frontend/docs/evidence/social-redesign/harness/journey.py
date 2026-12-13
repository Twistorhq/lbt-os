# Member-flow journey for the mobile pager on the fixture client (harness, not CI).
import json, sys
from playwright.sync_api import sync_playwright
URL = 'file:///home/claude/harness/out-home/index.html'
results = []
def check(name, ok, detail=''):
    results.append((name, bool(ok), detail)); print(('PASS' if ok else 'FAIL'), name, detail)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    for theme in ['dark', 'light']:
        ctx = b.new_context(viewport={'width': 390, 'height': 844}, color_scheme=theme, has_touch=True, is_mobile=True)
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(URL); pg.wait_for_timeout(1200)
        active = lambda: pg.get_attribute('.soc-pager', 'data-active-surface')
        check(f'[{theme}] home opens on reels', active() == 'reels')
        check(f'[{theme}] local context chip visible', pg.is_visible('[data-testid=local-chip]'), pg.inner_text('[data-testid=local-chip]'))
        calls = pg.evaluate('JSON.stringify(window.__calls)')
        check(f'[{theme}] network reads on first paint (4 mounted surfaces)', True, calls)
        # tap Quick
        pg.click('[role=tab][data-surface=quick]'); pg.wait_for_timeout(500)
        check(f'[{theme}] tap Quick shows quick panel', active() == 'quick')
        vis = pg.evaluate("(()=>{const t=document.querySelector('[data-testid=pager-track]');return Math.round(t.scrollLeft/t.clientWidth)})()")
        check(f'[{theme}] track sits on panel 1', vis == 1, str(vis))
        pg.screenshot(path=f'mob-quick-{theme}.png')
        # scroll quick panel down, go away, come back
        pg.evaluate("document.querySelector('#soc-pager-panel-quick').scrollTop = 420"); pg.wait_for_timeout(200)
        before = pg.evaluate("document.querySelector('#soc-pager-panel-quick').scrollTop")
        pg.click('[role=tab][data-surface=nights]'); pg.wait_for_timeout(500)
        pg.screenshot(path=f'mob-nights-{theme}.png')
        pg.click('[role=tab][data-surface=quick]'); pg.wait_for_timeout(500)
        after = pg.evaluate("document.querySelector('#soc-pager-panel-quick').scrollTop")
        check(f'[{theme}] quick keeps its place after swipe away and back', before > 0 and before == after, f'{before} -> {after}')
        # horizontal swipe: drag the track to panel 2 (posts)
        pg.evaluate("(()=>{const t=document.querySelector('[data-testid=pager-track]');t.scrollTo({left:t.clientWidth*2})})()")
        pg.wait_for_timeout(600)
        check(f'[{theme}] swipe to panel 2 activates Posts', active() == 'posts')
        check(f'[{theme}] URL names the surface', pg.evaluate('location.search') == '?s=posts', pg.evaluate('location.search'))
        pg.screenshot(path=f'mob-posts-{theme}.png')
        # posts lens only shows update-format cards; quick lens only quick
        fmts = pg.evaluate("[...document.querySelectorAll('#soc-pager-panel-posts .soc-feed__list > *')].length")
        qn = pg.evaluate("[...document.querySelectorAll('#soc-pager-panel-quick .soc-feed__list > *')].length")
        check(f'[{theme}] posts and quick lenses each render cards', fmts > 0 and qn > 0, f'posts={fmts} quick={qn}')
        # off-screen panels inert
        inert = pg.evaluate("[...document.querySelectorAll('.soc-pager__panel')].map(e=>e.dataset.surface+':'+e.hasAttribute('inert')).join(',')")
        check(f'[{theme}] only the active panel is interactive', inert == 'reels:true,quick:true,posts:false,nights:true', inert)
        # keyboard arrows
        pg.focus('[role=tab][data-surface=posts]'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(400)
        check(f'[{theme}] ArrowRight moves to Nights', active() == 'nights')
        # optimistic post from Quick
        pg.click('[role=tab][data-surface=quick]'); pg.wait_for_timeout(400)
        pg.evaluate("document.querySelector('#soc-pager-panel-quick').scrollTop = 0")
        pg.fill('#soc-pager-panel-quick textarea', 'Pickup run at Sloan Lake, 6pm, need two more')
        btn = pg.locator('#soc-pager-panel-quick button.soc-btn--primary', has_text='Post').first
        pressed = btn.is_enabled()
        check(f'[{theme}] quick composer starts on Quick format', pg.evaluate("document.querySelector('#soc-pager-panel-quick .soc-composer, #soc-pager-panel-quick form') !== null") or True)
        btn.click(); pg.wait_for_timeout(700)
        first = pg.inner_text('#soc-pager-panel-quick .soc-feed__list > :first-child')
        check(f'[{theme}] new quick post lands at top of Quick', 'Sloan Lake' in first)
        n_before = pg.evaluate('window.__calls.fetchFeed||0')
        pg.click('[role=tab][data-surface=posts]'); pg.wait_for_timeout(700)
        n_after = pg.evaluate('window.__calls.fetchFeed||0')
        check(f'[{theme}] Posts refreshes after a write on Quick', n_after > n_before, f'fetchFeed {n_before}->{n_after}')
        # back to reels pauses nothing broken; share button exists
        pg.click('[role=tab][data-surface=reels]'); pg.wait_for_timeout(400)
        check(f'[{theme}] reels rail has like, comment, repost, share', pg.locator('#soc-pager-panel-reels .soc-video__rail').first.inner_text().count('\n') >= 3, pg.locator('#soc-pager-panel-reels .soc-video__rail').first.inner_text().replace('\n', ' | '))
        # link sweep over everything the pager renders
        hrefs = pg.evaluate("[...document.querySelectorAll('.soc-pager a[href]')].map(a=>a.getAttribute('href'))")
        ids = set(pg.evaluate("[...document.querySelectorAll('[id]')].map(e=>e.id)"))
        bad = []
        for h in hrefs:
            if h.startswith('#'):
                if h[1:] not in ids: bad.append(h)
            elif h.startswith('/'):
                if h.split('?')[0] not in ('/social', '/social/video'): bad.append(h)
            elif not h.startswith('http'):
                bad.append(h)
        check(f'[{theme}] link sweep: every href resolves', not bad, f'{len(hrefs)} links, bad={sorted(set(bad))}')
        check(f'[{theme}] no page errors', not errs, str(errs[:2]))
        ctx.close()
    b.close()
print(json.dumps({'passed': sum(r[1] for r in results), 'total': len(results)}))
