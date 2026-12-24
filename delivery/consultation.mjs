// Mount only on /api/consultation. Supply secrets from the server environment.
const liveOrigins = new Set(['https://www.island-integration.com', 'https://island-integration.com']);
const limits = { name: 100, email: 254, phone: 40, interest: 100, message: 4000, website: 0 };
const maxBytes = 32 * 1024;
const singleLine = /[\x00-\x1f\x7f\u2028\u2029]/;
const address = /^[a-z0-9.!#$%&'*+/=?^_\x60{|}~-]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+)$/i;
const requestId = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function validMailbox(value) {
  if (value.length > limits.email) return false;
  const match = address.exec(value);
  if (!match) return false;
  const local = value.slice(0, value.indexOf('@'));
  if (local.length > 64 || local.startsWith('.') || local.endsWith('.') || local.includes('..')) return false;
  return match[1].split('.').every(label => label.length <= 63 && !label.startsWith('-') && !label.endsWith('-'));
}

function result(status) {
  const headers = { 'Cache-Control': 'no-store' };
  if (status === 405) headers.Allow = 'GET, POST';
  return Response.json({ ok: status === 200 }, { status, headers });
}

async function readJSON(request) {
  if (Number(request.headers.get('Content-Length')) > maxBytes) return result(413);
  const reader = request.body.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let body = '', size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > maxBytes) {
      await reader.cancel();
      return result(413);
    }
    body += decoder.decode(value, { stream: true });
  }
  return JSON.parse(body + decoder.decode());
}

function validate(data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return null;
  const fields = {};
  for (const [key, limit] of Object.entries(limits)) {
    const value = Object.hasOwn(data, key) ? data[key] : '';
    if (typeof value !== 'string' || value.length > limit) return null;
    if (key === 'message' ? /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value) : singleLine.test(value)) return null;
    fields[key] = value.trim();
  }
  if (Object.hasOwn(data, 'requestId')) {
    if (typeof data.requestId !== 'string' || !requestId.test(data.requestId)) return null;
    fields.requestId = data.requestId;
  }
  return fields.name && validMailbox(fields.email) ? fields : null;
}

export async function handleConsultation(request, env = {}, send = fetch) {
  const url = new URL(request.url);
  if (url.pathname !== '/api/consultation') return result(404);
  if (request.method !== 'GET' && request.method !== 'POST') return result(405);
  const origin = request.headers.get('Origin');
  const preview = url.origin === env.CONSULTATION_PREVIEW_ORIGIN &&
    url.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(url.hostname);
  if (!liveOrigins.has(url.origin) && !preview) return result(403);
  if ((origin !== null || request.method === 'POST') && origin !== url.origin) return result(403);
  const key = env.RESEND_API_KEY?.trim();
  const from = env.CONSULTATION_FROM?.trim();
  const ready = Boolean(key && from && !singleLine.test(from) && validMailbox(from));
  // Return availability only. This does not send mail.
  if (request.method === 'GET') {
    return Response.json({ ready }, { headers: { 'Cache-Control': 'no-store' } });
  }
  if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get('Content-Type') || '')) return result(415);
  let data;
  try {
    data = await readJSON(request);
  } catch {
    return result(400);
  }
  if (data instanceof Response) return data;
  const fields = validate(data);
  if (!fields) return result(422);
  const { name, email, phone, interest, message } = fields;
  if (!ready) return result(503);

  const text = [
    'Island Integration website enquiry',
    'Name: ' + name, 'Email: ' + email, 'Phone: ' + (phone || 'Not provided'),
    'Service: ' + (interest || 'Not specified'), '', 'Project details', message || 'Not provided'
  ].join('\n');
  try {
    const headers = { 'Content-Type': 'application/json', Authorization: 'Bearer ' + key };
    if (fields.requestId) headers['Idempotency-Key'] = 'consultation/' + fields.requestId;
    const response = await send('https://api.resend.com/emails', {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(8000),
      headers,
      body: JSON.stringify({
        from, to: ['info@island-integration.com'], reply_to: email,
        subject: 'New website consultation request', text
      })
    });
    if (!response.ok) return result(502);
    const receipt = await response.json();
    if (typeof receipt?.id !== 'string' || !receipt.id.trim() || receipt.error) return result(502);
    return result(200);
  } catch (error) {
    return result(error?.name === 'TimeoutError' ? 504 : 502);
  }
}

// Fetch-compatible server runtimes may pass a third context argument.
export default { fetch: (request, env) => handleConsultation(request, env) };
