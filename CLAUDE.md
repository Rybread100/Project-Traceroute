# CLAUDE.md - Project context (paste this at the start of any new Claude chat)

## Project
Course group project: replicate "Yarrp'ing the Internet: Randomized High-Speed Active Topology
Discovery" (Beverly, IMC 2016), then (phase 2) extend it with a new idea. Our replication
compares three tools: Yarrp, Paris traceroute, Dublin traceroute.
- Ryan (this file's author): Dublin traceroute.  Teammate: Yarrp.  Paris: [assign].
- User is new to networking/Linux: explain simply, say exactly which terminal to run each
  command in, give copy-paste blocks, and don't assume anything is installed.

## Environment (Ryan's laptop)
- Windows laptop, WSL2 Ubuntu 22.04 (jammy). Work in ~/traceproj (Linux home, NOT /mnt/c).
- Behind NAT twice: WSL2 virtual NAT (192.168.176.1) + home router (192.168.1.254).
  eth0 is private (192.168.191.x). This matters a lot, see Findings.
- All tools need root/raw sockets: run with sudo.

## Folder layout (~/traceproj)
    CLAUDE.md                this file
    targets/                 target IP lists (subset500.txt = shared list; test20.txt = 20 public DNS servers for testing)
    scripts/                 our helper scripts (never edit the tools' own code)
    results/dublin/<label>/  raw Dublin output, one folder per target (trace.json inside)
    results/*.tsv            parsed results: path_id<TAB>ttl<TAB>hop_ip
    tools/                   yarrp/, libparistraceroute/ (git clones)

## Tool versions and how they were installed
- Dublin traceroute 0.4.2: `sudo apt install dublin-traceroute` (pulls libtins4.0). Works as-is.
- Yarrp v0.8 (b621084): git clone https://github.com/cmand/yarrp, then
  `./bootstrap && ./configure && make`. Supports -t UDP and TCP_ACK. Default max TTL is 16,
  so ALWAYS pass -m 32 (paper uses 1-32). Output cols: target sec usec type code ttl hop rtt
  ipid psize rsize rttl rtos mpls count. Convert to common format with:
      awk '!/^#/ && $4==11 {print $1"\t"$6"\t"$7}' file.yrp
- Paris traceroute: NOT in Ubuntu 22.04 apt. Built from libparistraceroute repo (autogen/
  configure/make, then `sudo make install && sudo ldconfig`, then build paris-traceroute/ subdir).
  Installed at /usr/local/bin/paris-traceroute.

## How Dublin was gotten working (steps that succeeded)
1. apt install as above; smoke test: `sudo dublin-traceroute 8.8.8.8 --npaths=1 --max-ttl=32`.
   Got hops 1-6 and a "NAT detected" flag at the home router (correct for our network).
   It writes trace.json into the CURRENT directory, so run it in a per-target folder.
2. Dublin 0.4.2 JSON layout: {"flows": {"33434": [ hop, hop, ... ]}}. Each hop has
   sent.ip.ttl, received.ip.src, rtt_usec, nat_id. A hop with no reply has no "received".
   The icmp type/code fields look swapped in this version (type 0, code 11): never filter on them.
3. Dublin options used: --npaths=1 (single flow, fair vs Yarrp), --min-ttl=1, --max-ttl=32,
   --delay=20 (ms between packets), unique --sport per target (20000 + index) so parallel
   runs don't collide. Dublin is UDP/IPv4 only and sends all its probes at once.
4. Validation (scripts/validate_dublin.py, test20 targets, all 17 checks PASS):
   3 runs x 20 targets all exited ok; interface overlap between runs 0.93-0.97, edge overlap
   0.83-0.88; 97% agreement (33/34 hops) with Linux traceroute; npaths=5 showed different
   hops on different flows for 4/10 targets; NAT flagged on 95-100% of traces; 0 malformed rows.
   Each 20-target run takes about 25 s with 2 workers / 20 ms delay.

## Scripts (in scripts/)
- make_subset.py <caida_file> <N> <seed> <out>   seeded random IP subset from the CAIDA file
- run_dublin.py  <targets> <outdir> [--npaths 1 --workers 2 --delay 20]   resumable, logs timing
- run_paris.py   <targets> <outdir> --proto udp|tcp|icmp   (same idea; flags set to match others)
- parse_dublin.py <outdir> <out.tsv> [all]       JSON -> common TSV ('all' = every flow)
- parse_paris.py  <outdir> <out.tsv>             text -> common TSV (line format verified, rest not)
- analyze.py <a.tsv> [b.tsv ...]                 interfaces, edges, avg highest TTL, overlaps
- validate_dublin.py <targets> <new_label>       full 3-run validation; label must be new each time
Run run_*.py and validate_dublin.py with sudo.

## Shared rules for a fair comparison
- Same target file for all tools; same max TTL 32; one probe per hop (Paris -q 1).
- Common result format: path_id<TAB>ttl<TAB>hop_ip. Destination replies are ignored in analysis.
- Group A (paper-style TCP): Yarrp vs Paris. Group B (UDP): Yarrp vs Paris vs Dublin.
- Repeat each run 3 times at different times. Record wall-clock time and probe counts.
- Eventually ALL tools must run on the SAME machine (paper used a single vantage point).
- Ethics: keep rates low (about 20 ms between probes), get network admin OK before scaling up.

## Findings so far
- Paris from a NAT'd host records about 1 interface per target. tcpdump shows replies from hop 2+
  arrive but the probe ID Paris stores (TCP/ICMP checksum field) is rewritten by the router's NAT,
  so Paris can't match them. Dublin (tracks IP ID) and Yarrp (state in other fields) still work.
  Paris results from this laptop are INVALID for comparison (kept as results/INVALID_*).
- This Paris build's TCP probes have NO flags (neither SYN nor ACK), so the paper's TCP-ACK mode
  can't be reproduced with Paris. Document as a deviation.
- Different probe type/port gets different hop responses (ISP hops 3-4 answered Dublin UDP 33434
  and Paris ICMP but not UDP 53 or TCP 80). Matches the paper's point about protocol filtering.
- In a single-probe test Yarrp (TCP_ACK) missed TTLs 3-4 that Dublin saw; the hops it did find matched.
  Not yet investigated (could be rate limiting or ACK filtering).
- Tiny runs make Yarrp's "Elapsed/PPS" meaningless; only use big runs for speed numbers.

## Deviations from the paper (list these in the report)
- Targets: CAIDA dns-names.l7.20240313.txt (large, not in repo; likely router interface IPs, NOT
  Ark probing targets: verify with head and CAIDA's README), not one random address per /24.
- 2016 paper vs 2024 data and 2026 Internet; small scale (hundreds of targets, low pps).
- Dublin is UDP-only; paper's baseline was scamper, not Paris/Dublin.
- Paris TCP has no ACK mode (see above). Probe counts for Dublin/Paris are nominal/upper bounds.

## Lessons / gotchas
- An empty or missing target file makes everything silently report zeros. Check `wc -l` on it first.
- `head x > y` still creates an empty y even if x doesn't exist.
- Use sudo for tools, then `sudo chown -R $USER:$USER ~/traceproj/results` (scripts do it for you).
- Don't pipe tcpdump into tee (loses data on Ctrl+C); use `tcpdump -U -w file.pcap`, read with -r.
- Two terminals when capturing: terminal 1 runs tcpdump, terminal 2 runs the traceroute.

## Status / TODO
[x] Dublin installed, validated on test20 (laptop)
[x] Yarrp built and smoke-tested (teammate also ran it)
[x] Paris built; identified NAT incompatibility
[ ] Get shared target file (subset500.txt) from teammate and confirm its source/format
[ ] Run Dublin validation on subset500 (about 30-45+ min): sudo python3 scripts/validate_dublin.py targets/subset500.txt laptop_subset500
[ ] Decide common vantage point (public-IP university server or VPS?) and ask instructor
[ ] Ask instructor: is scamper allowed as baseline? Is a Linux server with a public IP available?
[ ] Rerun Yarrp on the same targets in UDP (for group B) and TCP_ACK (group A)
[ ] Run all three on the same machine, 3 runs each, then analyze.py
[ ] Phase 2: brainstorm novel extension (FlashRoute, Diamond-Miner and Yarrp's own neighborhood/fill
    modes already exist; ideas considered: bandit probe allocation, rate-limit-aware scheduling,
    quotation-diff middlebox locator, checksum-neutral encoding; trace-driven simulation for testing)

## Lab comparison (branch comparison_Paris_dublin_yarp, added 2026-11-20)
This repo (not ~/traceproj) has a rootless simulated network ("netlab") where the true
topology is known, and runs all three tools through it. Built from source into .prefix/,
no sudo: `make setup`. README.md explains it; results are in docs/findings.md (exp. 05, 06).
- Same versions as above: Dublin 0.4.2, Yarrp v0.8 b621084, Paris from libparistraceroute.
- Lab results (max TTL 32, 1 probe/hop): Paris, Dublin and Yarrp all had 0 false links and
  0 loops on per-flow load balancers; classic traceroute had false links in 57-73% of traces.
- NAT: Paris TCP fails behind NAT because its TCP probes have NO flags: Linux conntrack marks
  them invalid, so the NAT never translates them (verified with nft counters). Paris ICMP
  worked through the lab's Linux NAT, so the ICMP failure on Ryan's laptop is likely the
  home router/WSL2 NAT. Dublin and Yarrp worked behind the NAT with every protocol.
- Yarrp gotchas: -m must be a power of two (8/16/32) or probes go to garbage addresses and
  high TTLs are skipped (we use 32: fine); fixed 60 s wait at the end of every run; ICMP/TCP
  modes never record the destination's reply; one running instance per user (~/.yarrp lock).
- Probe cost: Dublin and Yarrp always send all 32 TTLs per target (no early stop); Paris
  stops at the destination. Lab timings are not speed measurements (fixed waits dominate).
- Evaluation framework (12 metrics): `tracelab evaluate run TARGETS --out DIR` then
  `tracelab evaluate report DIR --out RESULTS` computes all 12 metrics, a report and SVG graphs
  (lab results: results/07-evaluation/report.md). Works on a real host as root too.
  `report` also writes dashboard.html: one button per metric with chart, explanation and per-run
  numbers, plus a how-to-run guide. VS Code status bar: Evaluate (full run, ~5 min), Report
  (recompute from saved runs, seconds), Dashboard (open it; scripts/open-dashboard.sh).
- Website (added 2026-12-01): web/ = static learning site (lessons, Lab, Experiments, Evaluation,
  Server pages), deployed by .github/workflows/website.yml to GitHub Pages. Run buttons call
  `bin/tracelab serve` (src/tracelab/server.py): lab-only, whitelisted jobs, one at a time, queue
  limits, optional --token. Saved data in web/data/ from `bin/tracelab webdata [--examples]`.
  Local: `bin/tracelab serve --site web` -> http://localhost:8080. Guide: docs/website.md.
  The GitHub repo is private (API 404 unauthenticated): Pages needs a public repo or a paid plan.
- ICMP + load balancing (exp. 08, added 2026-12-07): netlab balance mode `per-flow-transport` hashes the
  first 4 transport bytes like hardware routers (ICMP: type, code, CHECKSUM); topology diamond-transport.
  libparistraceroute stores its probe tag IN the transport checksum -> Paris ICMP splits (100% false links
  there); Yarrp ICMP keeps the checksum constant per target (0%). Use Paris in UDP mode.
- Real network (exp. 09): this Ubuntu machine has a public IP, no NAT. Paris/Dublin need cap_net_raw
  (scripts/grant-raw-sockets.sh); Yarrp needs root (checkRoot()): `sudo experiments/09-real-network/run.sh evaluate`.
  Paris gives up after 3 silent hops (-M default 3): found 14.7 interfaces vs ~22 for Dublin/Yarrp. Use -M 32.
  results/09-real-network is gitignored (contains this network's addresses).
- Lab report PDF: docs/Project-Guide.pdf from scripts/make-report.py (needs reportlab in build/pdfenv;
  setup steps in the script's docstring). Rebuild after rerunning experiments.
- IMPORTANT: never run paris-traceroute in parallel on one host: concurrent processes take
  each other's replies, even with different -s ports (verified). Dublin with unique --sport is fine.
- Paris does not stop on "network unreachable": unroutable targets cost it ~15 s each.

- Course report (added 2026-12-15): report/main.tex, IEEE conference format (IEEEtran), limit 6 pages
  incl. references, appendix after references. `make` in report/ builds main.pdf (4 pages + 1 appendix).
  Author names/university/e-mails are placeholders.

## Last updated
2026-12-15 (IEEE course report in report/; update this line and the checklist at the end of every work session)
