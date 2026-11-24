// Tests for the capture Worker, against an in-memory SQLite standing in for D1.
// Run: node --test nb/phone/worker/test/   (Node 22.5+, for node:sqlite)

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";

import worker, { resetSchemaFlag } from "../src/index.js";

// The slice of the D1 API the Worker uses: prepare().bind().run()/all(), batch().
function fakeD1() {
  const db = new DatabaseSync(":memory:");
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    run: async () => {
      const r = db.prepare(sql).run(...args);
      return { meta: { changes: Number(r.changes) } };
    },
    all: async () => ({ results: db.prepare(sql).all(...args).map((row) => ({ ...row })) }),
  });
  return {
    raw: db,
    prepare: (sql) => stmt(sql),
    batch: async (stmts) => Promise.all(stmts.map((s) => s.run())),
  };
}

const TOKEN = "secret-token";
let env;

beforeEach(() => {
  resetSchemaFlag();
  env = { DB: fakeD1(), NB_CAPTURE_TOKEN: TOKEN };
});

function call(method, path, body, token = TOKEN) {
  const headers = {};
  if (token) headers.authorization = `Bearer ${token}`;
  if (body !== undefined) headers["content-type"] = "application/json";
  const req = new Request(`https://nb.example.workers.dev${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return worker.fetch(req, env);
}

test("the form and its assets need no token", async () => {
  for (const [path, type] of [
    ["/", "text/html"],
    ["/share?url=https://x.test", "text/html"],
    ["/manifest.webmanifest", "application/manifest+json"],
    ["/sw.js", "text/javascript"],
    ["/icon-192.png", "image/png"],
  ]) {
    const res = await call("GET", path, undefined, null);
    assert.equal(res.status, 200, path);
    assert.ok(res.headers.get("content-type").startsWith(type), path);
  }
  const manifest = await (await call("GET", "/manifest.webmanifest", undefined, null)).json();
  assert.equal(manifest.share_target.action, "/share");
});

test("items need the token", async () => {
  assert.equal((await call("GET", "/items?pending=1", undefined, null)).status, 401);
  assert.equal((await call("GET", "/items?pending=1", undefined, "wrong")).status, 401);
  env.NB_CAPTURE_TOKEN = "";
  assert.equal((await call("GET", "/items?pending=1", undefined, "")).status, 401);
});

test("post, list pending, ack", async () => {
  const a = await call("POST", "/items", { text: "  buy shears  " });
  assert.equal(a.status, 201);
  const { id } = await a.json();
  await call("POST", "/items", { text: "idea", kind: "note" });

  let pending = (await (await call("GET", "/items?pending=1")).json()).items;
  assert.deepEqual(
    pending.map((i) => [i.text, i.kind]),
    [["buy shears", null], ["idea", "note"]]
  );

  const ack = await call("POST", "/items/ack", { ids: [id] });
  assert.equal(ack.status, 200);
  pending = (await (await call("GET", "/items?pending=1")).json()).items;
  assert.deepEqual(pending.map((i) => i.text), ["idea"]);

  const recent = (await (await call("GET", "/items")).json()).items;
  assert.equal(recent.length, 2);
  assert.ok(recent.find((i) => i.id === id).acked_at);
});

test("a retried send with the same id is stored once", async () => {
  const id = "0f8c2d7e-1111-4222-8333-944455556666";
  await call("POST", "/items", { id, text: "once" });
  await call("POST", "/items", { id, text: "once" });
  const pending = (await (await call("GET", "/items?pending=1")).json()).items;
  assert.equal(pending.length, 1);
  assert.equal(pending[0].id, id);
});

test("bad input is rejected", async () => {
  assert.equal((await call("POST", "/items", { text: "   " })).status, 400);
  assert.equal((await call("POST", "/items", { text: "x".repeat(10001) })).status, 413);
  assert.equal((await call("POST", "/items/ack", { ids: "nope" })).status, 400);
  // unknown kinds are stored as null, not refused
  await call("POST", "/items", { text: "t", kind: "weird" });
  const [item] = (await (await call("GET", "/items?pending=1")).json()).items;
  assert.equal(item.kind, null);
});

test("delete removes only items nb hasn't pulled", async () => {
  const { id: a } = await (await call("POST", "/items", { text: "oops" })).json();
  const { id: b } = await (await call("POST", "/items", { text: "kept" })).json();
  await call("POST", "/items/ack", { ids: [b] });
  assert.equal((await call("DELETE", `/items/${a}`)).status, 200);
  assert.equal((await call("DELETE", `/items/${b}`)).status, 404);
  const recent = (await (await call("GET", "/items")).json()).items;
  assert.deepEqual(recent.map((i) => i.text), ["kept"]);
});

test("acking purges items acked more than 30 days ago", async () => {
  await call("POST", "/items", { text: "old" });
  env.DB.raw.exec("UPDATE items SET acked_at = '2020-01-01T00:00:00.000Z'");
  await call("POST", "/items/ack", { ids: [] });
  assert.equal((await (await call("GET", "/items")).json()).items.length, 0);
});

test("unknown routes", async () => {
  assert.equal((await call("GET", "/nope")).status, 404);
  assert.equal((await call("PUT", "/items")).status, 405);
});
