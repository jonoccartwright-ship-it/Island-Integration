"""Check the readiness gate and the manual contact options with intercepted HTTP only."""
import sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()
script = Path(sys.argv[2]).resolve() if len(sys.argv)>2 else root/'assets/js/site.js'
origin = 'https://www.island-integration.com'
requests, errors, held = [], [], []

def route_request(route):
    req = route.request
    path = urlsplit(req.url).path
    if not req.url.startswith(origin+'/'):
        return route.abort()
    if path == '/index.html':
        return route.fulfill(path=root / 'index.html')
    if path in ['/assets/js/site.js', '/assets/css/site.css']:
        return route.fulfill(path=script if path.endswith('.js') else root/path[1:])
    if path == '/api/consultation':
        requests.append((req.method,req.post_data))
        if req.method == 'GET':
            assert not req.post_data and 'referer' not in req.headers
            if mode == 'offline':
                return route.abort()
            if mode == 'missing':
                return route.fulfill(status=404, body='Static host')
            if mode == 'html':
                return route.fulfill(status=200,body='Not JSON')
            if mode == 'unconfigured':
                return route.fulfill(status=200,json={'ready':False})
            if mode == 'string':
                return route.fulfill(status=200,json={'ready':'true'})
            if mode == 'error':
                return route.fulfill(status=503,json={'ready':True})
            if mode == 'pending':
                held.append(route)
                return
            return route.fulfill(status=200,json={'ready':True})
        return route.fulfill(status=200,json={'ok':True})
    return route.abort()

with sync_playwright() as play:
    browser = play.chromium.launch(channel='chrome', headless=True,
                                   args=['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND'])
    page = browser.new_page(reduced_motion='reduce', service_workers='block')
    page.set_default_timeout(10000)
    page.route('**/*',route_request)
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>window.copied=t}})""")
    for mode,width in [('missing',320),('offline',375),('html',1280),('pending',375),
                       ('unconfigured',390),('string',320),('error',1280),('ready',1280)]:
        requests.clear()
        page.set_viewport_size({'width':width,'height':700})
        page.goto(origin+'/index.html?service=sonos-integration&case='+mode+'#contact')
        page.locator('#f-name').fill('Offline Tester')
        page.locator('#f-email').fill('test@example.invalid')
        assert page.locator('#f-interest').input_value()=='Sonos integration'
        submit = page.locator('form button[type=submit]')
        assert requests == [('GET',None)], requests
        if mode == 'ready':
            submit.click()
            page.get_by_text('Thank you. Your consultation request was submitted.').wait_for()
            assert [r[0] for r in requests] == ['GET','POST']
        else:
            if mode == 'pending':
                assert submit.is_disabled()
                page.locator('form').evaluate('f => f.requestSubmit()')
                held.pop().fulfill(status=404,body='Missing')
            copy = page.locator('[data-copy-request]')
            copy.wait_for()
            assert not submit.is_visible()
            assert page.locator('.form__recovery a').get_attribute('href') == 'mailto:info@island-integration.com'
            assert page.locator('.contact__details a[href="tel:+12428209013"]').is_visible()
            page.locator('form').evaluate('f => f.requestSubmit()')
            copy.click()
            page.locator('.form__recovery .form__hint').wait_for()
            assert 'Offline Tester' in page.evaluate('window.copied')
            assert requests == [('GET',None)],requests
        assert page.evaluate('document.documentElement.scrollWidth == innerWidth')
        print(mode, width, 'passed',flush=True)
    assert not errors,errors
    browser.close()
