/* Traceroute Lab: routing, data, lab-server connection, network diagrams and the
   Lab / Experiments / Evaluation / Server pages. Lessons live in learn.js. */
"use strict";

const App = (() => {
  const S = { data: {}, server: null, health: null, routes: {}, timers: new Set() };

  // ------------------------------------------------------------------ small helpers
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const LS = {
    get(k) { try { return localStorage.getItem("tl:" + k); } catch { return null; } },
    set(k, v) { try { v == null ? localStorage.removeItem("tl:" + k) : localStorage.setItem("tl:" + k, v); } catch { /* private mode */ } },
  };
  const fmtTime = s => { s = Math.max(0, Math.round(s)); return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`; };
  const later = (fn, ms) => { const t = setTimeout(() => { S.timers.delete(t); fn(); }, ms); S.timers.add(t); return t; };

  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r.json();
  }

  // ------------------------------------------------------------------ lab server
  const token = () => LS.get("token") || "";
  async function api(path, opts = {}) {
    if (!S.server) throw new Error("No lab server connected. Add one on the Server page.");
    const headers = { ...(opts.body ? { "Content-Type": "application/json" } : {}) };
    if (token()) headers.Authorization = "Bearer " + token();
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), opts.timeout || 15000);
    try {
      const r = await fetch(S.server + path, { method: opts.method || "GET", headers, body: opts.body ? JSON.stringify(opts.body) : undefined, signal: ctl.signal });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || `The server answered ${r.status}`);
      return j;
    } catch (e) {
      if (e.name === "AbortError") throw new Error("The lab server did not answer in time.");
      if (e instanceof TypeError) throw new Error("Could not reach the lab server (offline, wrong address, or not allowed from this site).");
      throw e;
    } finally { clearTimeout(t); }
  }

  async function probe(url) {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 5000);
    try {
      const r = await fetch(url.replace(/\/+$/, "") + "/api/health", { signal: ctl.signal, cache: "no-store" });
      if (!r.ok) return null;
      const j = await r.json();
      return j && j.ok ? j : null;
    } catch { return null; } finally { clearTimeout(t); }
  }

  async function connect(preferred) {
    const cfg = (window.TRACELAB_CONFIG || {}).server;
    const own = location.protocol.startsWith("http") ? location.origin : null;
    const list = [...new Set([preferred, LS.get("server"), cfg, own].filter(Boolean).map(u => u.replace(/\/+$/, "")))];
    S.server = null; S.health = null;
    for (const url of list) {
      const h = await probe(url);
      if (h) { S.server = url; S.health = h; break; }
    }
    renderStatus();
    return S.server;
  }

  function renderStatus() {
    const el = $("#status");
    el.classList.toggle("on", !!S.server);
    el.classList.toggle("busy", !!(S.health && (S.health.busy || S.health.queued)));
    const h = S.health;
    $("span", el).textContent = !S.server ? "No lab server · saved results"
      : h.busy || h.queued ? `Lab server busy · ${h.queued} waiting` : "Lab server connected";
  }

  setInterval(async () => {
    if (!S.server || document.hidden) return;
    const h = await probe(S.server);
    if (h) { S.health = h; renderStatus(); }
  }, 20000);

  // ------------------------------------------------------------------ jobs
  function jobPanel(el, spec, onDone) {
    el.hidden = false;
    el.innerHTML = `<div class="job"><div class="head"><span class="chip info">Sending…</span></div></div>`;
    let stopped = false;
    const render = job => {
      const st = job.state, now = Date.now() / 1000;
      const chip = { queued: "warn", running: "info", done: "good", failed: "bad" }[st];
      const label = { queued: "Waiting in line", running: "Running", done: "Finished", failed: "Failed" }[st];
      const detail = st === "queued" ? `position ${job.position ?? "?"} in the queue`
        : st === "running" ? `for ${fmtTime(now - job.started)}`
          : st === "done" ? `in ${fmtTime(job.finished - job.started)}` : esc(job.error || "");
      const lines = (job.log || "").trimEnd().split("\n");
      el.innerHTML = `<div class="job"><div class="head"><span class="chip ${chip}">${label}</span><span class="small muted">${detail}</span></div>
        ${st === "queued" || st === "running" ? '<div class="bar"><i></i></div>' : ""}
        ${job.log ? `<details ${st === "running" ? "open" : ""}><summary class="small">Server log (${lines.length} lines)</summary><pre class="term">${esc(lines.slice(-60).join("\n"))}</pre></details>` : ""}</div>`;
      const pre = $("pre", el); if (pre) pre.scrollTop = pre.scrollHeight;
    };
    const poll = async id => {
      if (stopped || !document.body.contains(el)) return;
      try {
        const job = await api(`/api/jobs/${id}`);
        render(job);
        if (job.state === "done") onDone(job);
        else if (job.state !== "failed") later(() => poll(id), job.state === "queued" ? 2500 : 1500);
      } catch (e) { el.innerHTML = `<div class="job"><span class="chip bad">Lost contact</span><span class="small">${esc(e.message)}</span></div>`; }
    };
    api("/api/jobs", { method: "POST", body: spec }).then(job => { render(job); poll(job.id); })
      .catch(e => { el.innerHTML = `<div class="job"><div class="head"><span class="chip bad">Not started</span><span class="small">${esc(e.message)}</span></div></div>`; });
    return () => { stopped = true; };
  }

  // ------------------------------------------------------------------ network diagrams
  function bfs(adj, start) {
    const d = { [start]: 0 }, q = [start];
    while (q.length) { const u = q.shift(); for (const v of adj[u] || []) if (!(v in d)) { d[v] = d[u] + 1; q.push(v); } }
    return d;
  }

  function layout(topo) {
    const names = Object.keys(topo.nodes), adj = {};
    names.forEach(n => adj[n] = []);
    topo.edges.forEach(([a, b]) => { adj[a].push(b); adj[b].push(a); });
    const ds = bfs(adj, names.includes("src") ? "src" : names[0]);
    const dd = names.includes("dst") ? bfs(adj, "dst") : {};
    const key = n => (ds[n] ?? 0) - (dd[n] ?? 0);
    const order = [...names].sort((a, b) => key(a) - key(b) || a.localeCompare(b));
    const rank = {}, preds = {};
    names.forEach(n => preds[n] = []);
    topo.edges.forEach(([a, b]) => { const [u, v] = key(a) < key(b) || (key(a) === key(b) && a < b) ? [a, b] : [b, a]; preds[v].push(u); });
    order.forEach(n => rank[n] = preds[n].length ? Math.max(...preds[n].map(p => (rank[p] ?? 0) + 1)) : 0);
    const cols = {};
    order.forEach(n => (cols[rank[n]] ||= []).push(n));
    // each node sits level with the average of its predecessors; nodes in a column keep a minimum gap
    const pos = {}, colGap = 112, rowGap = 74;
    Object.keys(cols).map(Number).sort((a, b) => a - b).forEach(r => {
      const c = cols[r];
      const want = n => preds[n].length ? preds[n].reduce((s, p) => s + (pos[p]?.y ?? 0), 0) / preds[n].length : 0;
      c.sort((a, b) => want(a) - want(b) || a.localeCompare(b));
      const ys = [];
      c.forEach((n, i) => ys.push(i ? Math.max(want(n), ys[i - 1] + rowGap) : want(n)));
      const shift = c.reduce((s, n, i) => s + want(n) - ys[i], 0) / c.length;
      c.forEach((n, i) => pos[n] = { x: 54 + r * colGap, y: ys[i] + shift });
    });
    const top = Math.min(...Object.values(pos).map(p => p.y)), bottom = Math.max(...Object.values(pos).map(p => p.y));
    Object.values(pos).forEach(p => p.y += 46 - top);
    const W = 108 + Math.max(...Object.values(rank)) * colGap, H = bottom - top + 110;
    return { pos, W, H };
  }

  function drawTopology(topo, over = {}) {
    const { pos, W, H } = layout(topo);
    const has = (list, a, b) => (list || []).some(([x, y]) => (x === a && y === b) || (x === b && y === a));
    const seen = new Set(over.nodes_seen || []);
    let g = "";
    topo.edges.forEach(([a, b]) => {
      g += `<line class="d-edge${has(over.true_links, a, b) ? " true" : ""}" x1="${pos[a].x}" y1="${pos[a].y}" x2="${pos[b].x}" y2="${pos[b].y}"/>`;
    });
    (over.false_links || []).forEach(([a, b]) => {
      if (!pos[a] || !pos[b]) return;
      const mx = (pos[a].x + pos[b].x) / 2, my = (pos[a].y + pos[b].y) / 2, dx = pos[b].x - pos[a].x, dy = pos[b].y - pos[a].y;
      const len = Math.hypot(dx, dy) || 1, bend = 38;
      let px = -dy / len, py = dx / len;
      if (py > 0 || (py === 0 && px > 0)) { px = -px; py = -py; } // always bend upward, away from the drawn links below
      g += `<path class="d-false" d="M${pos[a].x},${pos[a].y} Q${mx + px * bend},${my + py * bend} ${pos[b].x},${pos[b].y}"><title>False link ${a} → ${b}: these two are not connected</title></path>`;
    });
    Object.entries(topo.nodes).forEach(([n, info]) => {
      const p = pos[n], on = seen.has(n), host = info.kind === "host";
      const cls = `d-node${host ? " host" : ""}${on ? " seen" : ""}${info.silent ? " silent" : ""}`;
      const tip = `${n}: ${host ? "host" : "router"}${info.balance ? `, ${info.balance} load balancer` : ""}${info.silent ? ", never answers" : ""}${info.nat ? ", NAT" : ""}`;
      g += `<g><title>${esc(tip)}</title>`;
      if (info.balance) g += `<circle class="d-ring" cx="${p.x}" cy="${p.y}" r="25"/>`;
      g += host ? `<rect class="${cls}" x="${p.x - 24}" y="${p.y - 16}" width="48" height="32" rx="7"/>` : `<circle class="${cls}" cx="${p.x}" cy="${p.y}" r="20"/>`;
      g += `<text class="d-label${on ? " on" : ""}" x="${p.x}" y="${p.y}">${esc(n)}</text>`;
      const tag = info.balance ? info.balance : info.silent ? "silent" : info.nat ? "NAT" : "";
      if (tag) g += `<text class="d-tag${info.balance || info.nat ? " warn" : ""}" x="${p.x}" y="${p.y + 38}">${esc(tag)}</text>`;
      g += "</g>";
    });
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Network diagram of ${esc(topo.name)}">${g}</svg>`;
  }

  // ------------------------------------------------------------------ markdown tables
  function mdTable(md) {
    const rows = md.split("\n").filter(l => l.trim().startsWith("|")).map(l => l.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim()));
    if (rows.length < 2) return `<pre class="term">${esc(md)}</pre>`;
    const [head, , ...body] = rows;
    return `<div class="tbl"><table class="data"><thead><tr>${head.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${
      body.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  // ------------------------------------------------------------------ routing
  function register(name, fn) { S.routes[name] = fn; }
  function route() {
    S.timers.forEach(clearTimeout); S.timers.clear();
    const name = location.hash.slice(1) || "learn";
    const fn = S.routes[name] || S.routes.learn;
    const section = name.startsWith("lesson") ? "learn" : (S.routes[name] ? name : "learn");
    $$("nav.main a").forEach(a => { if (a.dataset.nav === section) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    const main = $("#main");
    main.innerHTML = "";
    fn(main);
    window.scrollTo(0, 0);
  }

  async function boot() {
    const [topologies, experiments, metrics, examples] = await Promise.all([
      getJSON("data/topologies.json").catch(() => []),
      getJSON("data/experiments.json").catch(() => []),
      getJSON("data/metrics.json").catch(() => null),
      getJSON("data/examples.json").catch(() => ({ traces: {} })),
    ]);
    S.data = { topologies: Object.fromEntries(topologies.map(t => [t.name, t])), experiments, metrics, examples };
    window.addEventListener("hashchange", route);
    route();
    connect().then(() => { if (["lab", "experiments", "evaluation", "server"].includes(location.hash.slice(1))) route(); });
  }

  return { S, $, $$, esc, LS, api, connect, renderStatus, jobPanel, drawTopology, layout, mdTable, register, route, boot, fmtTime, later };
})();

// ==================================================================== tool catalogue
const TOOLS = [
  { id: "traceroute", family: "Classic", name: "traceroute", color: "classic", desc: "The system traceroute. Changes the UDP port on every probe, so load balancers can split its probes over different paths." },
  { id: "traceroute-icmp", family: "Classic", name: "traceroute -I", color: "classic", desc: "Classic traceroute with ICMP echo probes. (The lab hashes ICMP on addresses only, so it looks better here than on real routers.)" },
  { id: "tracelab-classic", family: "Classic", name: "tracelab-classic", color: "classic", desc: "Our own Python classic traceroute, written to show the algorithm (src/tracelab/probing.py)." },
  { id: "paris-traceroute", family: "Paris", name: "paris-traceroute", color: "paris", desc: "Paris traceroute: one fixed flow for the whole trace, so all probes follow one path. Stops at the destination." },
  { id: "paris-traceroute-mda", family: "Paris", name: "paris MDA", color: "paris", desc: "Paris with the Multipath Detection Algorithm: varies the flow on purpose until it is confident it has found every branch." },
  { id: "paris-traceroute-tcp", family: "Paris", name: "paris TCP", color: "paris", desc: "Paris with TCP probes. They carry no TCP flags, so a NAT refuses to translate them (try it on “nat”)." },
  { id: "paris-traceroute-icmp", family: "Paris", name: "paris ICMP", color: "paris", desc: "Paris with ICMP probes." },
  { id: "tracelab-paris", family: "Paris", name: "tracelab-paris", color: "paris", desc: "Our own Python Paris traceroute: tags probes with the UDP checksum." },
  { id: "tracelab-mda", family: "Paris", name: "tracelab-mda", color: "paris", desc: "Our own simplified MDA (hop-level stopping rule)." },
  { id: "dublin", family: "Dublin", name: "dublin (1 flow)", color: "dublin", desc: "Dublin traceroute with one flow, the way the team runs it. Sends all 32 TTLs at once." },
  { id: "dublin-multi", family: "Dublin", name: "dublin (20 flows)", color: "dublin", desc: "Dublin with 20 flows, each a Paris path, merged: finds parallel branches at 640 probes." },
  { id: "yarrp-udp", family: "Yarrp", name: "yarrp UDP", color: "yarrp", desc: "Yarrp, UDP probes: random order over all TTLs, never waits, always sends all 32 TTLs." },
  { id: "yarrp-tcp", family: "Yarrp", name: "yarrp TCP_ACK", color: "yarrp", desc: "Yarrp with TCP_ACK probes, the paper's default. Never records the destination's reply." },
  { id: "yarrp-icmp", family: "Yarrp", name: "yarrp ICMP", color: "yarrp", desc: "Yarrp with ICMP probes." },
];
const NOTICE = {
  "line": "The control network: one path, no load balancer. Every tool should give the same answer, with no “!” lines.",
  "unequal-diamond": "Two branches of different length behind the load balancer lb. Classic traceroute stitches them together: watch for loops and red false links. Paris tools stay on one branch.",
  "diamond": "Two equal branches. Classic traceroute reports links across the branches. Paris MDA and Dublin with 20 flows find both branches correctly.",
  "wide-diamond": "Four parallel branches. A single-flow tool sees one; MDA keeps probing until it is confident it has seen all four.",
  "diamond-per-packet": "This balancer picks a random branch for every packet, so keeping the flow fixed no longer helps. Every tool can report false links here.",
  "anonymous": "Router a never answers: it shows up as “*”. Paris MDA wrongly attaches the next router to the wrong predecessor here.",
  "nat": "The source sits behind a NAT router gw, like a home network. Compare “paris TCP” (sees only gw) with “yarrp TCP_ACK” or “dublin”.",
  "nat-control": "The same network as “nat” without address translation: every tool works. Use it as the before picture for “nat”.",
  "diamond-transport": "Like diamond, but lb hashes the first 4 transport bytes as many hardware routers do: for ICMP that includes the checksum. Compare “traceroute -I”, “paris ICMP” and “yarrp ICMP”.",
};

// ==================================================================== Lab page
App.register("lab", main => {
  const { S, esc, $, $$, LS } = App;
  const topos = Object.values(S.data.topologies).filter(t => t.name !== "internet-sim");
  const st = { topo: LS.get("lab-topo") || "unequal-diamond", tool: LS.get("lab-tool") || "traceroute", queries: 1, result: null, label: "" };
  if (!S.data.topologies[st.topo]) st.topo = topos[0]?.name;
  main.innerHTML = `<div class="page">
    <div class="hero"><span class="eyebrow">Lab</span><h1>Run a traceroute through a network you can see</h1>
      <p class="lead">Pick a simulated network and a tool. The lab server runs the real tool inside the network and checks every
      link it reports against the true topology. Without a server you see a saved run.</p></div>
    <div class="bench">
      <div class="stack">
        <div class="panel"><h3>1. Network</h3><div class="picker" id="topos"></div></div>
        <div class="panel"><h3>2. Tool</h3><div id="tools"></div>
          <label class="field">Probes per hop<select id="queries"><option value="1">1 (the team's setting)</option><option value="3">3 (traceroute's default)</option></select></label>
        </div>
      </div>
      <div class="stack">
        <div class="panel">
          <div class="row" style="justify-content:space-between"><h2 id="t-title"></h2><div class="row" id="run-row"></div></div>
          <p class="note info" id="notice"></p>
          <div class="diagram" id="diagram"></div>
          <div class="legend"><span><span class="ln"></span>link the tool found (real)</span><span><span class="ln false"></span>false link (does not exist)</span>
            <span><svg width="14" height="14" style="vertical-align:-2px"><circle cx="7" cy="7" r="6" fill="var(--accent)"/></svg> answered</span>
            <span><svg width="16" height="16" style="vertical-align:-3px"><circle cx="8" cy="8" r="6.5" fill="none" stroke="var(--warn)" stroke-width="1.5"/></svg> load balancer</span></div>
          <div id="job" hidden></div>
          <div id="result"></div>
        </div>
        <div class="panel"><h3>Run it yourself</h3><p class="small muted">The same measurement from a terminal in the repository (no sudo needed):</p><pre class="term" id="cmd"></pre></div>
      </div>
    </div></div>`;

  const routers = t => Object.values(t.nodes).filter(n => n.kind === "router").length;
  function paint() {
    const t = S.data.topologies[st.topo];
    $("#topos").innerHTML = topos.map(x => `<button class="pick" aria-pressed="${x.name === st.topo}" data-topo="${x.name}"><b>${esc(x.name)}</b><span>${esc(x.description.replace(/`/g, "").split(/(?<=\.)\s+(?=[A-Z.])/)[0])}</span></button>`).join("");
    const fams = [...new Set(TOOLS.map(x => x.family))];
    $("#tools").innerHTML = fams.map(f => `<div class="toolgroup"><span class="eyebrow">${f}</span><div class="toolchips">${
      TOOLS.filter(x => x.family === f).map(x => `<button class="toolchip" aria-pressed="${x.id === st.tool}" data-tool="${x.id}">${esc(x.name)}</button>`).join("")}</div></div>`).join("")
      + `<p class="small muted" id="tooldesc" style="margin-top:8px">${esc(TOOLS.find(x => x.id === st.tool)?.desc)}</p>`;
    $("#queries").value = String(st.queries);
    $("#t-title").textContent = `${st.topo} · ${TOOLS.find(x => x.id === st.tool)?.name}`;
    $("#notice").textContent = NOTICE[st.topo] || t.description;
    $("#diagram").innerHTML = App.drawTopology(t, st.result || {});
    $("#cmd").textContent = `bin/netlab run ${st.topo} -n src -- tracelab trace -t ${st.tool} -m 32 -q ${st.queries} dst`;
    const ex = S.data.examples.traces[`${st.topo}/${st.tool}`];
    $("#run-row").innerHTML = S.server
      ? `<button class="btn primary" id="run">▶ Run on the lab server</button>`
      : `<button class="btn primary" id="run" ${ex && st.queries === 1 ? "" : "disabled"}>Show saved run</button><a class="small" href="#server">Connect a server to run live</a>`;
    $("#run").onclick = run;
    $$("[data-topo]").forEach(b => b.onclick = () => { st.topo = b.dataset.topo; LS.set("lab-topo", st.topo); st.result = null; $("#result").innerHTML = ""; $("#job").hidden = true; paint(); });
    $$("[data-tool]").forEach(b => b.onclick = () => { st.tool = b.dataset.tool; LS.set("lab-tool", st.tool); st.result = null; $("#result").innerHTML = ""; $("#job").hidden = true; paint(); });
  }
  $("#queries").onchange = e => { st.queries = +e.target.value; paint(); };

  function show(res, label) {
    const t = S.data.topologies[st.topo];
    st.result = res;
    $("#diagram").innerHTML = App.drawTopology(t, res);
    const seenRouters = res.nodes_seen.filter(n => t.nodes[n]?.kind === "router").length;
    const fl = res.false_links.length;
    const text = esc(res.text).split("\n").map(l => l.startsWith("  !") ? `<span class="bad">${l}</span>` : l).join("\n");
    $("#result").innerHTML = `<div class="stack">
      <div class="row"><span class="chip">${esc(label)}</span>
        <span class="chip">${res.probes} probes</span>
        <span class="chip">${seenRouters} of ${routers(t)} routers answered</span>
        <span class="chip ${fl ? "bad" : "good"}">${fl ? fl + " false link" + (fl > 1 ? "s" : "") : "no false links"}</span>
        ${res.loops ? `<span class="chip bad">${res.loops} loop${res.loops > 1 ? "s" : ""}</span>` : ""}
        ${res.diamonds ? `<span class="chip warn">${res.diamonds} diamond${res.diamonds > 1 ? "s" : ""}</span>` : ""}</div>
      <pre class="term">${text}</pre>
      <p class="small muted">Each line is one hop (TTL). Lines starting with “!” are the lab comparing the output with the real network.
      ${fl ? "A false link means the tool claims two routers are neighbours when they are not: its probes took different paths." : ""}</p></div>`;
  }

  function run() {
    const ex = S.data.examples.traces[`${st.topo}/${st.tool}`];
    if (!S.server) { if (ex) show(ex, `saved run, ${S.data.examples.generated}`); return; }
    $("#result").innerHTML = "";
    App.jobPanel($("#job"), { kind: "trace", topo: st.topo, tool: st.tool, queries: st.queries },
      job => { $("#job").hidden = true; show(job.result, "live run, just now"); });
  }
  paint();
});

// ==================================================================== Experiments page
const COLUMNS = `<details class="small"><summary>What the columns mean</summary><ul class="plain">
  <li><b>traces</b>: how many times the tool traced the network. <b>probes/trace</b>: packets sent per trace.</li>
  <li><b>loops %</b>: traces where one router shows up at two consecutive hops (a loop that does not exist).</li>
  <li><b>diamonds %</b>: traces where one hop shows two or more routers. For MDA this is a correct discovery.</li>
  <li><b>false-link %</b>: traces claiming a link between two routers that are not connected. 0 is perfect.</li>
  <li><b>routers/trace</b>: routers one trace saw. <b>routers (union)</b>: routers seen over all traces, of all routers.</li>
  <li><b>s/trace</b>: seconds per trace (lab timings are mostly fixed waits, not speed).</li></ul></details>`;

App.register("experiments", main => {
  const { S, esc, $, $$ } = App;
  main.innerHTML = `<div class="page">
    <div class="hero"><span class="eyebrow">Experiments</span><h1>Nine questions we asked the lab and the real network</h1>
      <p class="lead">Each experiment repeats traces many times so the numbers mean something. Saved results are from our runs;
      with a lab server connected you can run any of them again and get your own numbers.</p></div>
    ${COLUMNS}
    <div class="stack" id="exps"></div></div>`;
  const lim = id => S.health?.experiments?.[id] || { min: 3, max: 20, default: 10 };
  const minutes = { "01-loops": 0.06, "02-false-links": 0.06, "03-mda-coverage": 0.1, "04-per-packet": 0.05, "05-three-tools": 0.4, "06-nat": 0.2, "07-evaluation": 1.7, "08-icmp-balancing": 0.16 };
  $("#exps").innerHTML = S.data.experiments.map(e => {
    const l = lim(e.id), is07 = e.id === "07-evaluation";
    return `<section class="panel" id="exp-${e.id}">
      <div class="stack" style="gap:6px"><span class="eyebrow">Experiment ${e.id.slice(0, 2)}</span><h2>${esc(e.title)}</h2>
        <p><b>Question:</b> ${esc(e.question)}</p><p class="muted"><b>What we found:</b> ${esc(e.expect)}</p>
        <div class="row">${e.topologies.map(t => `<span class="chip">${esc(t)}</span>`).join("")}</div></div>
      ${e.real ? `<p class="note">Measured from a computer on a campus network, 20 ms between probes. It probes the real Internet, so it
        does not run from this website; run it yourself with <code>experiments/09-real-network/run.sh</code> (see Commands).
        Addresses of the measuring network are not shown.</p>
        <div>${e.tables.map((t, i) => `<details ${i === 0 ? "open" : ""}><summary>${esc(t.name)}</summary>${App.mdTable(t.markdown)}</details>`).join("")}</div>` :
      is07 ? `<p><a class="btn" href="#evaluation">Open the evaluation dashboard →</a></p>` : `
      <div class="row" data-run="${e.id}">
        <label class="field" style="width:150px">Traces per tool<input type="number" min="${l.min}" max="${l.max}" value="${l.default}" data-runs></label>
        <button class="btn primary" data-go ${S.server ? "" : "disabled"}>▶ Run on the lab server</button>
        <span class="small muted" data-eta></span>
        ${S.server ? "" : '<a class="small" href="#server">Connect a server to run it</a>'}</div>
      <div data-job hidden></div>
      <div data-results>${e.tables.length ? `<p class="small muted">Saved results${e.saved ? ` (${esc(e.saved)})` : ""}:</p>` +
        e.tables.map((t, i) => `<details ${i === 0 ? "open" : ""}><summary>${esc(t.name)}</summary>${App.mdTable(t.markdown)}</details>`).join("")
        : '<p class="empty">No saved results yet. Run it on a lab server.</p>'}</div>`}
    </section>`;
  }).join("");
  $$("[data-run]").forEach(row => {
    const id = row.dataset.run, sec = row.closest("section"), inp = $("[data-runs]", row);
    const eta = () => { $("[data-eta]", row).textContent = `about ${Math.max(1, Math.round(minutes[id] * +inp.value))} min`; };
    inp.oninput = eta; eta();
    $("[data-go]", row).onclick = () => {
      const l = lim(id), runs = Math.min(l.max, Math.max(l.min, Math.round(+inp.value || l.default)));
      inp.value = runs;
      App.jobPanel($("[data-job]", sec), { kind: "experiment", experiment: id, runs }, job => {
        const r = job.result;
        $("[data-results]", sec).innerHTML = `<p class="small"><span class="chip good">Your run</span> ${r.runs} traces per tool, finished ${new Date(job.finished * 1000).toLocaleTimeString()}</p>` +
          r.tables.map((t, i) => `<details ${i === 0 ? "open" : ""}><summary>${esc(t.name)}</summary>${App.mdTable(t.markdown)}</details>`).join("");
      });
    };
  });
});

// ==================================================================== Evaluation page
App.register("evaluation", main => {
  const { S, $ } = App;
  const lim = S.health?.experiments?.["07-evaluation"] || { min: 2, max: 3, default: 3 };
  main.innerHTML = `<div class="page">
    <div class="hero"><span class="eyebrow">Evaluation · experiment 07</span><h1>The team's 12 metrics, interactive</h1>
      <p class="lead">Paris, Dublin and Yarrp over 43 targets on a small simulated Internet, several runs each. Click a metric in the
      dashboard to see its chart, what it means and every run's number.</p></div>
    <div class="panel"><div class="row">
      <label class="field" style="width:150px">Runs per tool<select id="ev-runs">${Array.from({ length: lim.max - lim.min + 1 }, (_, i) => lim.min + i).map(v => `<option ${v === lim.default ? "selected" : ""}>${v}</option>`).join("")}</select></label>
      <button class="btn primary" id="ev-go" ${S.server ? "" : "disabled"}>▶ Run a new evaluation (about 5 min)</button>
      ${S.server ? "" : '<a class="small" href="#server">Connect a server to run it</a>'}
      <a class="small" id="ev-open" href="data/evaluation.html" target="_blank" rel="noopener">Open the dashboard in a new tab ↗</a></div>
      <div id="ev-job" hidden></div>
      <p class="small muted" id="ev-label">Showing our saved evaluation.</p></div>
    <iframe class="dash" id="ev-frame" src="data/evaluation.html" title="Evaluation dashboard"></iframe></div>`;
  $("#ev-go").onclick = () => App.jobPanel($("#ev-job"), { kind: "evaluate", runs: +$("#ev-runs").value }, job => {
    const url = `${S.server}/api/jobs/${job.id}/files/dashboard.html`;
    $("#ev-frame").src = url; $("#ev-open").href = url;
    $("#ev-label").innerHTML = `<span class="chip good">Your run</span> finished ${new Date(job.finished * 1000).toLocaleTimeString()}. The server keeps it for a while; save anything you need.`;
  });
});

// ==================================================================== Commands page
const COMMANDS = [
  { title: "Once, before measuring the real network", note: "In a terminal in the project folder (VS Code: Terminal › New Terminal). Asks for your password once, then lets Paris and Dublin send raw packets without sudo.",
    cmds: [["scripts/grant-raw-sockets.sh", "give Paris and Dublin raw-socket permission"]] },
  { title: "Classic traceroute", note: "-n prints addresses instead of names. Each output line is one hop; * means no answer.",
    cmds: [["traceroute -n www.google.com", "UDP probes, 3 per hop, port +1 per probe"],
           ["traceroute -n -q 1 -m 32 www.google.com", "team settings: 1 probe per hop, up to TTL 32"],
           ["traceroute -n -I www.google.com", "ICMP echo probes (what Windows tracert does)"],
           ["sudo traceroute -n -T -p 443 www.google.com", "TCP SYN probes to port 443 (needs sudo)"]] },
  { title: "Paris traceroute", note: "Never run two paris-traceroute commands at the same time on one computer: they take each other's replies.",
    cmds: [["paris-traceroute -n www.google.com", "UDP, 3 probes per hop, one fixed flow"],
           ["paris-traceroute -n -q 1 -m 32 -M 32 -w 1 www.google.com", "team settings; -M 32 = do not give up after 3 silent hops"],
           ["paris-traceroute -n -I www.google.com", "ICMP probes (tag in the checksum: see the UDP and ICMP lesson)"],
           ["paris-traceroute -n -T -p 443 www.google.com", "TCP probes (no flags; fail behind a NAT)"],
           ["paris-traceroute -n -a mda www.google.com", "MDA: find every parallel path (many probes)"]] },
  { title: "Dublin traceroute", note: "Dublin saves trace.json in the current folder. Its default is 20 flows, so always pass --npaths.",
    cmds: [["mkdir -p ~/dublin-runs && cd ~/dublin-runs", "a folder for its output"],
           ["dublin-traceroute www.google.com --npaths=1 --max-ttl=32 --delay=20", "one flow, the team's settings"],
           ["dublin-traceroute www.google.com --npaths=5 --max-ttl=32 --delay=20", "5 flows: may show parallel paths"],
           ["python3 -m json.tool trace.json | less", "read the saved result (q to quit)"]] },
  { title: "Yarrp", note: "Yarrp needs root and IP addresses, and waits 60 s after its last probe. Keep -m a power of two (8, 16, 32).",
    cmds: [["getent ahostsv4 www.google.com | awk 'NR==1 {print $1}' > /tmp/yarrp-targets.txt", "look up an IP address"],
           ["sudo .prefix/bin/yarrp -i /tmp/yarrp-targets.txt -t UDP -m 32 -r 50 -o /tmp/out.yrp", "UDP probes, TTL 1-32, 50 per second"],
           ["grep -v '^#' /tmp/out.yrp | sort -n -k6,6", "one reply per line, sorted by TTL"]] },
  { title: "Any tool through tracelab (one output format for all)", note: "Other names for -t: traceroute, paris-traceroute-icmp, paris-traceroute-tcp, dublin-multi, yarrp-udp (root), yarrp-tcp, yarrp-icmp.",
    cmds: [["bin/tracelab trace -t paris-traceroute -m 32 -q 1 www.google.com", ""],
           ["bin/tracelab trace -t dublin -m 32 www.google.com", ""],
           ["bin/tracelab trace -t traceroute-icmp -m 32 www.google.com", ""]] },
  { title: "The same tools in the lab (no sudo; nothing leaves your computer)", note: "dst is the destination inside the lab network; lines the real topology contradicts are marked with !.",
    cmds: [["bin/netlab run unequal-diamond -n src -- traceroute -n dst", "classic: watch for loops"],
           ["bin/netlab run unequal-diamond -n src -- paris-traceroute -n dst", "Paris: one clean path"],
           ["bin/netlab run unequal-diamond -n src -- tracelab trace -t yarrp-udp dst", "Yarrp, no root needed in the lab"],
           ["bin/netlab run diamond-transport -n src -- tracelab trace -t paris-traceroute-icmp dst", "the ICMP checksum problem"],
           ["bin/netlab list", "every lab network"]] },
  { title: "Experiments", note: "Experiment 09 measures the real network; its second part needs sudo because Yarrp runs only as root.",
    cmds: [["make exp-01", "one lab experiment"], ["experiments/07-evaluation/run.sh", "the 12-metric evaluation, about 5 minutes"],
           ["experiments/09-real-network/run.sh balance", "real network: UDP vs ICMP"],
           ["sudo experiments/09-real-network/run.sh evaluate", "real network: Paris, Dublin, Yarrp"]] },
];

App.register("commands", main => {
  const { esc, $$ } = App;
  main.innerHTML = `<div class="page">
    <div class="hero"><span class="eyebrow">Commands</span><h1>Run each tool yourself</h1>
      <p class="lead">One command per line, run in a terminal in the project folder after <code>make setup</code>
      (see the repository's README). Replace <code>www.google.com</code> with any host you are allowed to measure, run one
      command at a time, and keep probing slow.</p></div>
    ${COMMANDS.map(g => `<section class="panel"><h2>${esc(g.title)}</h2><p class="small muted">${esc(g.note)}</p>
      <div class="stack">${g.cmds.map(([c, d]) => `<div class="cmdrow"><pre class="term">${esc(c)}</pre><button class="btn small" data-copy>Copy</button>${d ? `<span class="small muted">${esc(d)}</span>` : ""}</div>`).join("")}</div></section>`).join("")}
  </div>`;
  $$("[data-copy]", main).forEach(b => b.onclick = () => {
    const text = b.previousElementSibling.textContent;
    const done = ok => { b.textContent = ok ? "Copied" : "Select it"; setTimeout(() => (b.textContent = "Copy"), 1500); };
    try { navigator.clipboard.writeText(text).then(() => done(true), () => done(false)); } catch { done(false); }
  });
});

// ==================================================================== Server page
App.register("server", main => {
  const { S, esc, $, LS } = App;
  const h = S.health;
  main.innerHTML = `<div class="page">
    <div class="hero"><span class="eyebrow">Lab server</span><h1>Where the runs happen</h1>
      <p class="lead">This website is plain files. To run measurements it talks to a lab server: a Linux machine with this project
      installed, running <code>bin/tracelab serve</code>. Everything runs in a simulated network on that machine.</p></div>
    <div class="grid2">
      <div class="panel"><h3>Connection</h3>
        <form id="conn" class="stack">
          <label class="field">Server address<input type="url" id="srv" placeholder="https://lab.example.org" value="${esc(S.server || LS.get("server") || "")}"></label>
          <label class="field">Access token (only if the server asks for one)<input type="password" id="tok" value="${esc(LS.get("token") || "")}" autocomplete="off"></label>
          <div class="row"><button class="btn primary" type="submit">Connect</button><button class="btn" type="button" id="forget">Forget</button><span class="small" id="conn-msg"></span></div>
        </form>
        <div id="health">${h ? `<div class="stack small">
          <div class="row"><span class="chip good">Connected</span><span class="mono">${esc(S.server)}</span></div>
          <div class="row"><span class="chip ${h.lab ? "good" : "bad"}">${h.lab ? "lab works" : "lab does not work: " + esc(h.lab_problem || "")}</span>
            ${Object.entries(h.installed || {}).map(([k, v]) => `<span class="chip ${v ? "" : "bad"}">${esc(k)} ${v ? "✓" : "missing"}</span>`).join("")}</div>
          <div>${h.busy ? "Running a job now" : "Idle"} · ${h.queued} waiting · ${h.auth ? "starting runs needs a token" : "open to everyone"}</div></div>`
          : `<p class="small muted">Not connected. The site shows saved results until you connect.</p>`}</div>
      </div>
      <div class="panel"><h3>Recent runs on this server</h3><div id="jobs" class="small muted">${S.server ? "Loading…" : "Connect to see them."}</div></div>
    </div>
    <div class="panel"><h2>Run your own lab server</h2>
      <p>Any Linux machine that can run the lab works (it needs unprivileged user namespaces, which most do). No sudo is needed.
      Full guide: <code>docs/website.md</code> in the repository.</p>
      <pre class="term">git clone --recurse-submodules -b comparison_Paris_dublin_yarp REPO-URL
cd Project-Traceroute
make setup                                   # builds Paris, Dublin, Yarrp; checks the lab
bin/tracelab serve --site web                # this site + its API on http://localhost:8080

# share it: HTTPS address for the public site (Cloudflare quick tunnel, no account needed)
bin/tracelab serve --allow-origin https://OWNER.github.io --behind-proxy &
cloudflared tunnel --url http://localhost:8080</pre>
      <h3>Why it is safe to let anyone start runs</h3>
      <ul class="plain small"><li>Runs only happen inside netlab, a simulated network on the server: no probe reaches the real Internet.</li>
        <li>Only fixed choices are accepted: the lab networks, tools and experiments listed on this site, with small run counts.</li>
        <li>One run at a time, a limited queue, at most 3 waiting runs per visitor, and a time limit on every run.</li>
        <li>Optional access token (<code>--token</code>) if you want only your team to start runs.</li></ul>
    </div></div>`;
  $("#conn").onsubmit = async e => {
    e.preventDefault();
    const url = $("#srv").value.trim().replace(/\/+$/, "");
    LS.set("token", $("#tok").value.trim() || null);
    $("#conn-msg").textContent = "Connecting…";
    if (url) LS.set("server", url);
    const ok = await App.connect(url || undefined);
    $("#conn-msg").textContent = ok ? "" : "No lab server answered at that address.";
    if (ok) App.route();
  };
  $("#forget").onclick = async () => { LS.set("server", null); LS.set("token", null); await App.connect(); App.route(); };
  if (S.server) App.api("/api/jobs").then(list => {
    $("#jobs").innerHTML = list.length ? `<div class="tbl"><table class="data"><thead><tr><th>Run</th><th>State</th><th>Started</th></tr></thead><tbody>${
      list.map(j => `<tr><td>${esc(j.spec.kind === "trace" ? `${j.spec.topo} · ${j.spec.tool}` : `${j.spec.experiment} · ${j.spec.runs} runs`)}</td><td>${esc(j.state)}${j.position ? ` (#${j.position})` : ""}</td><td>${new Date(j.created * 1000).toLocaleTimeString()}</td></tr>`).join("")}</tbody></table></div>`
      : "No runs yet.";
  }).catch(e => { $("#jobs").textContent = e.message; });
});

document.addEventListener("DOMContentLoaded", () => App.boot());
