"""Check the production contact form offline. All HTTP responses are intercepted."""
from pathlib import Path
import sys
from urllib.parse import parse_qsl, urlsplit

from playwright.sync_api import sync_playwright


ROOT = Path(sys.argv[1]).resolve()
ORIGIN = 'https://www.island-integration.com'
INBOX = 'info@island-integration.com'
ENDPOINT = 'https://formsubmit.co/ajax/' + INBOX
ASSETS = {'/index.html', '/assets/js/site.js', '/assets/css/site.css'}
CORS = {'Access-Control-Allow-Origin': ORIGIN, 'Access-Control-Allow-Methods': 'POST',
        'Access-Control-Allow-Headers': 'Content-Type, Accept'}
THANKS = 'Thank you. Your consultation request was submitted.'
FIELDS = {'name': 'Offline Tester', 'email': 'test+review@example.invalid',
          'phone': '+1 242 555 0101', 'service': 'Sonos integration',
          'message': 'Indoor & outdoor audio\nTwo rooms and a patio'}
CASES = [
    ('restricted', 375), ('activation', 320), ('unverified', 375), ('activation-403', 390), ('malformed', 375), ('network', 390), ('timeout', 375),
    ('rejected', 1280), ('ambiguous', 375), ('pending', 375),
    ('accepted-string', 320), ('accepted-boolean', 1280),
]


def accepted(route, flag=True):
    route.fulfill(status=200, headers=CORS, json={'success': flag, 'message': 'Thanks for the submission.'})


def check_case(browser, mode, width):
    sent, unexpected, errors, held = [], [], [], []

    def intercept(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.url.startswith(ORIGIN + '/') and req.method == 'GET' and path in ASSETS:
            return route.fulfill(path=ROOT / path[1:])
        if req.url == ORIGIN + '/index.html' and req.method == 'HEAD':
            policy = "connect-src 'self' https://cloudflareinsights.com"
            if mode != 'restricted':
                policy += ' ' + ENDPOINT
            return route.fulfill(status=200, headers={'Content-Security-Policy': policy}, body='')
        if req.url != ENDPOINT:
            if path == '/api/consultation' or req.method != 'GET' or req.resource_type in ('fetch', 'xhr'):
                unexpected.append((req.method, req.url))
            return route.abort()
        if req.method == 'OPTIONS':
            return route.fulfill(status=204, headers=CORS)
        if req.method != 'POST':
            unexpected.append((req.method, req.url))
            return route.abort()
        sent.append(req)
        if mode == 'pending':
            held.append(route)
            return
        if mode == 'network':
            return route.abort('failed')
        if mode == 'timeout':
            return route.abort('timedout')
        if mode == 'malformed':
            return route.fulfill(status=200, headers=CORS, content_type='text/html', body='<html>Bad reply</html>')
        if mode in ('activation', 'unverified'):
            return route.fulfill(status=200, headers=CORS, json={
                'success': 'false' if mode == 'activation' else True,
                'message': 'Please check your email to activate this form.'})
        if mode == 'activation-403':
            return route.fulfill(status=403, headers=CORS, json={'error': 'Please activate your form.'})
        if mode == 'ambiguous':
            return route.fulfill(status=200, headers=CORS, json={'message': 'OK'})
        if mode == 'rejected':
            return route.fulfill(status=503, headers=CORS, json={'success': True})
        return accepted(route, 'true' if mode == 'accepted-string' else True)

    context = browser.new_context(viewport={'width': width, 'height': 700},
                                  reduced_motion='reduce', service_workers='block')
    context.route('**/*', intercept)
    page = context.new_page()
    if mode == 'pending':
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
    fields = {key: page.locator('#f-' + ('interest' if key == 'service' else key)) for key in FIELDS}
    if mode == 'restricted':
        copy.wait_for()
        assert not submit.is_visible() and not sent and not unexpected
        assert not page.locator('[data-delivery-note]').is_visible()
        assert page.locator('.form__recovery a').get_attribute('href') == 'mailto:' + INBOX
        context.close()
        print('Blocked delivery falls back to direct email', flush=True)
        return
    page.locator('[data-delivery-note]').wait_for()
    assert submit.is_enabled() and fields['service'].input_value() == FIELDS['service']
    assert 'FormSubmit' in page.locator('[data-delivery-note]').inner_text()
    assert page.locator('[data-delivery-note]').is_visible()
    submit.click()
    fields['name'].fill(FIELDS['name'])
    fields['email'].fill('invalid')
    submit.click()
    assert not fields['email'].evaluate('e => e.validity.valid')
    for key in ('email', 'phone', 'message'):
        fields[key].fill(FIELDS[key])
    if mode == 'activation':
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
        accepted(held.pop())
        page.get_by_text('have not been sent', exact=False).wait_for()
        assert submit.is_enabled()
        assert fields['message'].input_value() == 'Edits made while sending'
        assert not copy.is_visible()
    elif mode.startswith('accepted'):
        page.get_by_text(THANKS, exact=True).wait_for()
        assert not copy.is_visible()
        for key, field in fields.items():
            assert field.input_value() == (FIELDS[key] if key == 'service' else ''), key
    else:
        page.locator('.form__status--error').wait_for()
        assert status.inner_text() and THANKS not in status.inner_text()
        if mode in ('activation', 'unverified', 'activation-403'):
            assert 'awaiting email confirmation' in status.inner_text()
        if mode == 'network':
            assert 'could not connect' in status.inner_text()
        assert all(fields[key].input_value() == value for key, value in FIELDS.items())
        email = page.locator('.form__recovery a')
        assert email.is_visible() and email.get_attribute('href') == 'mailto:' + INBOX
        copy.click()
        page.wait_for_function('!!window.copied')
        summary = page.evaluate('window.copied')
        assert all(value in summary for value in FIELDS.values())
    assert submit.is_enabled() and len(sent) == 1, (mode, len(sent))
    req = sent[0]
    assert req.headers['content-type'].startswith('application/x-www-form-urlencoded')
    assert req.headers.get('referer', '') in ('', ORIGIN + '/')
    payload = dict(parse_qsl(req.post_data, keep_blank_values=True))
    assert all(payload.get(key) == value for key, value in FIELDS.items()), payload
    assert payload.get('_subject') and payload.get('_url') == ORIGIN + '/' and payload.get('_honey') == ''
    assert not set(payload).intersection({'_cc', '_webhook', '_autoresponse', 'website', 'requestId'})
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
