import { test } from 'node:test';
import assert from 'node:assert/strict';
import worker, { handleConsultation } from './consultation.mjs';
import { mockHandler } from './mock-mail.mjs';

const site = 'https://www.island-integration.com';
const accepted = async () => ({ messageId: 'local-test' });
const config = { EMAIL: { send: accepted } };
const minimal = { name: 'Example Client', email: 'visitor+demo@example.invalid' };
const payload = { ...minimal, phone: '+1 242 555 0101', interest: 'Automated shades', message: 'Condo\n<notes>', website: '' };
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
async function rejectEarly(req, status) {
  let called = false;
  const env = { EMAIL: { send() { called = true; return accepted(); } } };
  await check(await handleConsultation(req, env), status);
  assert.equal(called, false);
}

test('sends only plain text to the fixed business inbox with a validated reply address', async () => {
  const sent = [];
  const env = { EMAIL: { async send(mail) { sent.push(mail); return accepted(); } } };
  const other = 'unexpected@example.invalid';
  const input = { ...payload, to: other, cc: other, bcc: other, replyTo: other,
    from: other, subject: 'Untrusted', html: '<b>Untrusted</b>', headers: { Cc: other } };
  await check(await worker.fetch(request(input), env, {}), 200);
  assert.equal(sent.length, 1);
  const [mail] = sent;
  assert.deepEqual(Object.keys(mail).sort(), ['from', 'replyTo', 'subject', 'text', 'to']);
  assert.equal(mail.to, 'info@island-integration.com');
  assert.equal(mail.from, 'website@forms.island-integration.com');
  assert.equal(mail.replyTo, minimal.email);
  assert.equal(mail.subject, 'New website consultation request');
  for (const field of ['name', 'email', 'phone', 'interest', 'message']) assert.ok(mail.text.includes(payload[field]));
});

test('accepts required fields on either public host and respects limits', async () => {
  for (const host of [site, 'https://island-integration.com']) {
    await check(await handleConsultation(request(minimal, { host }), config), 200);
  }
  const max = { name: 'a'.repeat(100), email: 'a'.repeat(64)+'@'+('b'.repeat(62)+'.').repeat(2)+'c'.repeat(63), phone: '1'.repeat(40), interest: 's'.repeat(100), message: 'm'.repeat(4000) };
  assert.equal(max.email.length, 254);
  await check(await handleConsultation(request(max), config), 200);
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

test('fails closed without a usable email binding', async () => {
  for (const env of [{}, { EMAIL: null }, { EMAIL: {} }, { EMAIL: { send: 'missing' } }]) {
    await check(await handleConsultation(request(), env), 503);
  }
});

test('rejects malformed reply addresses before handoff to the provider', async () => {
  for (const email of ['.mail@example.invalid', 'mail.@example.invalid', 'one..two@example.invalid',
    'me@-host.invalid', 'me@host-.invalid', 'a'.repeat(65) + '@host.invalid',
    'me@' + 'b'.repeat(64) + '.invalid']) {
    await rejectEarly(request({ ...payload, email }), 422);
  }
});

test('validates legacy request IDs and never passes them to the email binding', async () => {
  const requestId = crypto.randomUUID();
  let mail;
  const env = { EMAIL: { send(value) { mail = value; return accepted(); } } };
  await check(await handleConsultation(request({ ...payload, requestId }), env), 200);
  assert.equal(JSON.stringify(mail).includes(requestId), false);
  for (const id of [123, null, {}, '', requestId + '\r\nX-Test: invalid']) {
    await rejectEarly(request({ ...payload, requestId: id }), 422);
  }
});

test('requires a successful provider receipt and never leaks upstream error details', async () => {
  for (const receipt of [undefined, null, {}, { id: 'invalid' }, { messageId: 5 },
    { messageId: '   ' }, { messageId: 'bad', error: 'upstream' }]) {
    await check(await handleConsultation(request(), { EMAIL: { send: async () => receipt } }), 502);
  }
  for (const [error, status] of [[new Error('private upstream error'), 502], [new DOMException('Timeout', 'TimeoutError'), 504]]) {
    let attempts = 0;
    const env = { EMAIL: { async send() { attempts++; throw error; } } };
    await check(await handleConsultation(request(), env), status);
    assert.equal(attempts, 1);
  }
});

test('local mail stub supports all three preview modes on one configured loopback origin', async () => {
  const host = 'http://127.0.0.1:8741';
  for (const [mode, status] of [['accept', 200], ['reject', 502], ['unconfigured', 503]]) {
    const preview = mockHandler(host, mode);
    const health = await preview(new Request(host + '/api/consultation'));
    assert.deepEqual(await health.json(), { ready: mode !== 'unconfigured' });
    await check(await preview(request(payload, { host })), status);
    await check(await preview(request(payload, { host: 'http://127.0.0.1:8742' })), 403);
  }
});

test('reports readiness without sending or exposing private settings', async () => {
  let attempts = 0;
  const available = { EMAIL: { send() { attempts++; return accepted(); } } };
  for (const [env, ready] of [[available, true], [{}, false], [{ EMAIL: { send: null } }, false]]) {
    const response = await worker.fetch(new Request(site + '/api/consultation'), env);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    assert.deepEqual(await response.json(), { ready });
  }
  await rejectEarly(request(payload, { method: 'GET', origin: 'https://example.invalid' }), 403);
  await rejectEarly(request(payload, { method: 'GET', host: 'https://example.invalid' }), 403);
  assert.equal(attempts, 0);
});
