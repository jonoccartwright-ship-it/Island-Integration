#!/usr/bin/env node
/**
 * Island Integration — image pipeline
 *
 * Usage (from the repository root):
 *   npm install --no-save sharp        # one-time, dev only
 *   node tools/optimize-images.cjs
 *
 *   node tools/optimize-images.cjs --social-only   # just regenerate link previews
 *   node tools/optimize-images.cjs --trim-logos    # only after importing new partner originals
 *
 * What it does
 *  1. Caps oversized source JPEGs in place (e.g. 9504px wide -> 2400px).
 *  2. Writes responsive WebP variants next to each source: name-<width>.webp
 *  3. Rebuilds the logo, favicon and touch icon from public/logo-source.png
 *     (only if that file exists) or from the existing public/logo.png.
 *  4. Builds 1200x630 social-share (Open Graph) images in public/og/.
 *
 * It is safe to re-run: files already within their size caps are left alone.
 * Generated variants (*-480.webp etc.) are never used as inputs.
 */
const fs = require('fs');
const path = require('path');
const sharp = require('sharp');

const ROOT = path.resolve(__dirname, '..');
const PUB = path.join(ROOT, 'public');

/** [directory, { cap: max width of the JPEG fallback, widths: WebP widths, q: quality }] */
const GROUPS = [
  ['services', { cap: 1200, widths: [480, 960], q: 78 }],
  ['partners', { cap: 640, widths: [320], q: 84, trim: true }],
  ['blog', { cap: 1600, widths: [640, 1200], q: 78 }],
];
const SINGLES = [
  ['about-hero.jpg', { cap: 2400, widths: [800, 1280, 1920, 2400], q: 72 }],
  ['blog-hero-poster.jpg', { cap: 1600, widths: [800, 1487], q: 74 }],
];

const kb = (f) => (fs.statSync(f).size / 1024).toFixed(0) + 'KB';

async function processJpeg(file, { cap, widths, q, trim }) {
  if (trim && process.argv.includes('--trim-logos')) {
    // logos ship with large white margins; trim them so they fill their tile
    const t = await sharp(file).trim({ threshold: 14 }).extend({ top: 10, bottom: 10, left: 14, right: 14, background: '#ffffff' }).jpeg({ quality: 92, mozjpeg: true }).toBuffer();
    fs.writeFileSync(file, t);
  }
  const meta = await sharp(file).metadata();
  const base = file.replace(/\.jpe?g$/i, '');
  const before = fs.statSync(file).size;

  // 1. cap the fallback JPEG in place (only when needed)
  if (meta.width > cap || before > 450 * 1024) {
    const buf = await sharp(file)
      .rotate()
      .resize({ width: Math.min(meta.width, cap), withoutEnlargement: true })
      .jpeg({ quality: q + 4, mozjpeg: true, progressive: true })
      .toBuffer();
    if (buf.length < before) fs.writeFileSync(file, buf);
  }

  // 2. responsive WebP variants (never upscale)
  const finalMeta = await sharp(file).metadata();
  const usable = widths.filter((w) => w <= finalMeta.width);
  // also emit the native width when the source sits well between two breakpoints,
  // so high-density screens are not served a needlessly small image
  const top = usable.length ? Math.max(...usable) : 0;
  const list = usable.length ? usable.slice() : [finalMeta.width];
  if (usable.length && finalMeta.width - top > 150) list.push(finalMeta.width);
  for (const w of list) {
    await sharp(file)
      .resize({ width: w, withoutEnlargement: true })
      .webp({ quality: q, effort: 6 })
      .toFile(`${base}-${w}.webp`);
  }
  console.log(
    path.relative(ROOT, file).padEnd(38),
    `${meta.width}px ${(before / 1024).toFixed(0)}KB -> ${finalMeta.width}px ${kb(file)}`,
    '| webp:', list.join(',')
  );
}

async function logos() {
  const src = fs.existsSync(path.join(PUB, 'logo-source.png'))
    ? path.join(PUB, 'logo-source.png')
    : path.join(PUB, 'logo.png');
  const meta = await sharp(src).metadata();
  if (meta.width > 1200 || path.basename(src) === 'logo-source.png') {
    // keep a 1200px master only when the source is huge
    const master = await sharp(src).resize({ width: 1200, withoutEnlargement: true }).png({ compressionLevel: 9, palette: true, quality: 90 }).toBuffer();
    fs.writeFileSync(path.join(PUB, 'logo.png'), master);
  }
  const logo = path.join(PUB, 'logo.png');
  for (const w of [240]) {
    await sharp(logo).resize({ width: w }).png({ compressionLevel: 9, palette: true, quality: 90 }).toFile(path.join(PUB, `logo-${w}.png`));
  }
  // icon: the gear-and-rooftops mark (top ~68% of the wordmark lockup)
  const m = await sharp(logo).metadata();
  const markH = Math.round(m.height * 0.69);
  const mark = await sharp(logo).extract({ left: Math.round(m.width * 0.16), top: 0, width: Math.round(m.width * 0.68), height: markH }).toBuffer();
  const icon = async (size, bg, file, opts = {}) => {
    const inner = await sharp(mark)
      .resize({ width: Math.round(size * 0.9), height: Math.round(size * 0.9), fit: 'inside' })
      .toBuffer();
    await sharp({ create: { width: size, height: size, channels: 4, background: bg } })
      .composite([{ input: inner, gravity: 'center' }])
      .png({ compressionLevel: 9, ...opts })
      .toFile(path.join(PUB, file));
  };
  const clear = { r: 255, g: 255, b: 255, alpha: 0 };
  await icon(512, clear, 'icon-512.png');
  await icon(192, clear, 'icon-192.png');
  await icon(32, clear, 'favicon-32.png');
  await icon(180, { r: 255, g: 255, b: 255, alpha: 1 }, 'apple-touch-icon.png');
  console.log('logo + icons written');
}

async function og(name, srcFile, { position = 'centre' } = {}) {
  fs.mkdirSync(path.join(PUB, 'og'), { recursive: true });
  const out = path.join(PUB, 'og', `${name}.jpg`);
  const meta = await sharp(srcFile).metadata();
  const W = 1200, H = 630;
  if (meta.width >= W * 0.8 && meta.width / meta.height >= 1.3 && meta.width / meta.height <= 2.55 && !meta.hasAlpha) {
    await sharp(srcFile).resize(W, H, { fit: 'cover', position }).jpeg({ quality: 80, mozjpeg: true }).toFile(out);
  } else {
    // small source: blurred cover backdrop + sharp contained foreground
    const bg = await sharp(srcFile).flatten({ background: '#e8edf1' }).resize(W, H, { fit: 'cover' }).blur(28).modulate({ brightness: 0.8 }).toBuffer();
    const fg = await sharp(srcFile).resize({ height: H, width: W, fit: 'inside' }).toBuffer();
    await sharp(bg).composite([{ input: fg, gravity: 'center' }]).jpeg({ quality: 82, mozjpeg: true }).toFile(out);
  }
  console.log('og/' + name + '.jpg', kb(out));
}

// Keep shared links in sync with actual page photos, including future services and posts.
async function buildSocialImages() {
  const files = ['index.html', 'about.html', 'blog.html'];
  for (const section of ['areas', 'services', 'posts']) {
    const list = fs.readdirSync(path.join(ROOT, section)).filter(f => f.endsWith('.html'));
    files.push(...list.sort().map(f => path.join(section, f)));
  }
  const built = new Set();
  for (const rel of files) {
    const file = path.join(ROOT, rel);
    const html = fs.readFileSync(file, 'utf8');
    const target = html.match(/property="og:image" content="https:\/\/www\.island-integration\.com\/public\/og\/([a-z0-9-]+)\.jpg"/);
    const lead = html.match(/<picture>[\s\S]*?<img\s+src="((?:\.\.\/)?public\/[^"]+)"/);
    if (!target || !lead || built.has(target[1])) throw Error('Missing or duplicate image mapping in ' + rel);
    built.add(target[1]);
    const src = path.resolve(path.dirname(file), lead[1]);
    if (!src.startsWith(PUB + path.sep)) throw Error('Expected a site image for ' + rel);
    await og(target[1], src);
  }
  console.log('Social previews built:', built.size);
}

(async () => {
  if (!process.argv.includes('--social-only')) {
    for (const [dir, cfg] of GROUPS) {
      const d = path.join(PUB, dir);
      for (const f of fs.readdirSync(d).filter(f => /\.jpe?g$/i.test(f)).sort()) {
        await processJpeg(path.join(d, f), cfg);
      }
    }
    for (const [f, cfg] of SINGLES) await processJpeg(path.join(PUB, f), cfg);
    await logos();
  }
  await buildSocialImages();
})().catch(e => { console.error(e); process.exitCode = 1; });
