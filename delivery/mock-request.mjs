// Browser-test bridge when loopback networking is unavailable. Never sends email.
import { mockHandler } from './mock-mail.mjs';
import { text } from 'node:stream/consumers';

const origin = 'http://127.0.0.1:8741';
const handle = mockHandler(origin, process.argv[2] || 'accept');
const response = await handle(new Request(origin + '/api/consultation', {
  method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json' },
  body: await text(process.stdin)
}));
console.log(JSON.stringify({ status: response.status, body: await response.json() }));
