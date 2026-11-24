// The phone form, its manifest, service worker and icon.
//
// The form keeps unsent items in localStorage ("outbox") and retries them when the
// phone is back online, so nothing typed is lost to a bad connection. Each item gets
// its id on the phone, so a retry is stored once.
//
// Note: the page's script avoids backticks and "${" so it can live in this template.

export const FORM_HTML = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#1e1e2e">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/icon-192.png">
<title>nb capture</title>
<style>
  :root {
    --bg: #f6f6f8; --card: #ffffff; --text: #1d1d22; --muted: #6b6b76; --line: #dcdce3;
    --accent: #3d6fd8; --accent-text: #ffffff; --warn: #a45a00; --ok: #2f7d3b;
    color-scheme: light;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #16161c; --card: #1f1f27; --text: #ececf1; --muted: #9a9aa8; --line: #33333f;
      --accent: #7aa2f7; --accent-text: #10101a; --warn: #e0a04a; --ok: #8bd49b;
      color-scheme: dark;
    }
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; background: var(--bg); color: var(--text);
    font: 16px/1.4 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  main { max-width: 640px; margin: 0 auto; padding: 16px 16px calc(24px + env(safe-area-inset-bottom)); }
  header { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 12px; }
  h1 { font-size: 20px; margin: 0; }
  #status { font-size: 13px; color: var(--muted); }
  #status.warn { color: var(--warn); }
  textarea { width: 100%; min-height: 9em; padding: 12px; border: 1px solid var(--line);
    border-radius: 12px; background: var(--card); color: var(--text); font: inherit; resize: vertical; }
  textarea:focus { outline: 2px solid var(--accent); outline-offset: 1px; border-color: transparent; }
  .row { display: flex; gap: 8px; margin-top: 10px; align-items: stretch; }
  .kind { display: flex; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
  .kind button { border: 0; background: var(--card); color: var(--muted); padding: 0 16px; font: inherit; }
  .kind button[aria-pressed="true"] { background: var(--line); color: var(--text); font-weight: 600; }
  #send { flex: 1; border: 0; border-radius: 12px; padding: 14px; font: inherit; font-weight: 600;
    background: var(--accent); color: var(--accent-text); }
  #send:disabled { opacity: 0.5; }
  .hint { font-size: 13px; color: var(--muted); margin: 10px 2px 0; }
  .hint code { font-size: 12px; background: var(--card); border: 1px solid var(--line);
    border-radius: 4px; padding: 0 4px; }
  h2 { font-size: 14px; color: var(--muted); font-weight: 600; margin: 22px 2px 8px;
    text-transform: uppercase; letter-spacing: 0.04em; }
  ul { list-style: none; padding: 0; margin: 0; }
  li { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px;
    margin-bottom: 8px; display: flex; gap: 10px; align-items: flex-start; }
  li .body { flex: 1; min-width: 0; }
  li .text { white-space: pre-wrap; overflow-wrap: anywhere; }
  li .meta { font-size: 12px; color: var(--muted); margin-top: 2px; }
  li .meta.ok { color: var(--ok); }
  li .meta.warn { color: var(--warn); }
  li button { border: 0; background: transparent; color: var(--muted); font-size: 20px; line-height: 1;
    padding: 2px 4px; }
  .empty { color: var(--muted); font-size: 14px; padding: 4px 2px; }
  #setup { display: none; background: var(--card); border: 1px solid var(--line); border-radius: 12px;
    padding: 14px; }
  #setup p { margin: 0 0 8px; }
  #setup input { width: 100%; padding: 10px; border-radius: 8px; border: 1px solid var(--line);
    background: var(--bg); color: var(--text); font: inherit; }
  #setup button { margin-top: 8px; border: 0; border-radius: 8px; padding: 10px 14px;
    background: var(--accent); color: var(--accent-text); font: inherit; font-weight: 600; }
  footer { margin-top: 24px; font-size: 12px; color: var(--muted); text-align: center; }
  footer a { color: var(--muted); }
</style>
</head>
<body>
<main>
  <header><h1>nb capture</h1><span id="status"></span></header>

  <section id="setup">
    <p><strong>Not set up yet.</strong> Run <code>nb phone link</code> on your computer and open the
      link it prints on this phone, or paste the token here.</p>
    <input id="token-input" type="password" autocomplete="off" placeholder="Token">
    <button id="token-save" type="button">Save</button>
  </section>

  <section id="capture">
    <textarea id="text" placeholder="Todo, note or link..." autofocus></textarea>
    <div class="row">
      <div class="kind" role="group" aria-label="Kind">
        <button type="button" data-kind="todo" aria-pressed="true">Todo</button>
        <button type="button" data-kind="note" aria-pressed="false">Note</button>
      </div>
      <button id="send" type="button">Send</button>
    </div>
    <p class="hint">A todo goes to your general list; start with <code>@notebook</code> or
      <code>@notebook/section</code> to file it there. A note goes to today's daily
      (<code>n:</code> at the start does the same). A link on its own is clipped.</p>

    <h2>Recent</h2>
    <ul id="items"><li class="empty">Nothing yet.</li></ul>
  </section>

  <footer><a href="#" id="forget">Forget token on this phone</a></footer>
</main>
<script>
(function () {
  var TOKEN_KEY = "nb-capture-token";
  var OUTBOX_KEY = "nb-capture-outbox";
  var KIND_KEY = "nb-capture-kind";

  function load(key, fallback) {
    try { var v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); }
    catch (e) { return fallback; }
  }
  function save(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {}
  }

  // One-time setup link: /#token=...  (the hash never reaches the server)
  var hash = new URLSearchParams(location.hash.slice(1));
  if (hash.get("token")) {
    save(TOKEN_KEY, hash.get("token"));
    history.replaceState(null, "", location.pathname + location.search);
  }

  var token = load(TOKEN_KEY, "");
  var outbox = load(OUTBOX_KEY, []);
  var kind = load(KIND_KEY, "todo");
  var recent = [];

  var $ = function (id) { return document.getElementById(id); };
  var text = $("text"), send = $("send"), statusEl = $("status"), list = $("items");

  function setStatus(msg, warn) {
    statusEl.textContent = msg || "";
    statusEl.className = warn ? "warn" : "";
  }

  function showSetup() {
    var ready = Boolean(token);
    $("setup").style.display = ready ? "none" : "block";
    $("capture").style.display = ready ? "block" : "none";
  }

  function setKind(k) {
    kind = k;
    save(KIND_KEY, k);
    Array.prototype.forEach.call(document.querySelectorAll(".kind button"), function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.kind === k));
    });
  }

  function api(method, path, body) {
    var opts = { method: method, headers: { "authorization": "Bearer " + token } };
    if (body !== undefined) {
      opts.headers["content-type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (r) {
      if (r.status === 401) { throw Object.assign(new Error("The token was not accepted"), { auth: true }); }
      if (!r.ok) { return r.json().catch(function () { return {}; }).then(function (j) {
        throw new Error(j.error || ("HTTP " + r.status)); }); }
      return r.json();
    });
  }

  function newId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12);
  }

  function when(iso) {
    var d = new Date(iso);
    var today = new Date();
    var t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === today.toDateString() ? t : d.toLocaleDateString() + " " + t;
  }

  function render() {
    var rows = outbox.map(function (o) {
      return { id: o.id, text: o.text, kind: o.kind, state: "unsent", at: o.created };
    });
    var queued = {};
    outbox.forEach(function (o) { queued[o.id] = true; });
    recent.forEach(function (r) {
      if (!queued[r.id]) rows.push({ id: r.id, text: r.text, kind: r.kind,
        state: r.acked_at ? "pulled" : "waiting", at: r.created_at });
    });
    list.innerHTML = "";
    if (!rows.length) {
      var e = document.createElement("li"); e.className = "empty"; e.textContent = "Nothing yet.";
      list.appendChild(e); return;
    }
    rows.forEach(function (row) {
      var li = document.createElement("li");
      var body = document.createElement("div"); body.className = "body";
      var t = document.createElement("div"); t.className = "text"; t.textContent = row.text;
      var m = document.createElement("div");
      var label = { unsent: "not sent yet", waiting: "waiting for nb", pulled: "in nb" }[row.state];
      m.className = "meta" + (row.state === "pulled" ? " ok" : row.state === "unsent" ? " warn" : "");
      m.textContent = (row.kind === "note" ? "note" : "") + (row.kind === "note" ? " \\u00b7 " : "")
        + label + " \\u00b7 " + when(row.at);
      body.appendChild(t); body.appendChild(m); li.appendChild(body);
      if (row.state !== "pulled") {
        var del = document.createElement("button");
        del.type = "button"; del.title = "Remove"; del.setAttribute("aria-label", "Remove");
        del.textContent = "\\u00d7";
        del.onclick = function () { remove(row); };
        li.appendChild(del);
      }
      list.appendChild(li);
    });
  }

  function refresh() {
    if (!token) return Promise.resolve();
    return api("GET", "/items").then(function (j) {
      recent = j.items || [];
      if (!outbox.length) setStatus("");
      render();
    }).catch(function (err) {
      if (err.auth) { setStatus(err.message, true); } else { setStatus("Offline", true); }
      render();
    });
  }

  var flushing = false;
  function flush() {
    if (flushing || !token || !outbox.length) return Promise.resolve();
    flushing = true;
    var item = outbox[0];
    return api("POST", "/items", { id: item.id, text: item.text, kind: item.kind })
      .then(function () {
        outbox = outbox.filter(function (o) { return o.id !== item.id; });
        save(OUTBOX_KEY, outbox);
        flushing = false;
        return outbox.length ? flush() : refresh().then(function () { setStatus("Sent"); });
      })
      .catch(function (err) {
        flushing = false;
        setStatus(err.auth ? err.message : (outbox.length + " waiting to send"), true);
        render();
      });
  }

  function remove(row) {
    if (row.state === "unsent") {
      outbox = outbox.filter(function (o) { return o.id !== row.id; });
      save(OUTBOX_KEY, outbox);
      render();
      return;
    }
    api("DELETE", "/items/" + encodeURIComponent(row.id))
      .then(refresh)
      .catch(function (err) { setStatus(err.message, true); refresh(); });
  }

  function submit() {
    var value = text.value.trim();
    if (!value) { text.focus(); return; }
    outbox.push({ id: newId(), text: value, kind: kind, created: new Date().toISOString() });
    save(OUTBOX_KEY, outbox);
    text.value = "";
    render();
    flush();
    text.focus();
  }

  // Share target: /share?title=...&text=...&url=...  Prefer a bare link (it gets clipped).
  if (location.pathname === "/share") {
    var q = new URLSearchParams(location.search);
    var parts = [q.get("url"), q.get("text"), q.get("title")].filter(Boolean);
    var link = null;
    parts.forEach(function (p) {
      var m = !link && p.match(/https?:\\/\\/\\S+/);
      if (m) link = m[0];
    });
    text.value = link || parts.join("\\n");
    history.replaceState(null, "", "/");
  }

  document.querySelectorAll(".kind button").forEach(function (b) {
    b.addEventListener("click", function () { setKind(b.dataset.kind); text.focus(); });
  });
  send.addEventListener("click", submit);
  text.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(); }
  });
  $("token-save").addEventListener("click", function () {
    var v = $("token-input").value.trim();
    if (!v) return;
    token = v; save(TOKEN_KEY, v); showSetup(); flush(); refresh();
  });
  $("forget").addEventListener("click", function (e) {
    e.preventDefault();
    if (!confirm("Forget the token on this phone?")) return;
    token = ""; save(TOKEN_KEY, ""); showSetup();
  });
  window.addEventListener("online", flush);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") { flush(); refresh(); }
  });

  setKind(kind);
  showSetup();
  render();
  flush();
  refresh();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  }
})();
</script>
</body>
</html>
`;

export const MANIFEST = JSON.stringify({
  name: "nb capture",
  short_name: "nb",
  description: "Send todos, notes and links to nb.",
  start_url: "/",
  scope: "/",
  display: "standalone",
  background_color: "#1e1e2e",
  theme_color: "#1e1e2e",
  icons: [
    { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
    { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
    { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    { src: "/icon.svg", sizes: "any", type: "image/svg+xml" },
  ],
  share_target: {
    action: "/share",
    method: "GET",
    params: { title: "title", text: "text", url: "url" },
  },
});

// Network first for the page, so an update shows up; the cached copy opens it offline
// (the outbox then holds what's typed until the phone is back online).
export const SERVICE_WORKER = `
const CACHE = "nb-capture-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png"];
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))
  )).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/items")) return;
  const key = e.request.mode === "navigate" ? "/" : e.request;
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        if (res.ok && e.request.mode === "navigate") {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put("/", copy));
        }
        return res;
      })
      .catch(() => caches.match(key).then((hit) => hit || Response.error()))
  );
});
`;

export const ICON_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="14" fill="#1e1e2e"/>
<rect x="16" y="14" width="32" height="36" rx="3" fill="none" stroke="#89b4fa" stroke-width="4"/>
<path d="M24 32l6 6 12-14" fill="none" stroke="#a6e3a1" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
</svg>`;
