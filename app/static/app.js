"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
const num = (n) => (n || 0).toLocaleString();
const store = { get: () => { try { return sessionStorage.getItem("key"); } catch { return null; } },
                set: (v) => { try { v ? sessionStorage.setItem("key", v) : sessionStorage.removeItem("key"); } catch {} } };
let key = store.get();

const REASONS = {
  mailbox_exists: "mailbox exists", delivered_recently: "you reached them recently", catch_all: "catch-all domain",
  role_account: "shared inbox (info@, sales@)", full_inbox: "inbox full", provider_accepts_all: "provider won't say",
  likely_typo: "likely typo", disposable: "disposable address", mailbox_not_found: "no such mailbox",
  mailbox_disabled: "mailbox disabled", bad_syntax: "not a valid address", unsupported_characters: "unsupported characters",
  blank: "blank row", no_domain: "domain doesn't exist", no_mail_server: "domain has no mail server",
  refuses_mail: "domain refuses mail", hard_bounce: "bounced before", unsubscribed: "unsubscribed",
  complaint: "marked you as spam", manual: "on your skip list", timeout: "server didn't answer",
  connection_failed: "couldn't connect", greylisted: "server kept deferring", temporary_failure: "temporary error",
  ip_blocked: "server blocked our IP", reverse_dns: "reverse DNS problem", dns_error: "DNS lookup failed",
  unclear_reply: "unclear reply", cancelled: "not checked",
};
const ACTIONS = { send: "Send", review: "Review", skip: "Skip", wait: "Not checked yet" };

async function api(path, opts = {}) {
  let r;
  try { r = await fetch(path, { ...opts, headers: { "X-API-Key": key || "", ...(opts.headers || {}) } }); }
  catch { throw new Error("Can't reach the server."); }
  if (r.status === 401) { show(false); throw new Error("That key isn't right."); }
  if (!r.ok) {
    const d = (await r.json().catch(() => ({}))).detail;
    throw new Error(typeof d === "string" ? d : `The server answered ${r.status}.`);
  }
  return r;
}

function show(signedIn) {
  $("login").hidden = signedIn; $("app").hidden = !signedIn; $("signout").hidden = !signedIn; $("engine").hidden = !signedIn;
  if (!signedIn) { store.set(null); key = null; $("key").focus(); }
}

$("login-form").onsubmit = async (e) => {
  e.preventDefault(); $("login-error").textContent = ""; key = $("key").value.trim();
  try { await api("/v1/status"); store.set(key); $("key").value = ""; show(true); refresh(); }
  catch (err) { $("login-error").textContent = err.message; }
};
$("signout").onclick = () => show(false);

async function upload(file) {
  if (!file) return;
  const msg = $("upload-msg"); msg.className = ""; msg.textContent = `Uploading ${file.name}…`;
  const body = new FormData(); body.append("file", file);
  try {
    const j = await (await api("/v1/jobs", { method: "POST", body })).json();
    msg.textContent = `Added ${num(j.total)} rows, reading addresses from “${j.email_column}”.`; refresh();
  } catch (err) { msg.className = "error"; msg.textContent = err.message; }
  $("file").value = "";
}
$("file").onchange = (e) => upload(e.target.files[0]);
const drop = $("drop");
for (const t of ["dragover", "dragenter"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); });
for (const t of ["dragleave", "drop"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); });
drop.addEventListener("drop", (e) => upload(e.dataTransfer.files[0]));

$("single").onsubmit = async (e) => {
  e.preventDefault();
  const out = $("one-result"), btn = e.submitter; btn.disabled = true; out.replaceChildren(el("p", { textContent: "Checking…" }));
  try {
    const r = await (await api("/v1/verify", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: $("one").value, wait: 45 }) })).json();
    out.replaceChildren(el("p", { className: `tag ${r.action}`, textContent: ACTIONS[r.action] }),
      el("p", { textContent: r.status === "pending" ? "Still in the queue. Check again in a few minutes." : `${r.email}: ${REASONS[r.reason] || r.reason}` }));
    if (r.suggestion) out.append(el("p", { textContent: `Did they mean ${r.suggestion}?` }));
  } catch (err) { out.replaceChildren(el("p", { className: "error", textContent: err.message })); }
  btn.disabled = false;
};

$("hfile").onchange = (e) => { $("hname").textContent = e.target.files[0]?.name || "Choose a CSV"; };
$("history").onsubmit = async (e) => {
  e.preventDefault();
  const msg = $("history-msg"), body = new FormData(); body.append("file", $("hfile").files[0]);
  if ($("htype").value) body.append("type", $("htype").value);
  try {
    const r = await (await api("/v1/history", { method: "POST", body })).json();
    const list = (o) => Object.entries(o).map(([k, v]) => `${num(v)} ${k.replace("_", " ")}`).join(", ");
    msg.className = ""; msg.textContent = `Imported ${list(r.imported) || "nothing"}.` + (Object.keys(r.ignored).length ? ` Ignored: ${list(r.ignored)}.` : "");
    e.target.reset(); $("hname").textContent = "Choose a CSV"; refresh();
  } catch (err) { msg.className = "error"; msg.textContent = err.message; }
};

async function download(job, action) {
  const r = await api(`/v1/jobs/${job.id}/download${action ? `?action=${action}&keep_duplicates=false` : ""}`);
  const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition"))?.[1] || "list.csv";
  const a = el("a", { href: URL.createObjectURL(await r.blob()), download: name }); a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

function jobCard(j) {
  const done = j.total - j.pending;
  const state = j.state === "running"
    ? `${num(done)} of ${num(j.total)} done` + (j.retrying ? `, ${num(j.retrying)} waiting to retry` : "")
    : j.state === "cancelled" ? "cancelled" : `${num(j.total)} rows`;
  const btn = (text, fn, cls = "dl") => { const b = el("button", { className: cls, textContent: text }); b.onclick = async () => { b.disabled = true; try { await fn(); } catch (e) { alert_(e.message); } b.disabled = false; }; return b; };
  const actions = el("span", { className: "actions" }, btn("Download all", () => download(j)));
  if (j.state === "running") actions.append(btn("Cancel", async () => { await api(`/v1/jobs/${j.id}/cancel`, { method: "POST" }); refresh(); }, "quiet"));
  else actions.append(btn("Delete", async () => { await api(`/v1/jobs/${j.id}`, { method: "DELETE" }); refresh(); }, "quiet"));
  const bar = el("div", { className: "bar" });
  const legend = el("div", { className: "legend" });
  for (const a of ["send", "review", "skip", "wait"]) {
    const n = j.by_action[a] || 0; if (!n) continue;
    const seg = el("i", { className: a, title: `${ACTIONS[a]}: ${num(n)}` }); seg.style.width = `${100 * n / j.total}%`; bar.append(seg);
    const box = el("div", { className: a }, el("h3", { textContent: `${ACTIONS[a]} ${num(n)}` }));
    const why = Object.entries((j.reasons_by_action || {})[a] || {}).sort((x, y) => y[1] - x[1]).slice(0, 3).map(([k, v]) => `${num(v)} ${REASONS[k] || k}`).join(", ");
    if (why) box.append(el("p", { textContent: why }));
    if (a !== "wait") box.append(btn("Download", () => download(j, a)));
    legend.append(box);
  }
  return el("article", { className: "job" }, el("div", { className: "job-head" }, el("strong", { textContent: j.filename }),
    el("span", { className: "meta", textContent: state }), actions), bar, legend);
}

function alert_(text, canResume = false) { $("alert").hidden = !text; $("alert-text").textContent = text || ""; $("resume").hidden = !canResume; }
$("resume").onclick = async () => { await api("/v1/resume", { method: "POST" }); refresh(); };

let timer, lastJobs = "";
async function refresh() {
  clearTimeout(timer);
  if (!key) return;
  try {
    const [st, jobs] = await Promise.all([api("/v1/status").then((r) => r.json()), api("/v1/jobs").then((r) => r.json())]);
    let line = `${num(st.checks_last_24h)} of ${num(st.max_per_day)} mailbox checks used in 24 hours`;
    if (st.daily_limit_until) line += `. More from ${new Date(st.daily_limit_until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
    $("engine").textContent = line;
    alert_(st.paused ? `Checks are paused. ${st.paused}` : st.reacher_error ? `Mailbox checks aren't running: ${st.reacher_error}.` : "", !!st.paused);
    if ($("alert").hidden && st.canaries.useless.length) alert_(`${st.canaries.useless.join(", ")} can't be used to detect a blocked IP, because its domain accepts every address. Choose another for CANARY_EMAILS.`);
    const now = JSON.stringify(jobs);
    if (now !== lastJobs || !$("jobs").childElementCount) {
      lastJobs = now;
      $("jobs").replaceChildren(...(jobs.length ? jobs.map(jobCard) : [el("p", { className: "empty", textContent: "No lists yet. Upload a CSV to start." })]));
    }
  } catch (err) { if (key) alert_(err.message); }
  timer = setTimeout(refresh, 4000);
}
show(!!key); if (key) refresh();
