# Phone capture

A Cloudflare Worker with a D1 table: the phone sends text from a small web form, and
`nb` pulls it in. Free tier and a `*.workers.dev` address are enough; no domain needed.

## Setup

```bash
npx wrangler login     # once (opens a browser); needs Node.js
nb phone deploy        # creates the D1 database, deploys, saves URL + token to .nb/.env
nb phone link          # the setup link + QR code (uv sync --extra phone) for the phone
```

Open the link on the phone, then "Add to Home screen" / "Install app". On Android the
installed app also shows up in the share sheet: sharing a page sends its link.

`nb phone deploy` again updates the Worker and keeps the token; `--new-token` replaces it
(phones then need the new link). The generated wrangler config lives in
`notes_root/.nb/phone/wrangler.json`; the Worker's source stays in this package.

`cf deploy` (the newer Cloudflare CLI) delegates to wrangler but failed on Windows with
`spawn EFTYPE` (cf 0.15), so `nb` runs wrangler through `npx` itself.

## What an item becomes

Decided by `nb` (`items.py`), not the Worker, so the rules change without a redeploy.

| Sent | Becomes |
|---|---|
| `buy pruning shears` | todo in the general list |
| `@work/clients call Bob` | todo in work/clients' todo file (notebook prefix/fuzzy match; unmatched goes to General as typed) |
| `n: idea ...`, or the Note toggle | a timestamped line in the default notebook's daily for the day it was sent (`n: @work ...`: work's daily) |
| a link on its own | clipped into `inbox.default_notebook`; if the clip fails, a "read <url>" todo |

## When `nb` pulls

- `nb todo` / `nb today`: at most every 10 minutes, giving up after about a second, and
  leaving links (clipping is slow) for a full pull
- `nb phone pull`, `nb inbox pull`
- the tray app (`nb quickcapture`, `nb quickcapture install` to start it at login): every
  5 minutes, with a notification when something came in

Write first, then ack: an item is claimed in the `phone_items` state table before it's
written, so overlapping pulls don't write it twice, and a written item whose ack got lost
is only acked next time.

## The Worker

`worker/src/index.js` (API), `page.js` (form, manifest, service worker), `icons.js`.
Tests: `cd nb/phone/worker && node --test` (Node 22.5+). Locally:
`npx wrangler dev --config <a wrangler.json>` with `NB_CAPTURE_TOKEN=...` in `.dev.vars`.

The form keeps unsent items on the phone and retries when it's back online; acked items
are purged from D1 after 30 days. The token sits in the phone's localStorage (it arrives in
the link's `#hash`, which never reaches the server). Anyone with the token can add items,
which only become todos and notes; to put a login in front, add Cloudflare Access.
