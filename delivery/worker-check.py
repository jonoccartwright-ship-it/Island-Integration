"""Check the production contact form offline. All HTTP responses are intercepted."""
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


ROOT = Path(sys.argv[1]).resolve()
ORIGIN = 'https://www.island-integration.com'
INBOX = 'info@island-integration.com'
ENDPOINT = ORIGIN + '/api/consultation'
ASSETS = {'/index.html', '/assets/js/site.js', '/assets/css/site.css'}
THANKS = 'Thank you. Your consultation request was submitted.'
FIELDS = {'name': 'Offline Tester', 'email': 'test+review@example.invalid',
          'phone': '+1 242 555 0101', 'interest': 'Sonos integration',
          'message': 'Indoor & outdoor audio\nTwo rooms and a patio'}
CASES = [
    ('invalid', 320), ('rate-limit', 375), ('malformed', 375), ('network', 390), ('timeout', 375),
    ('rejected', 1280), ('ambiguous', 375), ('pending', 375), ('preview', 1280),
    ('string', 320), ('accepted', 320), ('accepted', 375), ('accepted', 1280),
]


def check_case(browser, mode, width):
    sent, unexpected, errors, held, probes = [], [], [], [], []

    def intercept(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.url.startswith(ORIGIN + '/') and req.method == 'GET' and path in ASSETS:
            return route.fulfill(path=ROOT / path[1:], headers={'Content-Security-Policy': "connect-src 'self'"})
        if req.url != ENDPOINT:
            if path == '/api/consultation' or req.method != 'GET' or req.resource_type in ('fetch', 'xhr'):
                unexpected.append((req.method, req.url))
            return route.abort()
        if req.method == 'GET':
            probes.append(req)
            return route.fulfill(status=200, json={'ready': True})
        if req.method != 'POST':
            unexpected.append((req.method, req.url))
            return route.abort()
        sent.append(req)
        if mode in ('pending', 'timeout'):
            held.append(route)
            return
        if mode == 'network':
            return route.abort('failed')
        if mode == 'malformed':
            return route.fulfill(status=200, content_type='text/html', body='<html>Bad reply</html>')
        if mode in ('invalid', 'rate-limit'):
            return route.fulfill(status=422 if mode == 'invalid' else 429, json={'ok': False})
        if mode == 'ambiguous':
            return route.fulfill(status=200, json={'message': 'OK'})
        if mode == 'rejected':
            return route.fulfill(status=503, json={'ok': True})
        if mode == 'preview':
            return route.fulfill(status=200, headers={'X-Consultation-Preview': '1'}, json={'ok': True})
        return route.fulfill(status=200, json={'ok': 'true' if mode == 'string' else True})

    context = browser.new_context(viewport={'width': width, 'height': 700},
                                  reduced_motion='reduce', service_workers='block')
    context.route('**/*', intercept)
    page = context.new_page()
    if mode in ('pending', 'timeout'):
        page.clock.install()
    page.set_default_timeout(5000)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""
        Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async text => { window.copied = text; }
        }});
    """)
    page.goto(ORIGIN + '/index.html?service=sonos-integration#contact')
    submit = page.locator('form button[type=submit]')
    status = page.locator('.form__status')
    copy = page.locator('[data-copy-request]')
    fields = {key: page.locator('#f-' + key) for key in FIELDS}
    page.locator('form button[type=submit]:enabled').wait_for()
    assert fields['interest'].input_value() == FIELDS['interest']
    assert len(probes) == 1 and not probes[0].post_data
    submit.click()
    fields['name'].fill(FIELDS['name'])
    fields['email'].fill('invalid')
    submit.click()
    assert not fields['email'].evaluate('e => e.validity.valid')
    for key in ('email', 'phone', 'message'):
        fields[key].fill(FIELDS[key])
    if mode == 'invalid':
        trap = page.locator('input[name="website"]')
        trap.evaluate("el => el.value = 'https://example.invalid'")
        submit.click()
        page.locator('.form__status--error').wait_for()
        trap.evaluate("el => el.value = ''")
    assert not sent and not unexpected, (sent, unexpected)
    with page.expect_request(lambda req: req.url == ENDPOINT and req.method == 'POST'):
        submit.click()
    if mode == 'pending':
        page.clock.fast_forward(20000)
        assert 'waiting for confirmation' in status.inner_text()
        assert submit.is_disabled()
        page.locator('form').evaluate('f => f.requestSubmit()')
        fields['message'].fill('Edits made while sending')
        held.pop().fulfill(status=200, json={'ok': True})
        page.get_by_text('have not been sent', exact=False).wait_for()
        assert submit.is_enabled()
        assert fields['message'].input_value() == 'Edits made while sending'
        assert not copy.is_visible()
    elif mode == 'accepted':
        page.get_by_text(THANKS, exact=True).wait_for()
        assert not copy.is_visible()
        for key, field in fields.items():
            assert field.input_value() == (FIELDS[key] if key == 'interest' else ''), key
    elif mode == 'preview':
        page.get_by_text('Preview successful. No email was sent.').wait_for()
        assert all(fields[key].input_value() == value for key, value in FIELDS.items())
    else:
        if mode == 'timeout':
            page.clock.fast_forward(30001)
        page.locator('.form__status--error').wait_for()
        assert status.inner_text() and THANKS not in status.inner_text()
        if mode == 'timeout':
            assert 'did not receive confirmation in time' in status.inner_text()
            held.pop().abort()
        if mode == 'rate-limit':
            assert 'too many requests' in status.inner_text()
        if mode == 'invalid':
            assert 'check your contact details' in status.inner_text()
        if mode == 'network':
            assert 'could not connect' in status.inner_text()
        assert all(fields[key].input_value() == value for key, value in FIELDS.items())
        email = page.locator('.form__recovery a')
        assert email.is_visible() and email.get_attribute('href') == 'mailto:' + INBOX
        assert page.locator('.contact__details a[href="tel:+12428209013"]').is_visible()
        copy.click()
        page.wait_for_function('!!window.copied')
        summary = page.evaluate('window.copied')
        assert all(value in summary for value in FIELDS.values())
    assert submit.is_enabled() and len(sent) == 1, (mode, len(sent))
    req = sent[0]
    assert req.headers['content-type'] == 'application/json'
    assert req.headers.get('origin') == ORIGIN
    assert req.headers.get('referer', '') in ('', ORIGIN + '/')
    assert req.post_data_json == {**FIELDS, 'website': ''}, req.post_data_json
    assert page.url == ORIGIN + '/index.html?service=sonos-integration#contact'
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not errors and not unexpected, (errors, unexpected)
    context.close()
    print(mode, width, 'passed', flush=True)


with sync_playwright() as play:
    browser = play.chromium.launch(channel='chrome', headless=True,
                                   args=['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND'])
    for case, viewport in CASES:
        check_case(browser, case, viewport)
    browser.close()
