# Island Integration website

Static site for <https://www.island-integration.com>, published with GitHub Pages
using the custom domain in `CNAME`. The pages do not require a build. Direct
contact delivery runs separately from the static website.

## Structure

| Path | Purpose |
| --- | --- |
| `index.html`, `about.html`, `blog.html`, `404.html` | Main pages |
| `posts/*.html` | Blog articles (URLs are indexed; do not rename without a redirect) |
| `services/*.html`, `areas/*.html` | Service details and local coverage |
| `assets/css/site.css` | The whole design system. Colours, type and spacing are tokens at the top |
| `assets/js/site.js` | Mobile menu, scroll reveal, hero video, contact form |
| `public/` | Images, logo, icons, hero video, social-share images (`public/og/`) |
| `sitemap.xml`, `robots.txt` | Search engine files |
| `tools/optimize-images.cjs` | Resizes images and builds WebP/icon/social images |
| `delivery/` | Separate consultation handler, local test server and test mail adapter |
| `docs/equipment-sources.csv` | Product image credits, source links and placements |

## Common tasks

**Add a blog post**
1. Copy an existing file in `posts/` and edit the title, description, canonical URL, Open Graph tags,
   JSON-LD (`datePublished`), the article text and the cover image.
2. Add the new card and matching JSON-LD entry to `blog.html`. Keep the featured project first and order the remaining cards by publication date.
3. Add its URL to `sitemap.xml`. Keep the canonical and Open Graph URLs identical.
4. Give the page a unique social image URL in `public/og/`. Run `node tools/optimize-images.cjs --social-only` with Sharp installed.

**Add or replace an image**
1. Put the original JPEG in the right `public/` folder.
2. Reference it with `<picture>` like the existing images. Include `width`, `height` and descriptive `alt` text. Update the sharing image descriptions too.
3. Run `npm install --no-save --no-package-lock sharp` once, then `node tools/optimize-images.cjs`.
   This writes responsive variants, generates 1200 by 630 social previews from each page's first picture and may resize source JPEGs in place. Keep masters outside the repository.
4. For existing WebP product photos, use `--social-only` and supply the sizes referenced in the markup. Use `--trim-logos` only for fresh partner originals. Review the resulting diff before committing.

**Change the header, footer or phone/email**
The header and footer are repeated in each HTML file. Search for the old value across the repository
and change every occurrence. The phone number and email also appear in the JSON-LD on `index.html`.

## Contact form

The form checks the same-origin Cloudflare Worker at `/api/consultation`
before enabling Send. The Worker sends plain-text enquiries to
info@island-integration.com through Cloudflare Email Sending. The visitor's
email is used for replies. Entries remain available to copy or email if
delivery is unavailable. Service links preselect an editable option.
Local previews use simulated mail.
See [delivery setup and tests](delivery/README.md).

## Local checks

From the repository root, run the following with Python 3.10+ and Node.js 22+.
The browser checks also use Google Chrome and the Python Playwright package.

```sh
python tools/check-site.py
node --test delivery/consultation.test.mjs
python delivery/worker-check.py .
python delivery/form-check.py .
python delivery/availability-check.py .
python tools/check-browser.py
node delivery/preview.mjs . 8741 accept
```

The last command starts the [local preview](http://127.0.0.1:8741/). Stop it with Ctrl+C.
Use fictional details. Replace `accept` with `reject` or `unconfigured` for failure testing.

## Quality checklist before publishing
- Every page has a unique `<title>`, `<meta name="description">`, canonical URL and one `<h1>`.
- Use `/` for the homepage. Keep fragments and query strings, including `/?service=sonos-integration#contact`.
- Keep profile links in the business schema specific to the company. Each location page should describe that service area's actual coverage.
- When changing the shared stylesheet or script, refresh its `?v=` value on every HTML page with the first ten hexadecimal characters of its SHA-256 digest.
- Keep CSP directives aligned with the Cloudflare response header. Only the server header can enforce `frame-ancestors`.
- Every image has `alt`, `width` and `height`.
- `sitemap.xml` lists every indexable page.
- Test on a phone-width window and with the keyboard only (Tab / Enter / Esc).

## Equipment photography

The files in `public/equipment/` are WebP versions of manufacturer and product partner photography. Keep these separate from customer project photos. Check [sources and credits](docs/equipment-sources.csv) and confirm public marketing rights before release. The original Ocean Club project imagery remains in `public/blog/`. The desktop homepage video loads on request.
