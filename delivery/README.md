# Website consultation delivery

The public homepage checks `/api/consultation` before enabling Send. If the Worker is absent, the check fails or the binding is missing, the page offers copy, email and phone options. No visitor details are sent during this check.

## Hosting

GitHub Pages hosts the site. The separate Cloudflare Worker handles only the HTTPS consultation endpoint on the www hostname. Its source is `consultation.mjs`. The adjacent `wrangler.jsonc` describes its route and email binding. Merging changes to GitHub Pages alone does not update the Worker.

* Use [Cloudflare Email Sending](https://developers.cloudflare.com/email-service/) with the dedicated sending domain `forms.island-integration.com`. Keep the existing Microsoft 365 inbox and incoming mail records unchanged.
* Verify `info@island-integration.com` as a destination address. Bind Cloudflare Email Sending to the Worker as `EMAIL`. The dashboard offers only a binding name. The Worker fixes the recipient in code and ignores any client-supplied routing fields. Wrangler also restricts the binding with `destination_address`. The sender is `website@forms.island-integration.com`. The visitor's validated address becomes Reply-To.
* Keep local preview configuration out of production. The Worker uses no mailbox password or browser credential. Avoid logging enquiry bodies and headers.

## Acceptance checks

1. Check that the live endpoint responds to GET with HTTP 200 and `{"ready":true}`. This confirms a binding is present. It does not verify mail delivery.
2. From the [public form](https://www.island-integration.com/#contact), submit a clearly labelled authorized test. The Worker returns HTTP 200 and `{"ok":true}` only after the mail service returns a message ID.
3. Confirm the message in the destination inbox and check Reply-To, the selected service and line breaks in the project description. Check Email Sending activity and Junk if the message is missing. A timeout can still result in delivery, so check before retrying.

## Local tests

From the repository root run the checks in the main README. Chrome tests use simulated HTTP responses and a local clipboard mock. No real email is sent. To run the local preview with Node.js 22 or newer, use `node delivery/preview.mjs . 8741 accept`. Replace `accept` with `reject` or `unconfigured` to test failure modes.

## Request format

POST same-origin JSON with `name` and `email`, optional `phone`, `interest` and `message`, and an empty `website` spam trap. The Worker limits the body to 32 KiB and validates field lengths and single-line headers. The browser cannot select a different recipient. Keep the same-origin policy in both the HTML and the host response header.
