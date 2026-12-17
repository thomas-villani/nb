// nb phone capture: a Cloudflare Worker with a D1 table.
//
// The phone posts text through the form at `/` (an installable PWA that is also an
// Android share target); `nb` pulls pending items and acks them. The Worker only stores
// text: what an item becomes (todo, note, clip) is decided by `nb` (nb/core/phone.py).
//
//   GET  /                   the form (no auth: the token lives in the browser)
//   GET  /share?title&text&url   the share target: the form, prefilled
//   POST /items              {id?, text, kind?}  -> 201 {id}
//   GET  /items?pending=1    items not yet acked, oldest first (for nb)
//   GET  /items              the 30 most recent items (for the form)
//   POST /items/ack          {ids: [...]}  marks items pulled
//   DELETE /items/<id>       removes an item nb hasn't pulled yet
//
// Every /items route needs `Authorization: Bearer <NB_CAPTURE_TOKEN>`.

import { FORM_HTML, MANIFEST, SERVICE_WORKER, ICON_SVG } from "./page.js";
import { ICON_192, ICON_512 } from "./icons.js";

const MAX_TEXT = 10000;
const KINDS = new Set(["todo", "note"]);
const PURGE_AFTER_DAYS = 30;

const SCHEMA = `CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  text TEXT NOT NULL,
  kind TEXT,
  acked_at TEXT
)`;

let schemaReady = false;

async function ensureSchema(db) {
  if (!schemaReady) {
    await db.prepare(SCHEMA).run();
    schemaReady = true;
  }
}

export function resetSchemaFlag() {
  schemaReady = false; // for tests
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function asset(body, type, cache = "no-cache") {
  return new Response(body, { headers: { "content-type": type, "cache-control": cache } });
}

function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

// Constant-time string comparison (crypto.subtle.timingSafeEqual is Workers-only).
function sameSecret(a, b) {
  const enc = new TextEncoder();
  const x = enc.encode(a);
  const y = enc.encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    diff |= (x[i] ?? 0) ^ (y[i] ?? 0);
  }
  return diff === 0;
}

function authorized(request, env) {
  const token = env.NB_CAPTURE_TOKEN;
  if (!token) return false;
  const header = request.headers.get("authorization") || "";
  const match = header.match(/^Bearer\s+(.+)$/i);
  return Boolean(match) && sameSecret(match[1].trim(), token);
}

async function readJson(request) {
  try {
    return await request.json();
  } catch {
    return null;
  }
}

async function createItem(request, env) {
  const body = await readJson(request);
  const text = typeof body?.text === "string" ? body.text.trim() : "";
  if (!text) return json({ error: "text is required" }, 400);
  if (text.length > MAX_TEXT) return json({ error: `text is longer than ${MAX_TEXT} characters` }, 413);
  const kind = KINDS.has(body?.kind) ? body.kind : null;
  // The form sends its own id so a retried send (flaky connection) is stored once.
  const id = typeof body?.id === "string" && /^[\w-]{8,64}$/.test(body.id) ? body.id : crypto.randomUUID();
  const created = new Date().toISOString();
  await env.DB.prepare("INSERT OR IGNORE INTO items (id, created_at, text, kind) VALUES (?, ?, ?, ?)")
    .bind(id, created, text, kind)
    .run();
  return json({ id }, 201);
}

async function listItems(url, env) {
  if (url.searchParams.get("pending")) {
    const { results } = await env.DB.prepare(
      "SELECT id, created_at, text, kind FROM items WHERE acked_at IS NULL ORDER BY created_at, id"
    ).all();
    return json({ items: results });
  }
  const { results } = await env.DB.prepare(
    "SELECT id, created_at, text, kind, acked_at FROM items ORDER BY created_at DESC, id DESC LIMIT 30"
  ).all();
  return json({ items: results });
}

async function ackItems(request, env) {
  const body = await readJson(request);
  const ids = Array.isArray(body?.ids) ? body.ids.filter((x) => typeof x === "string") : null;
  if (!ids) return json({ error: "ids must be a list" }, 400);
  const now = new Date().toISOString();
  const stmts = ids.map((id) =>
    env.DB.prepare("UPDATE items SET acked_at = ? WHERE id = ? AND acked_at IS NULL").bind(now, id)
  );
  const cutoff = new Date(Date.now() - PURGE_AFTER_DAYS * 86400e3).toISOString();
  stmts.push(env.DB.prepare("DELETE FROM items WHERE acked_at IS NOT NULL AND acked_at < ?").bind(cutoff));
  await env.DB.batch(stmts);
  return json({ acked: ids.length });
}

async function deleteItem(id, env) {
  const res = await env.DB.prepare("DELETE FROM items WHERE id = ? AND acked_at IS NULL").bind(id).run();
  const changed = res?.meta?.changes ?? 0;
  return changed ? json({ deleted: id }) : json({ error: "not found, or already pulled by nb" }, 404);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method;

    if (method === "GET") {
      if (path === "/" || path === "/share") return asset(FORM_HTML, "text/html; charset=utf-8");
      if (path === "/manifest.webmanifest") return asset(MANIFEST, "application/manifest+json");
      if (path === "/sw.js") return asset(SERVICE_WORKER, "text/javascript");
      if (path === "/icon.svg") return asset(ICON_SVG, "image/svg+xml", "max-age=86400");
      if (path === "/icon-192.png") return asset(b64ToBytes(ICON_192), "image/png", "max-age=86400");
      if (path === "/icon-512.png") return asset(b64ToBytes(ICON_512), "image/png", "max-age=86400");
    }

    if (path === "/items" || path.startsWith("/items/")) {
      if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
      await ensureSchema(env.DB);
      if (path === "/items" && method === "POST") return createItem(request, env);
      if (path === "/items" && method === "GET") return listItems(url, env);
      if (path === "/items/ack" && method === "POST") return ackItems(request, env);
      if (method === "DELETE") return deleteItem(decodeURIComponent(path.slice("/items/".length)), env);
      return json({ error: "method not allowed" }, 405);
    }

    return json({ error: "not found" }, 404);
  },
};
