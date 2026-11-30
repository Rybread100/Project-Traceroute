"""Interactive HTML dashboard for the evaluation framework (experiment 07).

``page(data)`` returns one self-contained HTML file: a button per metric (the
team's 12, plus lab accuracy), a chart and a plain-language explanation for the
selected one, per-run numbers, and a "how to run" guide. ``data`` comes from
``evaluate.dashboard_data``. No libraries; charts are drawn as SVG in the page.
``fragment(data)`` is the same page without the <html>/<head>/<body> skeleton.
"""

from __future__ import annotations

import json

HEAD = r"""<title>Traceroute Evaluation</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&family=Space+Grotesk:wght@500;600&display=swap">
<style>
/* Layout: an instrument panel. Metric buttons on the left (grouped by the 4 categories),
   the selected metric's chart and explanation on the right; a run guide below. */
:root {
  --bg: #f6f7f5; --panel: #ffffff; --ink: #14161a; --ink-2: #4c525c; --ink-3: #79808b;
  --line: #e1e4e3; --line-2: #cdd2d2; --accent: #2b4f81; --accent-soft: #e3ebf5;
  --good: #1d7a52; --good-soft: #def2e7; --code-bg: #eef0ee;
  --s-paris: #2a78d6; --s-dublin: #eb6834; --s-yarrp: #1baf7a;
  --f-display: "Space Grotesk", "IBM Plex Sans", system-ui, sans-serif;
  --f-body: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --f-mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #121417; --panel: #1a1d21; --ink: #eceef0; --ink-2: #b3b8bf; --ink-3: #868c95;
  --line: #2a2e34; --line-2: #3a3f46; --accent: #8db4ea; --accent-soft: #1f2c3e;
  --good: #5fcf9a; --good-soft: #17302a; --code-bg: #20242a;
  --s-paris: #3987e5; --s-dublin: #d95926; --s-yarrp: #199e70; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #121417; --panel: #1a1d21; --ink: #eceef0; --ink-2: #b3b8bf; --ink-3: #868c95;
  --line: #2a2e34; --line-2: #3a3f46; --accent: #8db4ea; --accent-soft: #1f2c3e;
  --good: #5fcf9a; --good-soft: #17302a; --code-bg: #20242a;
  --s-paris: #3987e5; --s-dublin: #d95926; --s-yarrp: #199e70; color-scheme: dark }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.55 var(--f-body); }
.wrap { max-width: 1180px; margin: 0 auto; padding-block: 28px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
h1, h2, h3 { font-family: var(--f-display); text-wrap: balance; margin: 0; letter-spacing: -0.01em; }
h1 { font-size: 30px; font-weight: 600; }
h2 { font-size: 21px; font-weight: 600; }
h3 { font-size: 15px; font-weight: 600; }
p { margin: 0; }
code, .mono { font-family: var(--f-mono); font-size: 0.9em; }
a { color: var(--accent); }
.eyebrow { font: 500 11px/1 var(--f-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-3); }
header { display: grid; gap: 10px; margin-bottom: 22px; }
.facts { display: flex; flex-wrap: wrap; gap: 6px; }
.fact { font: 12px/1 var(--f-mono); padding: 6px 8px; border: 1px solid var(--line-2); border-radius: 4px; color: var(--ink-2); background: var(--panel); }
nav.jump { display: flex; gap: 14px; flex-wrap: wrap; font-size: 14px; }
.tools { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px; margin-bottom: 26px; }
.tool { display: grid; grid-template-columns: 12px 1fr; gap: 4px 10px; padding: 12px 14px; background: var(--panel);
  border: 1px solid var(--line); border-radius: 6px; min-width: 0; }
.tool .sw { width: 12px; height: 12px; border-radius: 3px; margin-top: 4px; }
.tool b { font-family: var(--f-display); font-weight: 600; }
.tool p { grid-column: 2; color: var(--ink-2); font-size: 13px; }
.explorer { display: grid; grid-template-columns: 330px minmax(0, 1fr); gap: 20px; align-items: start; }
.metrics { display: grid; gap: 16px; }
.cat { display: grid; gap: 6px; }
.cat .eyebrow { padding-left: 2px; }
.mbtn { all: unset; box-sizing: border-box; cursor: pointer; display: grid; grid-template-columns: 26px minmax(0, 1fr) 64px;
  gap: 2px 8px; align-items: center; padding: 8px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); }
.mbtn:hover { border-color: var(--line-2); }
.mbtn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.mbtn[aria-pressed="true"] { border-color: var(--accent); background: var(--accent-soft); }
.mbtn .n { font: 500 12px/1 var(--f-mono); color: var(--ink-3); text-align: right; }
.mbtn .t { font-size: 14px; font-weight: 500; line-height: 1.25; }
.mbtn .w { grid-column: 2; font-size: 12px; color: var(--ink-3); }
.mbtn svg { grid-row: 1 / span 2; grid-column: 3; width: 64px; height: 26px; }
.detail { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 22px; display: grid; gap: 20px; min-width: 0; }
.dhead { display: grid; gap: 6px; }
.dir { display: inline-block; font: 500 11px/1 var(--f-mono); padding: 5px 7px; border-radius: 4px; background: var(--code-bg); color: var(--ink-2); }
.big { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.bigv { border-top: 3px solid; padding-top: 8px; display: grid; gap: 2px; }
.bigv .lab { font-size: 13px; color: var(--ink-2); display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.bigv .v { font: 500 26px/1.1 var(--f-mono); font-variant-numeric: tabular-nums; }
.bigv .sd { font: 12px var(--f-mono); color: var(--ink-3); }
.best { font: 500 10px/1 var(--f-mono); letter-spacing: 0.06em; text-transform: uppercase; padding: 3px 5px; border-radius: 3px; background: var(--good-soft); color: var(--good); }
.chart { display: grid; gap: 6px; min-width: 0; }
.chart svg { width: 100%; height: auto; display: block; }
.chart .cap { font-size: 13px; color: var(--ink-2); }
.legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 13px; color: var(--ink-2); }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; vertical-align: -1px; }
.explain { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 18px; }
.explain section { display: grid; gap: 6px; align-content: start; min-width: 0; }
.explain p { color: var(--ink-2); font-size: 14px; max-width: 65ch; }
.formula { font: 13px/1.5 var(--f-mono); background: var(--code-bg); border-radius: 4px; padding: 8px 10px; overflow-x: auto; }
.tbl { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { text-align: right; padding: 6px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; }
th:first-child, td:first-child { text-align: left; }
th { font-weight: 500; color: var(--ink-3); font-size: 12px; }
td.path { text-align: left; font-family: var(--f-mono); font-size: 12px; white-space: normal; min-width: 220px; }
.path del { color: var(--ink-3); }
.path ins { text-decoration: none; color: var(--ink); background: var(--accent-soft); padding: 0 2px; border-radius: 2px; }
.note { font-size: 13px; color: var(--ink-2); border-left: 3px solid var(--line-2); padding-left: 10px; max-width: 75ch; }
.sw-inline { display: inline-block; width: 9px; height: 9px; border-radius: 2px; }
/* chart text and lines */
.ax { stroke: var(--line-2); } .gr { stroke: var(--line); } .tk { fill: var(--ink-3); font: 11px var(--f-mono); }
.lb { fill: var(--ink-2); font: 12px var(--f-body); } .vl { fill: var(--ink); font: 500 12px var(--f-mono); }
.dot { fill: var(--panel); stroke: var(--ink); stroke-width: 1.5; }
/* run guide */
#run { margin-top: 48px; display: grid; gap: 18px; }
.flow { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; }
.stage { background: var(--panel); border: 1px solid var(--line); border-radius: 6px; padding: 14px; display: grid; gap: 8px; align-content: start; min-width: 0; }
.stage .k { font: 500 12px var(--f-mono); color: var(--ink-3); }
.stage p { font-size: 14px; color: var(--ink-2); }
.sbtn { justify-self: start; font: 12px/1 var(--f-body); color: #fff; background: #2f6fb3; padding: 5px 8px; border-radius: 3px; }
.cmd { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: start; gap: 8px; background: var(--code-bg); border-radius: 4px; padding: 8px 8px 8px 10px; }
.cmd pre { margin: 0; font: 12.5px/1.5 var(--f-mono); overflow-x: auto; white-space: pre; }
.copy { all: unset; cursor: pointer; font: 500 11px/1 var(--f-mono); padding: 5px 7px; border-radius: 3px; border: 1px solid var(--line-2); color: var(--ink-2); background: var(--panel); }
.copy:focus-visible { outline: 2px solid var(--accent); }
.guide { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
.guide section { background: var(--panel); border: 1px solid var(--line); border-radius: 6px; padding: 16px; display: grid; gap: 10px; align-content: start; min-width: 0; }
.guide p, .guide li { font-size: 14px; color: var(--ink-2); }
.guide ol, .guide ul { margin: 0; padding-left: 20px; display: grid; gap: 6px; }
footer { margin-top: 40px; font-size: 12px; color: var(--ink-3); }
@media (max-width: 860px) {
  .explorer { grid-template-columns: minmax(0, 1fr); }
  .metrics { grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
  .detail { padding: 16px; }
}
@media (prefers-reduced-motion: no-preference) { .mbtn { transition: border-color .12s, background .12s; } }
</style>
"""

BODY = r"""<div class="wrap">
<header>
  <span class="eyebrow">Experiment 07 · evaluation framework</span>
  <h1>Paris vs Dublin vs Yarrp</h1>
  <div class="facts" id="facts"></div>
  <nav class="jump"><a href="#m1">Metrics</a><a href="#run">How to run the tests</a></nav>
</header>

<div class="tools" id="tools"></div>

<div class="explorer">
  <div class="metrics" id="metrics" role="group" aria-label="Metrics"></div>
  <article class="detail" id="detail" aria-live="polite"></article>
</div>

<section id="run">
  <div class="dhead"><span class="eyebrow">How to run the tests</span>
    <h2>Three buttons, from targets to this page</h2></div>
  <p class="note">The buttons are in the VS Code status bar, at the bottom left of the window. If you don't see them, install
    the extension <b>VsCode Action Buttons</b> (seunlanlege.action-buttons) or use <b>Terminal › Run Task…</b>, which lists the same tasks.</p>
  <div class="flow" id="flow"></div>
  <div class="guide" id="guide"></div>
</section>
<footer id="foot"></footer>
</div>

<script type="application/json" id="data">__DASHBOARD_DATA__</script>
<script>
(() => {
const D = JSON.parse(document.getElementById('data').textContent);
const TOOLS = D.meta.tools;
const NAME = t => D.tools[t].name;
const COLOR = t => `var(--s-${t})`;
const T = D.meta.targets, TTL = D.meta.max_ttl, LAB = !!D.meta.topology;
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const mean = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0;
const sd = a => { if (a.length < 2) return 0; const m = mean(a); return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1)); };
const fmt = (v, d = 1) => Number(v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
const spread = (a, d) => fmt(sd(a), d) !== fmt(0, d);  // shown only when it does not round to 0
const runs = (t, key) => D.tools[t].runs.map(r => r[key]);
const nRuns = D.tools[TOOLS[0]].runs.length;

// ---------------------------------------------------------------- metric definitions
const CATS = ['Topology discovery', 'Efficiency and performance', 'Coverage and path depth', 'Repeatability and stability'];
const perRun = key => t => runs(t, key);
const M = [
 {id: 'm1', n: 1, cat: 0, title: 'Unique interfaces discovered', unit: 'interfaces', better: 'higher', dec: 0, get: perRun('interfaces'),
  what: 'How many different router addresses answered. Every router interface that sends back an ICMP "time exceeded" message counts once, however many target paths it sits on.',
  how: 'interfaces = | { reply source address } − { the targets themselves } |',
  read: () => `Union of all ${nRuns} runs: ` + TOOLS.map(t => `${NAME(t)} ${D.tools[t].union_ifaces}`).join(', ') + '. More interfaces means a more complete map. In a small lab every tool can find every router, so equal numbers are expected here; on the real Internet the differences show up.'},
 {id: 'm2', n: 2, cat: 0, title: 'Unique edges discovered', unit: 'edges', better: 'higher', dec: 0, get: perRun('edges'),
  what: 'Links between routers. When router A answers at TTL k and router B at TTL k+1 on the same target\'s path, we infer a link A→B. A hop with no reply (*) breaks the chain, so no edge is counted across it.',
  how: 'edges = | { (hop[k], hop[k+1]) : both answered, k = 1…max TTL } |',
  read: () => `Union of all runs: ` + TOOLS.map(t => `${NAME(t)} ${D.tools[t].union_edges}`).join(', ') + '. More is not automatically better: a false link (two routers that are not really connected) also counts. ' + (D.meta.truth ? 'The lab knows the real links: see the Accuracy button.' : '')},
 {id: 'm3', n: 3, cat: 0, title: 'Interface discovery rate', unit: 'interfaces per second', better: 'higher', dec: 2, get: perRun('iface_rate'), curve: 'i',
  what: 'How fast the map fills in: new interfaces found per second of running time.',
  how: 'rate = unique interfaces ÷ wall-clock runtime',
  read: () => 'Because the interface counts are close, this mostly mirrors runtime (metric 5). The curve shows when each interface was first seen: a steep early rise means the tool finds most of the topology quickly. Paris prints no per-reply times, so its discoveries are stamped when each target\'s trace finished, which makes its curve a little late.'},
 {id: 'm4', n: 4, cat: 0, title: 'Edge discovery rate', unit: 'edges per second', better: 'higher', dec: 2, get: perRun('edge_rate'), curve: 'e',
  what: 'New links found per second of running time.',
  how: 'rate = unique edges ÷ wall-clock runtime',
  read: () => 'Same idea as metric 3, for links. Yarrp probes all targets at once in random order, so it collects edges for every target at the same time instead of one path after another.'},
 {id: 'm5', n: 5, cat: 1, title: 'Wall-clock runtime', unit: 'seconds', better: 'lower', dec: 1, get: perRun('runtime_s'),
  what: 'Total time from starting the tool to the tool finishing, for the whole target list, including every wait.',
  how: 'runtime = time finished − time started (seconds, one run of one tool)',
  read: () => 'Paris traces one target at a time and waits up to 1 s for each missing reply. Dublin runs 2 targets in parallel. Yarrp sends everything in one randomized sweep.' + (LAB ? ' In the lab Yarrp is yarrp-lab, which waits 2 s after its last probe; stock Yarrp waits 60 s, which would dominate a target list this small.' : ' Stock Yarrp always waits 60 s at the end, so small runs make it look slow.')},
 {id: 'm6', n: 6, cat: 1, title: 'Total probes transmitted', unit: 'probes', better: 'lower', dec: 0, get: perRun('probes'),
  what: 'How many packets the tool actually sent. Fewer probes for the same map means less load on the network.',
  how: `probes = packets sent, summed over all ${T} targets`,
  read: () => `Dublin and Yarrp send every TTL from 1 to ${TTL} to every target (${T} × ${TTL} = ${fmt(T * TTL, 0)}), even after the path has ended. Paris stops as soon as the destination answers, so it sends far fewer.`},
 {id: 'm7', n: 7, cat: 1, title: 'Actual probe rate', unit: 'probes per second', better: null, dec: 1, get: perRun('probe_rate'),
  what: 'How hard the tool hits the network: probes sent per second, as measured, not as configured.',
  how: 'probe rate = probes transmitted ÷ wall-clock runtime',
  read: () => `Neither higher nor lower is "better": this is a load you choose. Higher finishes sooner but stresses routers and gets more replies rate-limited. Configured gap between probes: ${D.meta.gap_ms ?? '?'} ms (Dublin --delay; Yarrp -r ${D.meta.gap_ms ? Math.round(1000 / D.meta.gap_ms) : '?'} pps). On the real Internet use the team rule of 20 ms.`},
 {id: 'm8', n: 8, cat: 1, title: 'Interface discovery efficiency', unit: 'interfaces per 1,000 probes', better: 'higher', dec: 1, get: perRun('ifaces_per_1k_probes'),
  what: 'Map quality per unit of network load: how many interfaces each 1,000 probes bought.',
  how: 'efficiency = 1000 × unique interfaces ÷ probes transmitted',
  read: () => 'Paris wins here because it stops at the destination (metric 6). Dublin and Yarrp spend many probes past the end of the path, where nobody answers.'},
 {id: 'm9', n: 9, cat: 2, title: 'Target coverage', unit: '% of targets', better: 'higher', dec: 1, get: perRun('coverage_pct'), extra: 'reached_pct',
  what: 'Share of targets with at least one reply on their path, from a router or from the target itself.',
  how: 'coverage = 100 × targets with ≥ 1 reply ÷ targets',
  read: () => 'Coverage counts a target even if only the first router answered. The second chart is stricter: the share of targets that answered themselves. ' + (LAB ? 'The lab target list includes dead hosts and unroutable addresses on purpose, so 100% reached is impossible.' : '')},
 {id: 'm10', n: 10, cat: 2, title: 'Maximum responding TTL', unit: 'TTL (hops)', better: null, dec: 2, get: perRun('max_ttl_mean'), hist: 'ttl',
  what: 'How deep into the network each target\'s trace got: the largest TTL that got any answer (the destination included). Shown as the mean over targets, plus the distribution.',
  how: 'per target: max { TTL : a reply arrived }   (0 = nothing answered)',
  read: () => TOOLS.map(t => `${NAME(t)}: median ${mean(runs(t, 'max_ttl_median'))}, deepest ${Math.max(...runs(t, 'max_ttl_max'))}`).join('; ') + '. If one tool\'s bars sit to the left, its probes are being dropped or filtered earlier on the path.'},
 {id: 'm11', n: 11, cat: 3, title: 'Interface / edge repeatability', unit: 'Jaccard similarity (edges)', better: 'higher', dec: 3, get: t => D.tools[t].repeat.jaccard_edges, pairs: true,
  what: 'Do two runs of the same tool see the same topology? Compares the sets of interfaces (and edges) found in run 1 vs run 2, run 2 vs run 3, and so on.',
  how: 'Jaccard(A, B) = |A ∩ B| ÷ |A ∪ B|     e.g. {a,b,c} vs {b,c,d} = 2 ÷ 4 = 0.5',
  read: () => '1.0 means both runs found exactly the same set. Interfaces are usually stable; edges change when a load balancer sends probes down a different branch in a different run.'},
 {id: 'm12', n: 12, cat: 3, title: 'Path stability', unit: 'mean edit distance per target', better: 'lower', dec: 2, get: t => [D.tools[t].repeat.path_edit_mean], hist: 'edit',
  what: 'Does each target\'s path stay the same between runs? For every target, count the hop changes needed to turn run k\'s path into run k+1\'s path.',
  how: 'edit distance = fewest hop insertions, deletions or substitutions\n[r1 r2 r3] → [r1 r5 r3] = 1',
  read: () => TOOLS.map(t => `${NAME(t)}: ${fmt(D.tools[t].repeat.path_identical_pct, 1)}% of target paths identical`).join('; ') + '. The table lists every path that changed, so you can see which hop moved.'},
];
if (D.meta.truth) M.push(
 {id: 'acc', n: '+', cat: 4, title: 'Accuracy vs ground truth', unit: 'false edges', better: 'lower', dec: 1, get: perRun('false_edges'), acc: true,
  what: 'Lab only: the lab knows every real link, so we can check whether a reported edge really exists. A false edge is a link the tool reports between two routers that are not connected.',
  how: 'false edge: (A, B) reported, but routers A and B share no link\nprecision = 100 × real edges ÷ reported edges',
  read: () => 'False links come from per-packet load balancing: consecutive probes take different branches, so hops from two branches get stitched together.'});
CATS.push('Extra (lab only)');

const best = m => {
  if (!m.better) return null;
  const v = TOOLS.map(t => mean(m.get(t)));
  const target = m.better === 'higher' ? Math.max(...v) : Math.min(...v);
  const winners = TOOLS.filter((t, i) => Math.abs(v[i] - target) < 1e-9 * Math.max(1, Math.abs(target)));
  return winners.length === TOOLS.length ? 'tie' : winners;
};

// ---------------------------------------------------------------- chart helpers
function scale(max) {
  if (max <= 0) return {max: 1, step: 0.25};
  const raw = max / 4, p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(k => k * p).find(s => s >= raw);
  return {max: Math.ceil(max / step - 1e-9) * step, step};
}
const tickFmt = v => Math.abs(v) >= 1000 ? fmt(v, 0) : String(+v.toFixed(3));

function bars(rows, {dec = 1, unit = '', max = null} = {}) {
  // rows: [{tool, vals}] → horizontal bar (mean) with one dot per run
  const W = 640, L = 70, R = 120, rh = 40, top = 6, H = top + rows.length * rh + 26;
  const hi = Math.max(...rows.flatMap(r => r.vals), 0);
  const s = max ? {max, step: max / 4} : scale(hi);
  const x = v => L + (W - L - R) * (v / s.max);
  let g = '';
  for (let v = 0; v <= s.max + 1e-9; v += s.step) {
    g += `<line class="gr" x1="${x(v)}" x2="${x(v)}" y1="${top}" y2="${H - 22}"/><text class="tk" x="${x(v)}" y="${H - 6}" text-anchor="middle">${tickFmt(v)}</text>`;
  }
  rows.forEach((r, i) => {
    const y = top + i * rh + 8, m = mean(r.vals), e = sd(r.vals);
    g += `<text class="lb" x="${L - 10}" y="${y + 14}" text-anchor="end">${NAME(r.tool)}</text>`;
    g += `<rect x="${L}" y="${y}" width="${Math.max(1, x(m) - L)}" height="20" rx="2" fill="${COLOR(r.tool)}"><title>${NAME(r.tool)}: ${fmt(m, dec)} ${unit} (mean of ${r.vals.length})</title></rect>`;
    if (r.vals.length > 1) r.vals.forEach((v, k) => {
      g += `<circle class="dot" cx="${x(v)}" cy="${y + 10}" r="3.5"><title>${NAME(r.tool)} ${r.label ? r.label(k) : 'run ' + (k + 1)}: ${fmt(v, dec)}</title></circle>`;
    });
    g += `<text class="vl" x="${x(m) + 8}" y="${y + 14}">${fmt(m, dec)}${spread(r.vals, dec) ? ' ± ' + fmt(e, dec) : ''}</text>`;
  });
  g += `<line class="ax" x1="${L}" x2="${L}" y1="${top}" y2="${H - 22}"/>`;
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="bar chart">${g}</svg>`;
}

function steps(kind) {
  const W = 640, H = 290, L = 46, R = 16, top = 10, B = 40;
  const ser = TOOLS.map(t => ({t, pts: D.tools[t]['curve_' + kind], end: D.tools[t].end}));
  const sx = scale(Math.max(...ser.map(s => s.end))), sy = scale(Math.max(1, ...ser.flatMap(s => s.pts.map(p => p[1]))));
  const x = v => L + (W - L - R) * v / sx.max, y = v => H - B - (H - B - top) * v / sy.max;
  let g = '';
  for (let v = 0; v <= sy.max + 1e-9; v += sy.step) g += `<line class="gr" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text class="tk" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${tickFmt(v)}</text>`;
  for (let v = 0; v <= sx.max + 1e-9; v += sx.step) g += `<text class="tk" x="${x(v)}" y="${H - B + 16}" text-anchor="middle">${tickFmt(v)}</text>`;
  g += `<line class="ax" x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}"/>`;
  g += `<text class="lb" x="${(L + W - R) / 2}" y="${H - 4}" text-anchor="middle">seconds since the tool started (run 1)</text>`;
  ser.forEach(s => {
    let d = `M${x(0)},${y(0)}`, last = 0;
    s.pts.forEach(([px, py]) => { d += ` H${x(px)} V${y(py)}`; last = py; });
    d += ` H${x(s.end)}`;
    g += `<path d="${d}" fill="none" stroke="${COLOR(s.t)}" stroke-width="2.25" stroke-linejoin="round"/>`;
    g += `<circle cx="${x(s.end)}" cy="${y(last)}" r="4.5" fill="${COLOR(s.t)}" stroke="var(--panel)" stroke-width="1.5"><title>${NAME(s.t)}: ${last} ${kind === 'i' ? 'interfaces' : 'edges'} after ${fmt(s.end, 1)} s</title></circle>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="discovery over time">${g}</svg>`;
}

function columns(cats, counts, xlabel) {
  // grouped vertical bars: counts[tool][i] for category cats[i]
  const W = 640, H = 260, L = 40, R = 10, top = 10, B = 40;
  const sy = scale(Math.max(1, ...TOOLS.flatMap(t => counts[t])));
  const gw = (W - L - R) / cats.length, bw = Math.min(16, (gw - 8) / TOOLS.length);
  const y = v => H - B - (H - B - top) * v / sy.max;
  let g = '';
  for (let v = 0; v <= sy.max + 1e-9; v += sy.step) g += `<line class="gr" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text class="tk" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${tickFmt(v)}</text>`;
  cats.forEach((c, i) => {
    const cx = L + gw * i + gw / 2, x0 = cx - bw * TOOLS.length / 2;
    TOOLS.forEach((t, k) => {
      const v = counts[t][i];
      if (v > 0) g += `<rect x="${x0 + k * bw + 0.5}" y="${y(v)}" width="${bw - 1}" height="${y(0) - y(v)}" fill="${COLOR(t)}"><title>${NAME(t)}: ${v} target${v === 1 ? '' : 's'} at ${c}</title></rect>`;
    });
    g += `<text class="tk" x="${cx}" y="${H - B + 16}" text-anchor="middle">${c}</text>`;
  });
  g += `<line class="ax" x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}"/>`;
  g += `<text class="lb" x="${(L + W - R) / 2}" y="${H - 4}" text-anchor="middle">${xlabel}</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="distribution">${g}</svg>`;
}

const legend = () => `<div class="legend">${TOOLS.map(t => `<span><i style="background:${COLOR(t)}"></i>${NAME(t)}</span>`).join('')}</div>`;
const chart = (svg, cap) => `<div class="chart">${cap ? `<p class="cap">${cap}</p>` : ''}${svg}</div>`;

function mini(m) {
  const v = TOOLS.map(t => mean(m.get(t))), hi = Math.max(...v, 1e-9);
  return `<svg viewBox="0 0 64 26" aria-hidden="true">${TOOLS.map((t, i) =>
    `<rect x="0" y="${i * 9}" width="${Math.max(1.5, 64 * v[i] / hi)}" height="6" rx="1" fill="${COLOR(t)}"/>`).join('')}</svg>`;
}

// ---------------------------------------------------------------- detail panel
function pathDiff(a, b) {
  const n = Math.max(a.length, b.length), out = [];
  for (let i = 0; i < n; i++) {
    const x = a[i] ?? '–', y = b[i] ?? '–';
    out.push(x === y ? esc(x) : `<del>${esc(x)}</del>→<ins>${esc(y)}</ins>`);
  }
  return out.join(' ');
}

function runTable(m) {
  if (m.pairs) {
    const pairs = D.tools[TOOLS[0]].repeat.jaccard_ifaces.map((_, k) => `run ${k + 1}→${k + 2}`);
    const rowsFor = (key, label) => TOOLS.map(t => `<tr><td>${NAME(t)} · ${label}</td>${D.tools[t].repeat[key].map(v => `<td>${fmt(v, 3)}</td>`).join('')}<td>${fmt(mean(D.tools[t].repeat[key]), 3)}</td></tr>`).join('');
    return `<table><thead><tr><th>Tool</th>${pairs.map(p => `<th>${p}</th>`).join('')}<th>Mean</th></tr></thead><tbody>${rowsFor('jaccard_ifaces', 'interfaces')}${rowsFor('jaccard_edges', 'edges')}</tbody></table>`;
  }
  if (m.id === 'm12') {
    const ch = TOOLS.flatMap(t => D.tools[t].changed.map(c => ({t, ...c})));
    if (!ch.length) return '<p class="note">No target changed its path between runs.</p>';
    return `<table><thead><tr><th>Tool</th><th>Target</th><th>Runs</th><th>Distance</th><th style="text-align:left">Path by TTL (old→new where it changed)</th></tr></thead><tbody>${
      ch.map(c => `<tr><td><span class="sw-inline" style="background:${COLOR(c.t)}"></span> ${NAME(c.t)}</td><td class="mono">${esc(c.target)}</td><td>${c.runs[0]}→${c.runs[1]}</td><td>${c.distance}</td><td class="path">${pathDiff(c.before, c.after)}</td></tr>`).join('')}</tbody></table>`;
  }
  const keys = m.acc ? [['false_edges', 'False edges', 1], ['edge_precision_pct', 'Edge precision %', 1], ['routers_found', 'Routers found', 0]]
    : [[null, m.unit, m.dec]].concat(m.extra ? [[m.extra, 'destination reached %', 1]] : []).concat(m.id === 'm10' ? [['max_ttl_median', 'median', 0], ['max_ttl_max', 'deepest', 0]] : []);
  let body = '';
  keys.forEach(([k, label, dec]) => TOOLS.forEach(t => {
    const v = k ? runs(t, k) : m.get(t);
    body += `<tr><td>${NAME(t)}${keys.length > 1 ? ' · ' + label : ''}</td>${v.map(x => `<td>${fmt(x, dec)}</td>`).join('')}<td>${fmt(mean(v), dec)}${spread(v, dec) ? ' ± ' + fmt(sd(v), dec) : ''}</td></tr>`;
  }));
  return `<table><thead><tr><th>Tool</th>${D.tools[TOOLS[0]].runs.map((_, k) => `<th>Run ${k + 1}</th>`).join('')}<th>Mean ± SD</th></tr></thead><tbody>${body}</tbody></table>`;
}

function charts(m) {
  const rows = (get, label) => TOOLS.map(t => ({tool: t, vals: get(t), label}));
  if (m.pairs) {
    const lbl = k => `run ${k + 1}→${k + 2}`;
    return chart(bars(rows(t => D.tools[t].repeat.jaccard_ifaces, lbl), {dec: 3, max: 1}), 'Interfaces: Jaccard between successive runs (dots = each pair of runs)')
         + chart(bars(rows(t => D.tools[t].repeat.jaccard_edges, lbl), {dec: 3, max: 1}), 'Edges: Jaccard between successive runs');
  }
  if (m.acc) {
    const total = D.tools[TOOLS[0]].runs[0].routers_total;
    return chart(bars(rows(perRun('false_edges')), {dec: 1}), 'False edges (links that do not exist), mean of runs')
         + chart(bars(rows(perRun('edge_precision_pct')), {dec: 1, max: 100}), 'Edge precision: % of reported edges that are real')
         + chart(bars(rows(perRun('routers_found')), {dec: 0, max: total}), `Routers found, of ${total} routers in the lab`);
  }
  let h = chart(bars(rows(m.get), {dec: m.dec, unit: m.unit, max: m.unit.startsWith('%') ? 100 : null}),
                m.id === 'm12' ? 'Mean edit distance per target, over every pair of successive runs' : `${m.unit}: bar = mean of ${nRuns} runs, dots = each run`);
  if (m.curve) h += chart(steps(m.curve), `Unique ${m.curve === 'i' ? 'interfaces' : 'edges'} discovered over time. Steeper = faster. Each line ends when that tool finished.`);
  if (m.extra) h += chart(bars(rows(perRun(m.extra)), {dec: 1, max: 100}), 'Destination reached: % of targets that answered themselves (stricter than coverage)');
  if (m.hist === 'ttl') {
    const hi = Math.max(...TOOLS.flatMap(t => D.tools[t].max_ttls.map(p => p[1])));
    const cats = Array.from({length: hi + 1}, (_, i) => i);
    const counts = Object.fromEntries(TOOLS.map(t => [t, cats.map(c => D.tools[t].max_ttls.filter(p => p[1] === c).length)]));
    h += chart(columns(cats.map(String), counts, 'deepest responding TTL (0 = nothing answered)'), 'How many targets had their deepest reply at each TTL (run 1)');
  }
  if (m.hist === 'edit') {
    // every pair of successive runs compares every target once
    const per = t => { const c = D.tools[t].changed; return {c, same: T * (nRuns - 1) - c.length}; };
    const hi = Math.max(1, ...TOOLS.flatMap(t => D.tools[t].changed.map(c => c.distance)));
    const cats = Array.from({length: hi + 1}, (_, i) => i);
    const counts = Object.fromEntries(TOOLS.map(t => { const p = per(t); return [t, cats.map(c => c === 0 ? p.same : p.c.filter(x => x.distance === c).length)]; }));
    h += chart(columns(cats.map(String), counts, 'edit distance between successive runs (0 = identical path)'), 'Target paths by how much they changed, over every pair of successive runs');
  }
  return h;
}

function show(id) {
  const m = M.find(x => x.id === id) || M[0];
  document.querySelectorAll('.mbtn').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.id === m.id)));
  const w = best(m);
  const dir = m.better === 'higher' ? 'Higher is better' : m.better === 'lower' ? 'Lower is better' : 'No better direction';
  const big = TOOLS.map(t => {
    const v = m.get(t);
    return `<div class="bigv" style="border-color:${COLOR(t)}"><span class="lab">${NAME(t)}${Array.isArray(w) && w.includes(t) ? '<span class="best">best</span>' : ''}</span>
      <span class="v">${fmt(mean(v), m.dec)}</span><span class="sd">${v.length > 1 && spread(v, m.dec) ? '± ' + fmt(sd(v), m.dec) + ' over ' + v.length + (m.pairs ? ' run pairs' : ' runs') : m.unit}</span></div>`;
  }).join('');
  document.getElementById('detail').innerHTML = `
    <div class="dhead"><span class="eyebrow">${m.n === '+' ? 'Extra' : 'Metric ' + m.n} · ${CATS[m.cat]}</span><h2>${m.title}</h2>
      <span><span class="dir">${dir}</span>${w === 'tie' ? ' <span class="dir">all tools tie</span>' : ''}</span></div>
    <div class="big">${big}</div>
    ${legend()}
    ${charts(m)}
    <div class="explain">
      <section><h3>What it measures</h3><p>${m.what}</p></section>
      <section><h3>How it's computed</h3><div class="formula">${esc(m.how).replace(/\n/g, '<br>')}</div></section>
      <section><h3>Reading these results</h3><p>${m.read()}</p></section>
    </div>
    <div class="dhead"><h3>${m.id === 'm12' ? 'Paths that changed' : 'Every run'}</h3></div>
    <div class="tbl">${runTable(m)}</div>`;
}

// ---------------------------------------------------------------- static parts
document.getElementById('facts').innerHTML = [
  `${T} targets`, `${nRuns} runs per tool`, `max TTL ${TTL}`, 'UDP probes', LAB ? `lab network ${D.meta.topology}` : 'real network',
  `generated ${D.meta.generated}`].map(f => `<span class="fact">${esc(f)}</span>`).join('');
const DESC = {
  paris: 'One target at a time, one probe per hop (-q 1). Stops when the destination answers. Keeps the flow fixed so load balancers do not split the path.',
  dublin: `One flow per target (--npaths=1), ${D.meta.workers ?? 2} targets in parallel, each with its own source port. Sends all ${TTL} TTLs at once.`,
  yarrp: `One sweep over every target and TTL in random order, stateless. Sends all ${TTL} TTLs per target.`};
document.getElementById('tools').innerHTML = TOOLS.map(t => `<div class="tool"><span class="sw" style="background:${COLOR(t)}"></span><b>${NAME(t)}</b><p>${DESC[t]}</p></div>`).join('');

const groups = {};
M.forEach(m => (groups[m.cat] ||= []).push(m));
document.getElementById('metrics').innerHTML = Object.entries(groups).map(([c, ms]) => `<div class="cat"><span class="eyebrow">${c < 4 ? (+c + 1) + ' · ' : ''}${CATS[c]}</span>${ms.map(m => {
  const w = best(m);
  const sub = w === 'tie' ? 'all tie' : w ? w.map(NAME).join(' & ') + ' best' : m.unit;
  return `<button class="mbtn" data-id="${m.id}" aria-pressed="false"><span class="n">${m.n}</span><span class="t">${m.title}</span>${mini(m)}<span class="w">${sub}</span></button>`;
}).join('')}</div>`).join('');
document.querySelectorAll('.mbtn').forEach(b => b.addEventListener('click', () => {
  if (location.hash !== '#' + b.dataset.id) location.hash = b.dataset.id; else show(b.dataset.id);
}));

const RAW = D.meta.run_dir;
const FLOW = [
  ['1', 'Once', 'Build the tools', 'Compiles Paris, Dublin and Yarrp into .prefix/ (no sudo needed). Run this once per machine, then check with make doctor.', 'make setup\nmake doctor', null],
  ['2', 'about 5 min', 'Evaluate', `Starts the lab network, runs Paris, Dublin and Yarrp ${nRuns} times each over the ${T} targets, then runs step 3. Raw traces go to data/raw/07-evaluation/.`, 'EVAL_RUNS=3 experiments/07-evaluation/run.sh', 'Evaluate'],
  ['3', 'seconds', 'Report', 'Recomputes all 12 metrics from the saved raw runs, without probing again. Writes report.md, metrics.json, the SVG graphs and this page.', `bin/tracelab evaluate report data/raw/07-evaluation \\\n  --out results/07-evaluation --topo internet-sim`, 'Report'],
  ['4', 'instant', 'Dashboard', 'Opens this page in your browser. Click a metric on the left to see its chart, what it means and every run\'s number.', 'xdg-open results/07-evaluation/dashboard.html', 'Dashboard'],
];
const cmd = c => `<div class="cmd"><pre>${esc(c)}</pre><button class="copy" type="button">Copy</button></div>`;
document.getElementById('flow').innerHTML = FLOW.map(([n, time, title, text, c, btn]) => `<div class="stage"><span class="k">Step ${n} · ${time}</span><h3>${title}</h3>
  ${btn ? `<span class="sbtn">▶ ${btn}</span>` : ''}<p>${text}</p>${cmd(c)}</div>`).join('');
document.getElementById('guide').innerHTML = `
  <section><h3>What happens in one evaluation</h3><ol>
    <li><b>Targets:</b> experiments/07-evaluation/targets.txt, one address per line.</li>
    <li><b>Run:</b> each tool traces every target, ${nRuns} times. The tool order rotates each round so no tool always goes first.</li>
    <li><b>Save:</b> every run becomes <code>TOOL-runK.jsonl</code> (hops per target) and <code>TOOL-runK.json</code> (start, end, probes sent).</li>
    <li><b>Compute:</b> report reads those files and computes the 12 metrics. Categories 1–3 are averaged over runs; category 4 compares run 1 with 2, 2 with 3, and so on.</li>
    <li><b>Show:</b> report.md (tables), *.svg (static charts for the write-up) and this dashboard.</li></ol></section>
  <section><h3>On a real network (not the lab)</h3>
    <p>The same two commands work outside the lab, but probing needs root. Use your own target list, keep the team rate of 20 ms between probes, and get the network admin's OK first. Leave out --topo: there is no ground truth, so there is no accuracy panel.</p>
    ${cmd('sudo env "PATH=$PATH" bin/tracelab evaluate run targets/subset500.txt \\\n  --out data/raw/real-1 --runs 3 --gap 20\nsudo chown -R $USER:$USER data/raw/real-1\nbin/tracelab evaluate report data/raw/real-1 --out results/real-1\nxdg-open results/real-1/dashboard.html')}
    <p>Behind a NAT (home router, WSL2) Paris results are not valid: the NAT rewrites the field Paris uses to match replies. Use a host with a public IP for the real comparison.</p></section>
  <section><h3>Useful options for evaluate run</h3><ul>
    <li><code>--runs 3</code>: repeats per tool (category 4 needs at least 2).</li>
    <li><code>--tools paris,dublin</code>: only some tools.</li>
    <li><code>-m 32</code>: max TTL. Yarrp needs a power of two.</li>
    <li><code>--gap 20</code>: ms between probes (Dublin --delay; Yarrp 1000/gap packets per second).</li>
    <li><code>--workers 2</code>: parallel Dublin targets. Paris always runs one at a time, because parallel Paris processes steal each other's replies.</li></ul></section>`;
document.getElementById('foot').textContent = `Generated by tracelab evaluate report from ${RAW}. Charts drawn from the same numbers as report.md and metrics.json.`;
document.addEventListener('click', e => {
  const b = e.target.closest('.copy'); if (!b) return;
  const pre = b.previousElementSibling, text = pre.textContent;
  const done = ok => { b.textContent = ok ? 'Copied' : 'Select'; setTimeout(() => b.textContent = 'Copy', 1500); };
  const sel = () => { const r = document.createRange(); r.selectNodeContents(pre); const s = getSelection(); s.removeAllRanges(); s.addRange(r); done(false); };
  try { navigator.clipboard.writeText(text).then(() => done(true), sel); } catch (_) { sel(); }
});

const route = () => { const h = location.hash.slice(1); if (M.some(m => m.id === h)) show(h); };
window.addEventListener('hashchange', route);
show(M.some(m => m.id === location.hash.slice(1)) ? location.hash.slice(1) : 'm1');
})();
</script>
"""


def _embed(data: dict) -> str:
    return json.dumps(data, separators=(",", ":")).replace("</", "<\\/")


def fragment(data: dict) -> str:
    return HEAD + BODY.replace("__DASHBOARD_DATA__", _embed(data))


def page(data: dict) -> str:
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            + HEAD + "</head>\n<body>\n" + BODY.replace("__DASHBOARD_DATA__", _embed(data)) + "</body>\n</html>\n")
