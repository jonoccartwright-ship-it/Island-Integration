// Local development only. This server never reads mail credentials or sends email.
import { createServer } from 'node:http';
import { readFile, realpath } from 'node:fs/promises';
import { extname, resolve, sep } from 'node:path';
import { mockHandler } from './mock-mail.mjs';

const [folder, portText = '8741', mode = 'accept'] = process.argv.slice(2);
const port = Number(portText);
if (!folder || !Number.isInteger(port) || port < 1 || port > 65535 ||
    !['accept', 'reject', 'unconfigured'].includes(mode)) {
  throw new Error('Use node preview.mjs <site folder> [port] [accept|reject|unconfigured]');
}
const root = await realpath(folder);
const host = '127.0.0.1:' + port;
const origin = 'http://' + host;
const handle = mockHandler(origin, mode);
const types = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
  '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.webm': 'video/webm', '.mp4': 'video/mp4'
};

createServer(async (req, res) => {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Consultation-Preview', '1');
  res.setHeader('X-Robots-Tag', 'noindex');
  if (req.headers.host !== host) return res.writeHead(403).end();
  try {
    const url = new URL(req.url, origin);
    if (url.origin !== origin) return res.writeHead(403).end();
    if (url.pathname === '/api/consultation') {
      const request = new Request(url, {
        method: req.method, headers: req.headers,
        body: req.method === 'POST' ? req : undefined, duplex: 'half'
      });
      const reply = await handle(request);
      return res.writeHead(reply.status, Object.fromEntries(reply.headers)).end(await reply.text());
    }
    if (!['GET', 'HEAD'].includes(req.method)) return res.writeHead(405).end();
    const path = decodeURIComponent(url.pathname);
    const file = await realpath(resolve(root, path === '/' ? 'index.html' : '.' + path));
    const mime = types[extname(file).toLowerCase()];
    if (!file.startsWith(root + sep) || !mime) return res.writeHead(404).end();
    const content = await readFile(file);
    return res.writeHead(200, { 'Content-Type': mime }).end(req.method === 'HEAD' ? undefined : content);
  } catch {
    return res.writeHead(404).end();
  }
}).listen(port, '127.0.0.1', () => console.log('Offline mail preview (' + mode + ') ' + origin));
