"""Phone capture: a Cloudflare Worker + D1 inbox that `nb` pulls from.

- `worker/`: the Worker (API + the phone form, an installable PWA and share target)
- `client`: settings (NB_CAPTURE_URL / NB_CAPTURE_TOKEN) and the HTTP client
- `items`: what an item becomes (todo, note, clip), parsed here so it can change
  without redeploying the Worker
- `pull`: `pull_phone_items` (write, then ack; idempotent) and the throttled
  `maybe_pull` used at the start of `nb todo` / `nb today`
- `deploy`: `nb phone deploy`, which drives wrangler

Everything here is stdlib-only on the hot path (urllib, not httpx), so the
opportunistic pull costs no import time.
"""
