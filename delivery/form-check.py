"""Browser checks with local assets, injected responses and a simulated clipboard."""
from pathlib import Path
from urllib.parse import urlsplit
import sys
from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()
origin = 'https://review.invalid'
assets = {'/index.html', '/assets/js/site.js', '/assets/css/site.css'}
requests, held, errors = [], [], []

def intercept(route):
    req = route.request
    url = urlsplit(req.url)
    if not req.url.startswith(origin + '/'):
        return route.abort()
    if url.path in assets and req.method == 'GET':
        return route.fulfill(path=root / url.path[1:])
    if url.path == '/api/consultation' and req.method == 'GET':
        return route.fulfill(status=200, json={'ready': True})
    if url.path == '/api/consultation' and req.method == 'POST':
        requests.append(req.post_data_json)
        if mode == 'pending':
            held.append(route)
            return
        return route.fulfill(status=mode, json={'ok': mode == 200})
    return route.abort()

with sync_playwright() as play:
    browser = play.chromium.launch(channel='chrome', headless=True,
                                   args=['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND'])
    for width in (320, 375, 1280):
        page = browser.new_page(viewport={'width': width, 'height': 720}, reduced_motion='reduce', service_workers='block')
        page.set_default_timeout(5000)
        page.route('**/*', intercept)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("""
          // No read or write access to the user's clipboard.
          Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async text => {
              if (!window.allowCopy) throw Error('clipboard disabled');
              window.copiedText = text;
            }
          }});
        """)
        page.goto(origin + '/index.html?service=sonos-integration#contact')
        page.locator('#f-name').fill('Test Client')
        email = page.locator('#f-email')
        message = page.locator('#f-message')
        submit = page.locator('form button[type=submit]')
        status = page.locator('.form__status')
        copy = page.locator('[data-copy-request]')
        manual = page.locator('.form__recovery textarea')
        email.fill('a..b@example.invalid')
        before = len(requests)
        mode = 404
        submit.click()
        assert not email.evaluate('e => e.validity.valid') and len(requests) == before
        email.fill('test@example.invalid')
        message.fill('Request for a test installation')
        submit.click()
        copy.wait_for()
        payload = requests[-1]
        assert set(payload) == {'name', 'email', 'phone', 'interest', 'message', 'website'}
        assert not page.locator('.mobile-bar').is_visible()
        assert page.locator('.form__recovery a').get_attribute('href') == 'mailto:info@island-integration.com'
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        copy.click()
        manual.wait_for()
        text = manual.input_value()
        assert 'Test Client' in text and 'Sonos integration' in text
        assert message.input_value() in text
        page.evaluate('window.allowCopy = true')
        copy.click()
        page.wait_for_function('!!window.copiedText')
        assert page.evaluate('window.copiedText') == text and not manual.is_visible()
        mode = 503
        with page.expect_response('**/api/consultation'):
            submit.click()
        copy.wait_for()
        assert requests[-1] == payload
        message.fill('Another request')
        mode = 'pending'
        with page.expect_request('**/api/consultation'):
            submit.click()
        assert requests[-1]['message'] == 'Another request' and submit.is_disabled()
        message.fill('New draft')
        held.pop().fulfill(status=200, json={'ok':True})
        status.wait_for()
        assert message.input_value() == 'New draft'
        assert 'have not been sent' in status.inner_text()
        mode = 200
        with page.expect_response('**/api/consultation'):
            submit.click()
        page.wait_for_function('document.querySelector("#f-name").value === ""')
        assert page.locator('#f-interest').input_value() == 'Sonos integration'
        assert not copy.is_visible()
        assert len(requests) == before + 4
        page.close()
        print(width, 'px, simulated failure, copy, retry and success passed')
    browser.close()
assert not errors, errors
