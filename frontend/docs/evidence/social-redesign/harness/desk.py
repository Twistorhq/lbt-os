from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    pg = b.new_page(viewport={'width': 1440, 'height': 900}); errs=[]
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('file:///home/claude/harness/out-home/index.html'); pg.wait_for_timeout(1200)
    res = {}
    for key in ['quick', 'posts', 'nights', 'all']:
        hr = pg.evaluate("[...document.querySelectorAll('a[href^=\"#\"]')].map(a=>a.getAttribute('href'))"); idz=set(pg.evaluate("[...document.querySelectorAll('[id]')].map(e=>e.id)")); print('before', key, 'dead anchors:', sorted({h for h in hr if h[1:] not in idz}))
        pg.click(f'[data-testid=surface-tabs] [data-surface={key}]'); pg.wait_for_timeout(300)
        res[key] = (pg.evaluate('location.search'), pg.evaluate("document.querySelectorAll('.soc-shell__center [data-post-id]').length"), pg.evaluate("!!document.querySelector('.soc-shell__center textarea')"))
    print('desktop tabs (search, cards, composer):', res)
    hrefs = pg.evaluate("[...document.querySelectorAll('a[href]')].map(a=>a.getAttribute('href'))")
    ids = set(pg.evaluate("[...document.querySelectorAll('[id]')].map(e=>e.id)"))
    bad = [h for h in hrefs if (h.startswith('#') and h[1:] not in ids) or (h.startswith('/') and h.split('?')[0] not in ('/social','/social/video')) or not (h.startswith('#') or h.startswith('/') or h.startswith('http'))]
    print('desktop link sweep:', len(hrefs), 'links, unresolved:', sorted(set(bad)), 'errors:', errs)
    b.close()
