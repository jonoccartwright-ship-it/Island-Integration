# Consultation delivery

## GitHub Pages

The public site uses the [FormSubmit AJAX endpoint](https://formsubmit.co/documentation)
for info@island-integration.com. The name, email, optional phone, service and
message are forwarded on submission. The visitor's email sets Reply-To.
FormSubmit retains submissions for 30 days. The form displays this before
submission and warns visitors to omit passwords and access codes.

The destination is fixed in `assets/js/site.js` and restricted by the
homepage's Content Security Policy. Only the two production HTTPS origins
enable external delivery. The script sends no cookies or URL query string.
The production path does not require a server key or a mailbox password.

### Host policy

The homepage checks its own HTTP headers with HEAD, without any visitor
fields or URL query. A restrictive connect-src header from the host can
block delivery even when the HTML policy permits it. While the known
restriction is in place the page offers manual copy, email and phone.

In the existing Content-Security-Policy **response header**, add the exact
FormSubmit destination to the existing connect-src directive on the homepage.
The relevant directive should read

```text
connect-src 'self' https://cloudflareinsights.com https://formsubmit.co/ajax/info@island-integration.com;
```

Keep all other directives unchanged. A second, more permissive header cannot
override the existing one. Check the response headers for both GET and HEAD
on `/` and `/index.html`. On Cloudflare, look for the existing rule under
[Rules Overview](https://developers.cloudflare.com/rules/transform/response-header-modification/).

### Activation

1. Send a clearly marked test using the [live form](https://www.island-integration.com/#contact).
2. On first use, confirm the activation link sent to info@island-integration.com. Check junk mail if necessary.
3. Send a separate, uniquely labelled test. Check that it arrives with all the fields and the expected Reply-To. An accepted submission on the site alone cannot confirm inbox delivery.

A pending activation, unreadable reply, timeout or rejected submission keeps
the visitor's details and offers copy and email recovery. FormSubmit does
not provide the retry protection of the optional server adapter. Check the
inbox before resending a test that timed out.

Run `python delivery/formsubmit-check.py .` from the project root to test
the production code with intercepted browser requests and no live mail.
Use fictional enquiries for all tests.

## Offline review

Use Node.js 22 or later. From this folder, run `node --test consultation.test.mjs`. No package installation is needed for these tests.

The optional browser check uses Python 3, Playwright and Google Chrome. Run `python form-check.py SITE_FOLDER` to simulate unavailable delivery, clipboard refusal, safe retries and successful submission at three widths. It uses local assets, an in-memory clipboard and injected responses.

To preview a local copy of the site, replace SITE_FOLDER with the directory containing the updated index.html, assets and other public pages.

```sh
node preview.mjs SITE_FOLDER 8741 accept
```

Open [the local preview](http://127.0.0.1:8741/). Stop with Ctrl+C. Replace `accept` with `reject` or `unconfigured` to simulate a provider failure or missing setup. The preview binds only to 127.0.0.1, uses a mail stub, and marks responses with `X-Consultation-Preview: 1`. The optional `mock-request.mjs` bridge accepts a JSON request on standard input for automated tests without a browser server.

## Optional self-hosted alternative

[GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) hosts the static site. Direct delivery needs a separate server or edge function on the website’s own domain.

1. Mount only `consultation.mjs` at `/api/consultation`. It exports a [module worker fetch handler](https://developers.cloudflare.com/workers/runtime-apis/handlers/fetch/) and a named `handleConsultation(request, env)` function. Keep the browser's original HTTPS URL and Origin header. Leave the rest of the site on Pages. Do not use the development preview server in production.
2. If choosing [Resend](https://resend.com/docs/api-reference/emails/send-email), [verify a sending domain](https://resend.com/docs/dashboard/domains/introduction). Set `RESEND_API_KEY` and `CONSULTATION_FROM` in the server’s private environment. Use a plain sender email address on the verified domain. Leave `CONSULTATION_PREVIEW_ORIGIN` unset. Keep credentials out of the browser, repository and logs.
3. Set a submission rate limit at the hosting provider. Exclude enquiry bodies and headers from logs. The handler limits request size, checks the origin and validates every field. Only the fixed business inbox, info@island-integration.com, receives mail. The visitor’s email is used for replies.
4. Before enabling the public form, use an authorized test enquiry to verify receipt and reply routing. A successful API response means the provider accepted the email for processing. Inbox delivery remains a separate check. Keep the visible phone and email options available if delivery fails.

## Self-hosted request contract

In self-hosted mode the form first makes a GET request to `/api/consultation` without any contact details. The handler returns HTTP 200 with `{"ready":true}` only when the mail settings are present and the sender address is valid. This check sends no email and cannot confirm inbox receipt. If the check fails, visitors can copy their request and email it, or call. Test both paths from the repository root with `python delivery/availability-check.py .` using Playwright and local responses.

POST JSON to `/api/consultation` from the same origin on the www or apex site. The fields are `name` (required, 100), `email` (required, 254), `phone` (40), `interest` (100), `message` (4,000) and `website` (empty spam trap). The body limit is 32 KiB.

HTTP 200 returns `{"ok":true}` only after the mail service returns a receipt ID. Other statuses return `{"ok":false}`. Keep the visitor’s text on any failure and allow a manual retry. Provider requests time out after eight seconds.

Where the browser supports UUID generation, the form also supplies an optional `requestId` (UUID v4). The handler forwards it as a namespaced [Resend idempotency key](https://resend.com/docs/dashboard/emails/idempotency-keys). A retry with unchanged details on the same open page can reuse the previous receipt for up to 24 hours. Editing the request or reloading the page starts a new submission. The browser keeps retry state in memory only.

When submission cannot be confirmed, the visitor can explicitly copy their enquiry and open an email. If clipboard access is unavailable, the visible text can be copied manually. The email link contains the business address only. The form never opens an email application on its own.
