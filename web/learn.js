/* Traceroute Lab: the Learn section. Six short lessons, each with an interactive
   model that runs in the browser (no server needed) and a quick check. */
"use strict";

(() => {
  const { esc, $, $$, LS } = App;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const done = () => { try { return JSON.parse(LS.get("lessons-done") || "[]"); } catch { return []; } };
  const markDone = id => { const d = new Set(done()); d.add(id); LS.set("lessons-done", JSON.stringify([...d])); };
  const TOOLC = { Paris: "var(--s-paris)", Dublin: "var(--s-dublin)", Yarrp: "var(--s-yarrp)", Classic: "var(--s-classic)" };

  function quiz(el, lessonId, questions) {
    const state = questions.map(() => false);
    el.innerHTML = questions.map((q, i) => `<div class="quiz" data-q="${i}"><span class="eyebrow">Check yourself${questions.length > 1 ? ` · ${i + 1} of ${questions.length}` : ""}</span>
      <b>${q.q}</b><div class="opts">${q.opts.map((o, k) => `<button class="opt" data-k="${k}">${o}</button>`).join("")}</div><p class="fb" aria-live="polite"></p></div>`).join("");
    $$("[data-q]", el).forEach(box => {
      const i = +box.dataset.q, q = questions[i];
      $$(".opt", box).forEach(b => b.onclick = () => {
        const k = +b.dataset.k, ok = k === q.answer;
        $$(".opt", box).forEach(x => x.classList.remove("right", "wrong"));
        b.classList.add(ok ? "right" : "wrong");
        $(".fb", box).innerHTML = (ok ? "<b>Right.</b> " : "<b>Not quite.</b> ") + (ok ? q.why : q.hint || q.why);
        state[i] = state[i] || ok;
        if (state.every(Boolean)) markDone(lessonId);
      });
    });
  }

  function lessonPage(main, L, idx, build) {
    const prev = LESSONS[idx - 1], next = LESSONS[idx + 1];
    main.innerHTML = `<article class="lesson">
      <div class="hero"><span class="eyebrow">Lesson ${idx + 1} of ${LESSONS.length}</span><h1>${L.title}</h1><p class="lead">${L.lead}</p></div>
      <div class="body" id="body"></div><div id="quiz" class="stack"></div>
      <nav class="pager">${prev ? `<a class="btn" href="#${prev.id}">← ${prev.short}</a>` : `<a class="btn" href="#learn">← All lessons</a>`}
        ${next ? `<a class="btn primary" href="#${next.id}">Next: ${next.short} →</a>` : `<a class="btn primary" href="#lab">Try it in the Lab →</a>`}</nav></article>`;
    build($("#body"));
    quiz($("#quiz"), L.id, L.quiz);
  }

  // ------------------------------------------------------------------ lesson 1: TTL
  function ttlWidget(el) {
    const X = [50, 185, 320, 455, 590], names = ["You", "R1", "R2", "R3", "Target"];
    el.innerHTML = `<div class="widget"><span class="eyebrow">Try it: send probes with a growing TTL</span>
      <svg viewBox="0 0 640 120" id="ttl-svg" role="img" aria-label="You, three routers and the target in a row">
        ${X.slice(0, -1).map((x, i) => `<line class="d-edge" x1="${x}" y1="50" x2="${X[i + 1]}" y2="50"/>`).join("")}
        ${X.map((x, i) => i === 0 || i === 4 ? `<rect class="d-node host" x="${x - 30}" y="34" width="60" height="32" rx="7"/>` : `<circle class="d-node" cx="${x}" cy="50" r="20"/>`).join("")}
        ${X.map((x, i) => `<text class="d-label" x="${x}" y="50">${names[i]}</text>`).join("")}
        <g id="ttl-anim"></g><text class="d-tag" x="320" y="108" id="ttl-msg">Pick a TTL below.</text></svg>
      <div class="controls">${[1, 2, 3, 4].map(t => `<button class="btn" data-ttl="${t}">Send TTL = ${t}</button>`).join("")}<button class="btn small" id="ttl-reset">Clear</button></div>
      <table class="hoptable"><thead><tr><th>TTL</th><th>Who answered</th><th>Message</th></tr></thead><tbody id="ttl-rows"><tr><td colspan="3" class="muted">Nothing sent yet.</td></tr></tbody></table></div>`;
    const anim = $("#ttl-anim"), rows = {};
    let busy = false;
    const move = (from, to, cls, ms) => new Promise(res => {
      const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      dot.setAttribute("r", "7"); dot.setAttribute("class", cls); dot.setAttribute("cy", "50"); anim.appendChild(dot);
      if (reduced) { dot.setAttribute("cx", to); setTimeout(() => { dot.remove(); res(); }, 150); return; }
      const t0 = performance.now();
      const step = now => { const k = Math.min(1, (now - t0) / ms); dot.setAttribute("cx", from + (to - from) * k); k < 1 ? requestAnimationFrame(step) : (dot.remove(), res()); };
      requestAnimationFrame(step);
    });
    const msg = t => $("#ttl-msg").textContent = t;
    $$("[data-ttl]", el).forEach(b => b.onclick = async () => {
      if (busy) return; busy = true;
      const ttl = +b.dataset.ttl, x = X[ttl];
      msg(`Probe leaves with TTL ${ttl}. Each router subtracts 1…`);
      await move(X[0], x - 12, "d-probe", 260 * ttl);
      const last = ttl === 4;
      msg(last ? "The target itself received it and answers “port unreachable”: we reached it." : `TTL hit 0 at ${names[ttl]}: it drops the probe and answers “time exceeded”.`);
      await move(x - 12, X[0], "d-reply", 260 * ttl);
      rows[ttl] = [names[ttl], last ? "port unreachable (destination reached)" : "time exceeded"];
      $("#ttl-rows").innerHTML = Object.entries(rows).sort((a, b) => a[0] - b[0]).map(([t, [n, m]]) => `<tr><td>${t}</td><td><b>${n}</b></td><td>${m}</td></tr>`).join("");
      busy = false;
    });
    $("#ttl-reset").onclick = () => { for (const k in rows) delete rows[k]; $("#ttl-rows").innerHTML = `<tr><td colspan="3" class="muted">Nothing sent yet.</td></tr>`; msg("Pick a TTL below."); };
  }

  // ------------------------------------------------------------------ lesson 2: load balancers
  function balancerWidget(el) {
    const topo = App.S.data.topologies["unequal-diamond"];
    if (!topo) { el.innerHTML = `<p class="empty">The lab networks did not load.</p>`; return; }
    const SHORT = ["lb", "a", "m", "dst"], LONG = ["lb", "b", "c", "m", "dst"];
    const adj = new Set(topo.edges.map(([a, b]) => [a, b].sort().join("|")));
    const linked = (a, b) => adj.has([a, b].sort().join("|"));
    let mode = "classic";
    const tally = { classic: null, paris: null };
    function trace() {
      const fixed = Math.random() < 0.5 ? SHORT : LONG, hops = [];
      for (let ttl = 1; ttl <= 6; ttl++) {
        const br = mode === "paris" ? fixed : (Math.random() < 0.5 ? SHORT : LONG);
        const node = br[Math.min(ttl, br.length) - 1];
        hops.push({ ttl, node, branch: br === SHORT ? "short" : "long" });
        if (node === "dst") break;
      }
      const false_links = [], true_links = [];
      let loops = 0;
      hops.slice(1).forEach((h, i) => {
        const p = hops[i].node;
        if (p === h.node) loops++;
        else (linked(p, h.node) ? true_links : false_links).push([p, h.node]);
      });
      return { hops, false_links, true_links, loops, nodes_seen: [...new Set(hops.map(h => h.node))] };
    }
    el.innerHTML = `<div class="widget"><span class="eyebrow">Try it: trace through a load balancer</span>
      <div class="controls"><div class="seg" role="group" aria-label="Algorithm"><button data-mode="classic" aria-pressed="true">Classic: new flow per probe</button><button data-mode="paris" aria-pressed="false">Paris: one flow</button></div>
        <button class="btn primary" id="lb-once">Trace once</button><button class="btn" id="lb-100">Trace 100 times</button></div>
      <div class="diagram" id="lb-diag">${App.drawTopology(topo)}</div>
      <div class="grid2"><div id="lb-hops"><p class="small muted">Press “Trace once”. Each probe is a new coin flip at lb in classic mode.</p></div><div id="lb-stats" class="stack"></div></div></div>`;
    const paint = r => {
      $("#lb-diag").innerHTML = App.drawTopology(topo, r);
      $("#lb-hops").innerHTML = `<table class="hoptable"><thead><tr><th>TTL</th><th>Answered</th><th>Probe went</th></tr></thead><tbody>${
        r.hops.map(h => `<tr><td>${h.ttl}</td><td><b>${h.node}</b></td><td>${h.branch} branch</td></tr>`).join("")}</tbody></table>
        <p class="small" style="margin-top:8px">${r.false_links.length || r.loops
          ? `<span class="chip bad">${[r.false_links.length ? `false link ${r.false_links.map(l => l.join("–")).join(", ")}` : "", r.loops ? "loop" : ""].filter(Boolean).join(" + ")}</span> The reported path mixes the two branches.`
          : `<span class="chip good">correct path</span> Every hop came from the same branch.`}</p>`;
    };
    const stats = () => {
      $("#lb-stats").innerHTML = ["classic", "paris"].filter(m => tally[m]).map(m => `<div><b class="small">${m === "classic" ? "Classic" : "Paris"}, 100 traces</b><div class="stats">
        <div class="stat" style="border-color:${m === "classic" ? TOOLC.Classic : TOOLC.Paris}"><div class="v">${tally[m].fl}%</div><div class="k">had a false link</div></div>
        <div class="stat" style="border-color:${m === "classic" ? TOOLC.Classic : TOOLC.Paris}"><div class="v">${tally[m].lp}%</div><div class="k">had a loop</div></div></div></div>`).join("")
        || `<p class="small muted">“Trace 100 times” counts how often each algorithm gets it wrong. Try both.</p>`;
    };
    $$("[data-mode]", el).forEach(b => b.onclick = () => { mode = b.dataset.mode; $$("[data-mode]", el).forEach(x => x.setAttribute("aria-pressed", x === b)); });
    $("#lb-once").onclick = () => paint(trace());
    $("#lb-100").onclick = () => { let fl = 0, lp = 0; for (let i = 0; i < 100; i++) { const r = trace(); fl += !!r.false_links.length; lp += !!r.loops; } tally[mode] = { fl, lp }; stats(); };
    stats();
  }

  // ------------------------------------------------------------------ lesson: probe bytes
  function bytesWidget(el) {
    const hex = v => "0x" + (v & 0xffff).toString(16).padStart(4, "0");
    // field values of probe i (0..3) for each tool and probe type: [label, bytes, value(i)]
    const T = {
      udp: {
        "Classic": [["Source port", 2, () => 40312], ["Dest. port", 2, i => 33434 + i], ["Length", 2, () => 40], ["Checksum", 2, i => 0x9a31 - i * 257]],
        "Paris (2006 design)": [["Source port", 2, () => 24000], ["Dest. port", 2, () => 33457], ["Length", 2, () => 10], ["Checksum", 2, i => i + 1]],
        "Paris (our build)": [["Source port", 2, () => 24000], ["Dest. port", 2, () => 33457], ["Length", 2, () => 10], ["Checksum", 2, i => i + 1]],
        "Dublin": [["Source port", 2, () => 20000], ["Dest. port", 2, () => 33434], ["Length", 2, () => 15], ["Checksum", 2, i => 0x4e21 + i]],
        "Yarrp": [["Source port", 2, () => 0x5a3c], ["Dest. port", 2, () => 53], ["Length", 2, i => 10], ["Checksum", 2, i => 812 + i * 20]],
      },
      icmp: {
        "Classic": [["Type", 1, () => 8], ["Code", 1, () => 0], ["Checksum", 2, i => 0x6b2e - i], ["Identifier", 2, () => 0x1f40], ["Sequence", 2, i => i + 1]],
        "Paris (2006 design)": [["Type", 1, () => 8], ["Code", 1, () => 0], ["Checksum", 2, () => 0x7c12], ["Identifier", 2, i => 0x83ec - i], ["Sequence", 2, i => i + 1]],
        "Paris (our build)": [["Type", 1, () => 8], ["Code", 1, () => 0], ["Checksum", 2, i => i + 1], ["Identifier", 2, () => 0x5d61], ["Sequence", 2, () => 0]],
        "Dublin": null,
        "Yarrp": [["Type", 1, () => 8], ["Code", 1, () => 0], ["Checksum", 2, () => 0x5a3c], ["Identifier", 2, i => 812 + i * 20], ["Sequence", 2, () => 0]],
      },
    };
    let proto = "udp", tool = "Classic";
    el.innerHTML = `<div class="widget"><span class="eyebrow">Try it: which bytes change from probe to probe?</span>
      <div class="controls"><div class="seg" role="group" aria-label="Probe type"><button data-p="udp" aria-pressed="true">UDP probes</button><button data-p="icmp" aria-pressed="false">ICMP probes</button></div></div>
      <div class="controls"><div class="seg" role="group" aria-label="Tool">${Object.keys(T.udp).map((t, i) => `<button data-t="${t}" aria-pressed="${i === 0}">${t}</button>`).join("")}</div></div>
      <div id="by-out"></div></div>`;
    const paint = () => {
      const f = T[proto][tool];
      if (!f) { $("#by-out").innerHTML = `<p class="note">Dublin traceroute only sends UDP probes.</p>`; return; }
      const head = `<tr><th>Probe</th>${f.map(([n, b]) => `<th style="text-align:center">${n}<br><span class="muted small">${b} byte${b > 1 ? "s" : ""}${f.slice(0, f.indexOf(f.find(x => x[0] === n))).reduce((a, x) => a + x[1], 0) < 4 ? ", hashed" : ""}</span></th>`).join("")}</tr>`;
      let hashedChanges = false;
      const rows = [0, 1, 2, 3].map(i => `<tr><td>${i + 1}</td>${f.map(([n, b, v], k) => {
        const off = f.slice(0, k).reduce((a, x) => a + x[1], 0), hashed = off < 4;
        const changed = i > 0 && v(i) !== v(i - 1);
        if (changed && hashed) hashedChanges = true;
        const bg = changed ? (hashed ? "var(--bad-soft)" : "var(--warn-soft)") : (hashed ? "var(--accent-soft)" : "transparent");
        const asHex = /Checksum|Identifier/.test(n);  // ports, lengths and sequence numbers read better in decimal
        return `<td style="text-align:center;background:${bg}" class="mono">${asHex ? hex(v(i)) : v(i)}</td>`;
      }).join("")}</tr>`).join("");
      $("#by-out").innerHTML = `<div class="tbl"><table class="data">${head}${rows}</table></div>
        <div class="legend"><span><span class="sw" style="background:var(--accent-soft)"></span> hashed, same every probe</span>
          <span><span class="sw" style="background:var(--bad-soft)"></span> hashed AND changed</span>
          <span><span class="sw" style="background:var(--warn-soft)"></span> changed, not hashed</span></div>
        <p>${hashedChanges
          ? `<span class="chip bad">can split</span> A byte the balancer hashes changes between probes, so each probe looks like a new connection and may take another path.`
          : `<span class="chip good">one path</span> The four hashed bytes are identical in every probe, so a per-flow balancer sends them all the same way.`}</p>`;
    };
    $$("[data-p]", el).forEach(b => b.onclick = () => { proto = b.dataset.p; $$("[data-p]", el).forEach(x => x.setAttribute("aria-pressed", x === b)); paint(); });
    $$("[data-t]", el).forEach(b => b.onclick = () => { tool = b.dataset.t; $$("[data-t]", el).forEach(x => x.setAttribute("aria-pressed", x === b)); paint(); });
    paint();
  }

  // ------------------------------------------------------------------ lesson 3: probing strategies
  function raceWidget(el) {
    const TARGETS = [["t1", 4], ["t2", 6], ["t3", 3], ["t4", 7], ["dead", 0], ["t5", 5], ["t6", 6]], MAXT = 8, RTT = 0.08;
    const results = {};
    let tool = "Paris", playing = false;
    function schedule(t) {
      const ev = []; // [time, row, ttl, kind]  kind: hit | dst | waste
      const kindOf = (L, ttl) => L === 0 ? (ttl <= 3 ? "hit" : "waste") : ttl < L ? "hit" : ttl === L ? "dst" : "waste";
      if (t === "Paris") {
        let now = 0;
        TARGETS.forEach(([, L], r) => {
          let silent = 0;
          for (let ttl = 1; ttl <= MAXT; ttl++) {
            const k = kindOf(L, ttl);
            ev.push([now, r, ttl, "sent"]);
            now += k === "waste" ? 1.0 : RTT;  // waits for a reply that never comes
            ev.push([now, r, ttl, k]);
            silent = k === "waste" ? silent + 1 : 0;
            if (k === "dst" || silent === 3) break;  // Paris gives up after 3 silent hops (-M 3)
          }
        });
        return { ev, end: now };
      }
      if (t === "Dublin") {
        let end = 0;
        TARGETS.forEach(([, L], r) => {
          const start = Math.floor(r / 2) * 2.0;
          for (let ttl = 1; ttl <= MAXT; ttl++) { ev.push([start + ttl * 0.005, r, ttl, "sent"]); ev.push([start + RTT + ttl * 0.005, r, ttl, kindOf(L, ttl)]); }
          end = Math.max(end, start + 2.0);
        });
        return { ev, end };
      }
      const cells = TARGETS.flatMap(([, L], r) => Array.from({ length: MAXT }, (_, i) => [r, i + 1, L]));
      for (let i = cells.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [cells[i], cells[j]] = [cells[j], cells[i]]; }
      cells.forEach(([r, ttl, L], i) => { ev.push([i * 0.02, r, ttl, "sent"]); ev.push([i * 0.02 + RTT, r, ttl, kindOf(L, ttl)]); });
      return { ev, end: cells.length * 0.02 + 2.0 };
    }
    el.innerHTML = `<div class="widget"><span class="eyebrow">Try it: three ways to probe 7 targets</span>
      <div class="controls"><div class="seg" role="group" aria-label="Tool">${["Paris", "Dublin", "Yarrp"].map(t => `<button data-tool="${t}" aria-pressed="${t === tool}">${t}</button>`).join("")}</div>
        <button class="btn primary" id="race-go">▶ Play</button><span class="small muted" id="race-clock">0.0 simulated seconds</span></div>
      <div class="pgrid" id="race-grid" style="--cols:${MAXT}"></div>
      <div class="legend"><span><span class="sw" style="background:var(--ink-3);opacity:.5"></span> probe sent, waiting</span><span><span class="sw" style="background:var(--ink-3)"></span> router answered</span>
        <span><span class="sw" style="background:var(--ink-3);box-shadow:inset 0 0 0 2px var(--panel)"></span> destination answered</span>
        <span><span class="sw" style="background:repeating-linear-gradient(45deg,var(--line-2) 0 3px,transparent 3px 6px)"></span> wasted: past the end, nobody answers</span></div>
      <div id="race-res"></div></div>`;
    const grid = () => {
      $("#race-grid").style.setProperty("--tool", TOOLC[tool]);
      $("#race-grid").innerHTML = `<div class="r hdr"><span class="lab">TTL →</span>${Array.from({ length: MAXT }, (_, i) => `<span class="c">${i + 1}</span>`).join("")}</div>` +
        TARGETS.map(([n], r) => `<div class="r"><span class="lab">${n}</span>${Array.from({ length: MAXT }, (_, i) => `<span class="c" data-c="${r}-${i + 1}"></span>`).join("")}</div>`).join("");
    };
    const table = () => {
      const rows = ["Paris", "Dublin", "Yarrp"].filter(t => results[t]);
      $("#race-res").innerHTML = rows.length ? `<div class="tbl"><table class="data"><thead><tr><th>Tool</th><th>Probes sent</th><th>Wasted probes</th><th>Time (simulated s)</th><th>Routers found per 10 probes</th></tr></thead><tbody>${
        rows.map(t => { const r = results[t]; return `<tr><td><span class="sw" style="background:${TOOLC[t]}"></span> ${t}</td><td>${r.probes}</td><td>${r.waste}</td><td>${r.time.toFixed(1)}</td><td>${(10 * r.found / r.probes).toFixed(1)}</td></tr>`; }).join("")}</tbody></table></div>`
        : `<p class="small muted">Play each tool and compare: who is fastest, who wastes the fewest probes?</p>`;
    };
    $$("[data-tool]", el).forEach(b => b.onclick = () => { if (playing) return; tool = b.dataset.tool; $$("[data-tool]", el).forEach(x => x.setAttribute("aria-pressed", x === b)); grid(); });
    $("#race-go").onclick = () => {
      if (playing) return; playing = true; grid();
      const { ev, end } = schedule(tool);
      ev.sort((a, b) => a[0] - b[0]);
      const realMs = reduced ? 1 : 4200, t0 = performance.now();
      let i = 0;
      const step = now => {
        const sim = Math.min(end, (now - t0) / realMs * end);
        for (; i < ev.length && ev[i][0] <= sim; i++) {
          const [, r, ttl, k] = ev[i], c = $(`[data-c="${r}-${ttl}"]`);
          if (c) c.className = "c " + k;
        }
        $("#race-clock").textContent = `${sim.toFixed(1)} simulated seconds`;
        if (sim < end) requestAnimationFrame(step);
        else {
          const sent = ev.filter(e => e[3] !== "sent");
          results[tool] = { probes: sent.length, waste: sent.filter(e => e[3] === "waste").length, time: end, found: sent.filter(e => e[3] === "hit").length };
          playing = false; table();
        }
      };
      requestAnimationFrame(step);
    };
    grid(); table();
  }

  // ------------------------------------------------------------------ lesson 4: NAT
  function natWidget(el) {
    const PROBES = {
      "Paris, TCP probes": { ok: false, ct: "invalid", why: "Its TCP probes carry no flags at all (not SYN, not ACK). Linux connection tracking cannot place such a packet in any connection and marks it invalid, so the NAT does not translate it." },
      "Paris, UDP probes": { ok: true, ct: "new", why: "An ordinary UDP packet starts a new tracked connection, so the NAT translates it." },
      "Dublin, UDP probes": { ok: true, ct: "new", why: "Ordinary UDP: translated. Dublin also matches replies by the IP ID, which a NAT leaves alone, and compares the copy of the probe quoted in each reply with what it sent: if the addresses or ports changed, a NAT is there. (A Linux NAT repairs that copy, so Dublin cannot see it; most home routers do not.)" },
      "Yarrp, TCP_ACK probes": { ok: true, ct: "new", why: "A TCP packet with the ACK flag is accepted as a new tracked connection, so it is translated." },
    };
    el.innerHTML = `<div class="widget"><span class="eyebrow">Try it: send a probe through a NAT</span>
      <div class="controls"><div class="seg" role="group" aria-label="Probe">${Object.keys(PROBES).map((p, i) => `<button data-p="${esc(p)}" aria-pressed="${i === 0}">${esc(p)}</button>`).join("")}</div></div>
      <div id="nat-steps"></div></div>`;
    const show = name => {
      const p = PROBES[name];
      const step = (ok, title, text) => `<li><span class="chip ${ok ? "good" : "bad"}">${ok ? "✓" : "✗"}</span> <b>${title}</b><br><span class="small muted">${text}</span></li>`;
      $("#nat-steps").innerHTML = `<ol class="plain" style="list-style:none;padding:0;display:grid;gap:12px">
        ${step(true, "Probe leaves your computer", "From your private address 10.0.1.x, which the rest of the network has no route to.")}
        ${step(p.ok, `At the NAT router: connection tracking says “${p.ct}”`, p.why)}
        ${step(p.ok, p.ok ? "Leaves with the router's public address" : "Leaves still carrying the private address", p.ok ? "Routers further on can reply to it." : "Routers further on see a source address they cannot reach.")}
        ${step(p.ok, p.ok ? "Replies come back and are translated back to you" : "Replies are lost", p.ok ? "You see every router: 4 of 4 in the lab." : "You only ever hear from the NAT router itself: 1 of 4 routers in the lab.")}</ol>`;
    };
    $$("[data-p]", el).forEach(b => b.onclick = () => { $$("[data-p]", el).forEach(x => x.setAttribute("aria-pressed", x === b)); show(b.dataset.p); });
    show(Object.keys(PROBES)[0]);
  }

  // ------------------------------------------------------------------ lesson 5: metrics
  function metricsWidget(el) {
    const m = App.S.data.metrics;
    if (!m) { el.innerHTML = `<p class="empty">The saved evaluation did not load.</p>`; return; }
    const tools = ["paris", "dublin", "yarrp"], name = { paris: "Paris", dublin: "Dublin", yarrp: "Yarrp" };
    const mean = (t, k) => m[t].runs.reduce((s, r) => s + r[k], 0) / m[t].runs.length;
    const rep = (t, k) => { const v = m[t].repeat[k]; return Array.isArray(v) ? v.reduce((a, b) => a + b, 0) / v.length : v; };
    const card = (title, q, rows) => `<div class="panel"><span class="eyebrow">${title}</span><b>${q}</b>${rows.map(([label, get, dec, unit]) => {
      const vals = tools.map(get), hi = Math.max(...vals, 1e-9);
      return `<div class="small"><div class="muted">${label}</div>${tools.map((t, i) => `<div style="display:grid;grid-template-columns:56px 1fr 70px;gap:8px;align-items:center">
        <span>${name[t]}</span><span style="height:8px;border-radius:2px;background:${TOOLC[name[t]]};width:${Math.max(2, 100 * vals[i] / hi)}%"></span><span class="mono">${vals[i].toFixed(dec)}${unit}</span></div>`).join("")}</div>`;
    }).join("")}</div>`;
    el.innerHTML = `<div class="grid2">
      ${card("1 · Topology discovery", "How much of the network did it find?", [["Unique interfaces", t => mean(t, "interfaces"), 0, ""], ["Unique edges", t => mean(t, "edges"), 1, ""]])}
      ${card("2 · Efficiency and performance", "What did it cost, in time and packets?", [["Runtime", t => mean(t, "runtime_s"), 1, " s"], ["Probes sent", t => mean(t, "probes"), 0, ""], ["Interfaces per 1,000 probes", t => mean(t, "ifaces_per_1k_probes"), 1, ""]])}
      ${card("3 · Coverage and path depth", "Did every target answer, and how deep did it see?", [["Targets with a reply", t => mean(t, "coverage_pct"), 0, "%"], ["Deepest answering TTL (mean)", t => mean(t, "max_ttl_mean"), 2, ""]])}
      ${card("4 · Repeatability", "Run it again: same answer?", [["Edge overlap between runs (Jaccard)", t => rep(t, "jaccard_edges"), 3, ""], ["Targets with an identical path", t => rep(t, "path_identical_pct"), 1, "%"]])}
    </div><p><a class="btn" href="#evaluation">Explore all 12 metrics in the dashboard →</a></p>`;
  }

  // ------------------------------------------------------------------ lessons
  const LESSONS = [
    { id: "lesson-1", short: "Hops and TTL", title: "How traceroute finds the routers on a path",
      lead: "Every packet carries a hop counter. Traceroute uses it to make each router on the way identify itself.",
      text: `<p>The Internet is a mesh of <b>routers</b> that pass packets along, usually 10 to 20 of them between you and a website.
        Every packet carries a small counter called the <b>TTL</b> (time to live). Each router subtracts 1, and a router that brings it
        to 0 drops the packet and sends back an ICMP <b>“time exceeded”</b> message, from its own address.</p>
        <p>Traceroute sends packets on purpose with TTL 1, then 2, then 3. Each one dies one router further away, and that router reports
        in. Each packet is a <b>probe</b>; each position on the path is a <b>hop</b>.</p>`,
      widget: ttlWidget,
      after: `<p>Words for later: an <b>interface</b> is one router port with its own address (traceroute sees interfaces, not whole routers).
        An <b>edge</b> is two routers that answered at consecutive TTLs, so we assume they are connected. A <b>star (*)</b> is a hop where
        nobody answered.</p>`,
      quiz: [{ q: "A probe is sent with TTL 3. Who answers it?", opts: ["The first router", "The third router on the path", "The target", "Nobody"], answer: 1,
        why: "Three routers each subtract 1; the third one brings it to 0 and reports “time exceeded”.", hint: "Count: each router on the way subtracts 1 from the TTL." }] },
    { id: "lesson-2", short: "Load balancers", title: "Load balancers make traceroute invent links",
      lead: "Routers often split traffic over several paths. If the probes of one traceroute take different paths, the result is a route that does not exist.",
      text: `<p>A <b>load balancer</b> is a router with two or more equally good ways forward. To keep each connection's packets together,
        it picks the path from a hash of a few header fields: addresses, protocol and ports. Those fields are the <b>flow identifier</b>.
        Same flow identifier, same path.</p>
        <p><b>Classic traceroute</b> tells its probes apart by giving each one a different port, which changes the flow identifier, so
        consecutive probes can take different branches. <b>Paris traceroute</b> keeps the flow identifier fixed and hides its probe tag in
        the UDP checksum instead, so every probe takes the same branch.</p>`,
      widget: balancerWidget,
      after: `<p>The mistakes have names. A <b>loop</b> is the same router at two consecutive hops (here <code>m</code>, reached once via the
        short branch and once via the long one). A <b>false link</b> joins two routers that are not connected (like <code>a</code> and
        <code>c</code>). In the lab's experiment 01, classic traceroute made one of these in 98% of traces; Paris in 0%. Run it yourself
        in the <a href="#lab">Lab</a> on <code>unequal-diamond</code>.</p>`,
      quiz: [{ q: "Why does Paris traceroute avoid false links on this network?", opts: ["It sends more probes per hop", "It keeps the flow identifier the same for every probe", "It waits longer for replies", "It uses ICMP instead of UDP"], answer: 1,
        why: "Same flow identifier means the load balancer sends every probe down the same branch.", hint: "What does the load balancer look at to choose a branch?" },
      { q: "Which problem can no traceroute fix by keeping the flow fixed?", opts: ["Per-flow load balancing", "Per-packet load balancing, where each packet goes a random way", "Routers that answer slowly"], answer: 1,
        why: "A per-packet balancer ignores the flow identifier, so even Paris gets mixed paths (experiment 04: about half its traces)." }] },
    { id: "lesson-probes", short: "UDP and ICMP", title: "UDP, ICMP and the bytes routers hash",
      lead: "Is load balancing only a UDP problem? No. It depends on which bytes a router looks at, and which of them a traceroute changes.",
      text: `<p>A probe is an ordinary packet of one of three kinds. <b>UDP</b> is the simple protocol programs use for DNS, calls and games;
        its header starts with a <b>source port</b> and a <b>destination port</b>, which say which program a packet is for. <b>ICMP</b> is the
        Internet's own system of error and test messages and has <b>no ports</b>: it starts with a type, a code and a <b>checksum</b>, and a
        ping (echo request) adds an <b>identifier</b> and a <b>sequence number</b>. <b>TCP</b> carries web pages and has ports like UDP.
        Whatever the probe, the replies traceroute reads are always ICMP.</p>
        <p>Many load balancers pick a path from a hash of the addresses plus the <b>first four bytes</b> after the IP header. For UDP and TCP
        those are the two ports. For ICMP they are the type, the code and the checksum. If any of those bytes changes between probes, the
        probes can take different paths.</p>`,
      widget: bytesWidget,
      after: `<p>The original Paris traceroute (2006) protected all three probe types: for ICMP it changed the sequence number and the
        identifier together so the checksum stayed the same. The libparistraceroute build our team uses stores its probe number in the
        checksum instead, so its ICMP mode changes a hashed byte on every probe. In the lab's <code>diamond-transport</code> network,
        which hashes like many hardware routers, that gave a false link in every Paris ICMP trace, and none for Yarrp ICMP
        (experiment 08). Routers differ: Linux ignores the ICMP checksum, and the campus routers we measured did not split ICMP at all.</p>`,
      quiz: [{ q: "Is hashing what makes load balancing a problem for traceroute?", opts: ["Yes: any hashing breaks traceroute", "Partly: the problem is a probe that changes a hashed field, so each probe looks like a new connection", "No: only per-packet balancing matters"], answer: 1,
        why: "Hashing keeps one connection on one path, which is what lets Paris work at all. The trouble is a traceroute that changes a hashed field between probes." },
      { q: "Does Paris traceroute fix only UDP?", opts: ["Yes, by design", "Not by design: the original fixed UDP, TCP and ICMP. Our build's ICMP mode breaks the fix, so use Paris in UDP mode", "It fixes only ICMP"], answer: 1,
        why: "The 2006 design kept the ICMP checksum constant. Our libparistraceroute build puts its tag in that checksum." },
      { q: "Doesn't ICMP's identifier act like a port and keep the flow?", opts: ["Yes, routers hash the identifier", "No: the identifier is at bytes 4-5, outside the four bytes most balancers hash; the checksum at bytes 2-3 changes with every sequence number", "ICMP has ports"], answer: 1,
        why: "The identifier plays a port's role for the sending computer, but balancers look at type, code and checksum." }] },
    { id: "lesson-3", short: "Three strategies", title: "Paris, Dublin and Yarrp: three ways to probe",
      lead: "All three keep the flow fixed, so all three draw correct paths. What differs is the order they send probes in, and when they stop.",
      text: `<ul class="plain">
        <li><b style="color:var(--s-paris)">Paris</b> traces one target at a time, hop by hop, and <b>stops when the destination answers</b>.
          Cheap in probes, but it waits for every reply, and by default it gives up after three silent hops in a row.</li>
        <li><b style="color:var(--s-dublin)">Dublin</b> sends all TTLs of a target at once, then waits a fixed time. The team runs two targets in parallel.</li>
        <li><b style="color:var(--s-yarrp)">Yarrp</b> (the paper we replicate) shuffles every (target, TTL) pair and fires them in random order
          without ever waiting. It keeps no state: everything it needs is encoded in the probe and comes back inside the reply. Built for
          millions of targets.</li></ul>`,
      widget: raceWidget,
      after: `<p>This is the trade-off the evaluation measures: Paris spends the fewest probes per router found; Yarrp finishes first; Dublin
        and Yarrp send probes past the end of every path because they never stop early. The “dead” row is a target that stops answering
        after hop 3: Paris waits a second on each silent hop and gives up after three. On the real network this rule cost Paris about a
        third of the routers, because some paths have three silent hops in the middle and answer again further on (experiment 09).</p>`,
      quiz: [{ q: "Why do Dublin and Yarrp send more probes than Paris?", opts: ["They send several probes per hop", "They send every TTL up to the maximum, even after the destination answered", "They retry every lost probe"], answer: 1,
        why: "With max TTL 32, they send 32 probes per target however short the path is. Paris stops at the destination." },
      { q: "What makes Yarrp fast?", opts: ["It probes fewer routers", "It never waits for a reply before sending the next probe, and spreads probes over all targets", "It uses a faster protocol"], answer: 1,
        why: "Random order across all targets means no router is hit twice in a row, so Yarrp can send at full speed without waiting." }] },
    { id: "lesson-4", short: "NAT", title: "Measuring from behind a NAT",
      lead: "A home router or WSL2 rewrites your packets' address. Some probes survive that, and one important one does not.",
      text: `<p>Your laptop has a private address (like 192.168.x.x) that the Internet cannot reach. A <b>NAT</b> router swaps it for its own
        public address on the way out and swaps it back on replies. It decides how to handle each packet with <b>connection tracking</b>:
        which connection does this packet belong to?</p>
        <p>This explained a real puzzle in our project: from the team's laptop, Paris recorded about 1 router per target. Experiment 06
        reproduced it in the lab and found the cause.</p>`,
      widget: natWidget,
      after: `<p>So Paris results from behind a NAT are not valid for the comparison. The real-network runs need a machine with a public
        IP address. Try it in the <a href="#lab">Lab</a>: network <code>nat</code>, tool <code>paris TCP</code>, then <code>yarrp TCP_ACK</code>.</p>`,
      quiz: [{ q: "Why do Paris's TCP probes get lost behind a NAT?", opts: ["The NAT blocks all TCP", "They carry no TCP flags, so connection tracking marks them invalid and does not translate them", "They are too large"], answer: 1,
        why: "Untranslated, they leave with a private address that no router outside can reply to." }] },
    { id: "lesson-5", short: "The 12 metrics", title: "How we judge a topology tool",
      lead: "Twelve numbers in four groups. Each answers one question you would ask before choosing a tool.",
      text: `<p>The evaluation runs each tool three times over 43 targets on <code>internet-sim</code>, a small simulated Internet with
        per-flow and per-packet load balancers, a silent router, dead and unroutable targets. These are our saved results:</p>`,
      widget: metricsWidget,
      after: `<p>Reading them together: all three find the same map (22 interfaces). Paris needs about 3.7× fewer probes because it stops at
        each destination. Yarrp is fastest here, partly because the lab build waits only 2 s at the end (stock Yarrp waits 60 s). Paths
        change between runs for about 1 target in 10, almost all behind the per-packet balancer: the network changing, not the tools.</p>`,
      quiz: [{ q: "Paris found 22 interfaces with 370 probes; Yarrp found 22 with 1,376. Which metric shows the difference best?", opts: ["Unique interfaces discovered", "Interface discovery efficiency (interfaces per 1,000 probes)", "Target coverage"], answer: 1,
        why: "Same discovery, very different cost: 59.5 vs 16.0 interfaces per 1,000 probes." },
      { q: "Jaccard similarity of 1.0 between two runs means…", opts: ["the runs took the same time", "both runs found exactly the same set", "no false links"], answer: 1,
        why: "Jaccard = shared ÷ total distinct. 1.0 means nothing was found in one run but not the other." }] },
  ];

  App.register("learn", main => {
    const d = new Set(done());
    main.innerHTML = `<div class="page">
      <div class="hero"><span class="eyebrow">Learn</span><h1>How do you map the Internet with nothing but timed-out packets?</h1>
        <p class="lead">Six short lessons on traceroute and the three tools our project compares: Paris, Dublin and Yarrp. Each has
        something to click and a quick check at the end. No networking background needed.</p>
        <div class="row"><a class="btn primary" href="#${LESSONS.find(l => !d.has(l.id))?.id || "lesson-1"}">${d.size ? "Continue" : "Start lesson 1"} →</a>
          <span class="small muted">${d.size} of ${LESSONS.length} lessons done</span></div></div>
      <div class="lessons">${LESSONS.map((l, i) => `<a class="lesson-card" href="#${l.id}"><span class="n"><span>Lesson ${i + 1}</span>${d.has(l.id) ? '<span class="done">✓ done</span>' : ""}</span><b>${l.title}</b><span class="d">${l.lead}</span></a>`).join("")}</div>
      <div class="grid3">
        <a class="lesson-card" href="#lab"><span class="n">Then</span><b>Lab</b><span class="d">Run the real tools on 8 simulated networks and see their mistakes drawn on the map.</span></a>
        <a class="lesson-card" href="#experiments"><span class="n">Then</span><b>Experiments</b><span class="d">The seven questions we asked, with our numbers. Re-run them on a lab server.</span></a>
        <a class="lesson-card" href="data/Project-Guide.pdf" target="_blank" rel="noopener"><span class="n">Read</span><b>The project guide (PDF)</b><span class="d">Everything in one document: architecture, experiments, metrics, how to run it.</span></a>
      </div></div>`;
  });
  LESSONS.forEach((L, i) => App.register(L.id, main => lessonPage(main, L, i, body => {
    body.innerHTML = L.text + `<div id="w"></div>` + L.after;
    L.widget($("#w", body));
  })));
})();
