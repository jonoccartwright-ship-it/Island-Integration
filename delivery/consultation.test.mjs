import { test } from 'node:test';
import assert from 'node:assert/strict';
import { handleConsultation } from './consultation.mjs';
import { mockHandler } from './mock-mail.mjs';

const site = 'https://www.island-integration.com';
const config = { RESEND_API_KEY: crypto.randomUUID(), CONSULTATION_FROM: 'test@example.invalid' };
const minimal = { name: 'Example Client', email: 'visitor+demo@example.invalid' };
const payload = { ...minimal, phone: '+1 242 555 0101', interest: 'Automated shades', message: 'Condo\n<notes>', website: '' };
const accepted = () => Response.json({ id: 'local-test' });
function request(data = payload, options = {}) {
  const { host = site, origin = host, method = 'POST', path = '/api/consultation', type = 'application/json' } = options;
  const headers = { 'Content-Type': type };
  if (origin) headers.Origin = origin;
  return new Request(host + path, { method, headers, body: method === 'GET' ? undefined :
    (typeof data === 'string' ? data : JSON.stringify(data)) });
}
async function check(reply, status) {
  assert.equal(reply.status, status);
  assert.equal(reply.headers.get('Cache-Control'), 'no-store');
  assert.deepEqual(await reply.json(), { ok: status === 200 });
}
async function rejectEarly(req, status, conf = config) {
  let called = false;
  await check(await handleConsultation(req, conf, () => { called = true; return accepted(); }), status);
  assert.equal(called, false);
}

test('sends only plain text to the fixed business inbox with a validated reply address', async () => {
  let envelope;
  const fakeSend = async (url, options) => {
    envelope = { url, options };
    return accepted();
  };
  const input = { ...payload, to: 'unexpected@example.invalid', subject: 'Untrusted' };
  await check(await handleConsultation(request(input), config, fakeSend), 200);
  const { url, options } = envelope;
  assert.equal(url, 'https://api.resend.com/emails');
  assert.equal(options.method, 'POST');
  assert.equal(options.headers.Authorization, 'Bearer ' + config.RESEND_API_KEY);
  assert.equal(options.redirect, 'error');
  assert.ok(options.signal instanceof AbortSignal);
  const mail = JSON.parse(options.body);
  assert.deepEqual(mail.to, ['info@island-integration.com']);
  assert.equal(mail.from, config.CONSULTATION_FROM);
  assert.equal(mail.reply_to, minimal.email);
  assert.equal(mail.subject, 'New website consultation request');
  assert.ok(!('html' in mail));
  for (const field of ['name', 'email', 'phone', 'interest', 'message']) assert.ok(mail.text.includes(payload[field]));
});

test('accepts required fields on either public host and respects limits', async () => {
  for (const host of [site, 'https://island-integration.com']) {
    await check(await handleConsultation(request(minimal, { host }), config, accepted), 200);
  }
  const max = { name: 'a'.repeat(100), email: 'a'.repeat(64)+'@'+('b'.repeat(62)+'.').repeat(2)+'c'.repeat(63), phone: '1'.repeat(40), interest: 's'.repeat(100), message: 'm'.repeat(4000) };
  assert.equal(max.email.length, 254);
  await check(await handleConsultation(request(max), config, accepted), 200);
  for (const [field, value] of Object.entries(max)) {
    await rejectEarly(request({ ...minimal, [field]: value + 'a' }), 422);
  }
});

test('rejects missing, unrelated and mismatched origins before sending', async () => {
  for (const options of [{ origin: '' }, { origin: 'null' }, { origin: 'https://example.invalid' },
    { host: 'http://127.0.0.1:8741' }, { host: 'https://example.invalid' },
    { host: 'https://island-integration.com', origin: site }]) {
    await rejectEarly(request(payload, options), 403);
  }
});

test('rejects invalid paths, methods, formats, JSON and oversized streamed bodies', async () => {
  await rejectEarly(request(payload, { path: '/wrong' }), 404);
  await rejectEarly(request(payload, { method: 'PUT' }), 405);
  await rejectEarly(request(payload, { type: 'text/plain' }), 415);
  await rejectEarly(request('not JSON'), 400);
  await rejectEarly(request('x'.repeat(32769)), 413);
  const long = request();
  long.headers.set('Content-Length', '65536');
  await rejectEarly(long, 413);
});

test('rejects invalid fields, extra header lines and filled bot trap', async () => {
  for (const invalid of [null, [], {}, {name: ' '}, {email: 'not-an-email'}, {email: 'a@b.invalid,other@b.invalid'},
    {email: 'x@y.invalid\r\nCc: z@y.invalid'}, {name: 'A\nB'}, {phone: []}, {interest: 1}, {message: true},
    {website: 'https://example.invalid'}]) {
    await rejectEarly(request(!invalid || Array.isArray(invalid) || !Object.keys(invalid).length ? invalid : { ...minimal, ...invalid }), 422);
  }
});

test('fails closed when credentials or sender are missing', async () => {
  for (const env of [{}, { ...config, RESEND_API_KEY: '' }, { ...config, CONSULTATION_FROM: 'invalid' }]) {
    await rejectEarly(request(), 503, env);
  }
});

test('rejects malformed reply addresses before handoff to the provider', async () => {
  for (const email of ['.mail@example.invalid', 'mail.@example.invalid', 'one..two@example.invalid',
    'me@-host.invalid', 'me@host-.invalid', 'a'.repeat(65) + '@host.invalid',
    'me@' + 'b'.repeat(64) + '.invalid']) {
    await rejectEarly(request({ ...payload, email }), 422);
  }
});

test('forwards only a validated, namespaced retry key and keeps it out of email content', async () => {
  const requestId = crypto.randomUUID();
  const keys = [];
  const send = (_, {headers, body}) => {
    keys.push(headers['Idempotency-Key']);
    assert.equal(body.includes(requestId), false);
    return accepted();
  };
  for (let n = 0; n < 2; n++) {
    await check(await handleConsultation(request({ ...payload, requestId }), config, send), 200);
  }
  assert.deepEqual(keys, Array(2).fill('consultation/' + requestId));
  for (const id of [123, null, {}, '', requestId + '\r\nX-Test: invalid']) {
    await rejectEarly(request({ ...payload, requestId: id }), 422);
  }
});

test('requires a successful provider receipt and never leaks upstream error details', async () => {
  for (const send of [() => Response.json({ id: 'invalid' }, { status: 429 }), () => Response.json({}),
    () => Response.json({ id: '   ' }), () => Response.json({ id: 'bad', error: 'upstream' }),
    () => new Response('malformed'), () => { throw new Error('private upstream error'); }]) {
    await check(await handleConsultation(request(), config, send), 502);
  }
  await check(await handleConsultation(request(), config, () => { throw new DOMException('Timeout', 'TimeoutError'); }), 504);
});

test('local mail stub supports all three preview modes on one configured loopback origin', async () => {
  const host = 'http://127.0.0.1:8741';
  for (const [mode, status] of [['accept', 200], ['reject', 502], ['unconfigured', 503]]) {
    const preview = mockHandler(host, mode);
    await check(await preview(request(payload, { host })), status);
    await check(await preview(request(payload, { host: 'http://127.0.0.1:8742' })), 403);
  }
});

test('reports readiness without sending or exposing private settings', async () => {
  let attempts = 0;
  for (const [env, ready] of [[config, true], [{}, false], [{...config, CONSULTATION_FROM: 'invalid'}, false]]) {
    const response = await handleConsultation(new Request(site + '/api/consultation'), env, () => attempts++);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    assert.deepEqual(await response.json(), { ready });
  }
  await rejectEarly(request(payload, { method: 'GET', origin: 'https://example.invalid' }), 403);
  await rejectEarly(request(payload, { method: 'GET', host: 'https://example.invalid' }), 403);
  assert.equal(attempts, 0);
});
