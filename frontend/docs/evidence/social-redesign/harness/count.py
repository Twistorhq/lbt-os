from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    for name in ['out-nocache', 'out-home']:
        pg = b.new_page(viewport={'width': 390, 'height': 844})
        pg.goto(f'file:///home/claude/harness/{name}/index.html'); pg.wait_for_timeout(1500)
        c = pg.evaluate('window.__calls'); print(name, 'total reads', sum(c.values()), c)
        pg.close()
    b.close()
