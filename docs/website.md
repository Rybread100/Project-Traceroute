# The website: Traceroute Lab

`web/` is a learning site for the project: five interactive lessons, a Lab where you run any tool on
any lab network and see the path it reports drawn on the real topology, the seven experiments with
their results, the 12-metric evaluation dashboard, and the project guide PDF.

It has two halves:

| Part | What it is | Where it runs |
|---|---|---|
| The site (`web/`) | plain HTML, CSS and JavaScript, no build step | GitHub Pages (or any web server) |
| The lab server (`bin/tracelab serve`) | a small Python API that runs measurements in netlab | a Linux machine with this repository |

Without a server the site still works: lessons run in the browser, and the Lab, Experiments and
Evaluation pages show saved results. With a server connected, the **Run** buttons start real runs.

## Try it on your own machine (one command)

In a terminal in the repository (VS Code: Terminal > New Terminal):

```bash
bin/tracelab serve --site web
```

Open <http://localhost:8080>. The site finds the server by itself. Stop with Ctrl+C.
(VS Code: **Terminal > Run Task... > Website** does the same.)

## Publish the site on GitHub Pages

1. **The repository must allow Pages.** GitHub Pages works on public repositories on every plan; on a
   private repository the owner needs GitHub Pro, Team or Enterprise. If the repository stays private
   on a free plan, copy `web/` into a separate public repository and publish that instead.
2. The repository owner opens **Settings > Pages** and sets **Source** to **GitHub Actions**.
3. Push a change under `web/` (or run the **Website** workflow by hand under **Actions**). The workflow
   in `.github/workflows/website.yml` publishes `web/` to `https://OWNER.github.io/Project-Traceroute/`.
   If the deploy is refused with "branch is not allowed to deploy", open **Settings > Environments >
   github-pages** and allow the branch (by default only the default branch may deploy).

## Run a lab server for the public site

The public site is served over HTTPS, so browsers only let it talk to a server that also has an
HTTPS address. Any Linux machine that can run the lab works (`make doctor` checks it). No sudo.

```bash
git clone --recurse-submodules -b comparison_Paris_dublin_yarp REPO-URL
cd Project-Traceroute
make setup
bin/tracelab serve --allow-origin https://OWNER.github.io --behind-proxy
```

Then give it an HTTPS address. The quickest is a Cloudflare quick tunnel (free, no account,
`cloudflared` from Cloudflare's website), in a second terminal:

```bash
cloudflared tunnel --url http://localhost:8080
```

It prints an address like `https://random-words.trycloudflare.com`. Put that address in
`web/config.js` (`server: "https://..."`) and push, or have visitors paste it on the site's **Server** page.
A quick tunnel's address changes every time it restarts; for a permanent address use a named
Cloudflare tunnel, or a server with a domain name behind Caddy or nginx.

### This project's public server (Ubuntu 24.04+ and VS Code)

Ubuntu 24.04 and later only let approved programs create unprivileged user namespaces
(`kernel.apparmor_restrict_unprivileged_userns = 1`). VS Code is approved, so the lab works in its
terminal, but a background service (systemd) is refused (`unshare: write failed /proc/self/uid_map:
Operation not permitted`). So the server runs in a VS Code terminal and only the tunnel is a service:

- **Terminal > Run Task... > Public lab server** (or `scripts/public-server.sh --set-config`) starts the
  server on port 8787, starts the tunnel service `traceroute-lab-tunnel`, prints the public address and
  writes it into `web/config.js` (commit and push to publish it).
- The tunnel service: `~/.config/systemd/user/traceroute-lab-tunnel.service`
  (`systemctl --user status|stop|disable traceroute-lab-tunnel`). `cloudflared` is in `~/.local/bin`.
- Too many new quick-tunnel addresses in a short time gives error 429: wait a few minutes.

To run the server as a service instead, an administrator can allow user namespaces for it with an
AppArmor profile (this loosens a system-wide protection for that program, so weigh it first).

### Options

| Option | Meaning |
|---|---|
| `--allow-origin URL` | only this website may call the API from a browser (repeatable; default: any site) |
| `--token SECRET` | starting runs needs this token (visitors enter it on the Server page); reading results stays open |
| `--behind-proxy` | take the visitor's address from the tunnel/proxy headers, so per-visitor limits work |
| `--per-client N`, `--max-queue N` | at most N waiting runs per visitor (default 3) and in total (default 20) |
| `--site web` | also serve the website itself |
| `--host 0.0.0.0` | listen on every network interface (default: only this machine; tunnels connect locally) |

### Keep it running (systemd user service)

```ini
# ~/.config/systemd/user/traceroute-lab.service
[Unit]
Description=Traceroute Lab server
[Service]
WorkingDirectory=%h/Project-Traceroute
ExecStart=%h/Project-Traceroute/bin/tracelab serve --allow-origin https://OWNER.github.io --behind-proxy
Restart=on-failure
[Install]
WantedBy=default.target
```

`systemctl --user enable --now traceroute-lab`, and `loginctl enable-linger $USER` so it keeps
running after you log out.

## What the server allows, and why it is safe to open

- **Only the lab.** Every run happens inside netlab, a simulated network made of Linux namespaces on
  the server. No probe reaches the real Internet, so the public cannot use it to probe anyone.
- **Only fixed choices.** A run is one of: a trace (8 lab networks × 14 tools, 1–3 probes per hop),
  experiment 01–06 with a bounded number of traces, or the evaluation with 2–3 runs. Anything else
  is refused. Commands are argument lists, never a shell.
- **Limited load.** One run at a time; a queue of at most 20, at most 3 per visitor; a time limit on
  every run (3 minutes for a trace, 15–30 minutes for experiments); the last 100 runs are kept and
  older ones deleted.
- **Separate output.** Each run writes into its own folder under `data/server/jobs/`, never into the
  repository's `results/`.

## The API

| Request | Answer |
|---|---|
| `GET /api/health` | `ok`, `busy`, `queued`, `auth`, allowed networks/tools/experiments, whether the lab works |
| `GET /api/topologies` | every lab network with its ground truth |
| `POST /api/jobs` | start a run: `{"kind":"trace","topo":"diamond","tool":"traceroute","queries":1}`, `{"kind":"experiment","experiment":"05-three-tools","runs":10}` or `{"kind":"evaluate","runs":3}` |
| `GET /api/jobs` | the 30 most recent runs |
| `GET /api/jobs/ID` | one run: `state` (queued, running, done, failed), queue `position`, `log`, `result` |
| `GET /api/jobs/ID/files/NAME` | a file the run produced, e.g. `dashboard.html`, `report.md`, `line.md` |

## Updating the saved data

The site's saved results live in `web/data/` and are made from `results/`:

```bash
bin/tracelab webdata               # topologies, experiment tables, evaluation dashboard, guide PDF (seconds)
bin/tracelab webdata --examples    # also re-run one example trace per network and tool (~3 minutes)
```

Commit `web/data/` afterwards; the workflow republishes the site.

## Files

| File | What it does |
|---|---|
| `web/index.html`, `web/style.css` | page shell and look (light and dark) |
| `web/app.js` | server connection, run queue display, network diagrams, Lab / Experiments / Evaluation / Server pages |
| `web/learn.js` | the five lessons and their in-browser models |
| `web/config.js` | the default lab server address |
| `web/data/` | saved results (generated by `tracelab webdata`) |
| `src/tracelab/server.py` | the lab server (`tracelab serve`) |
| `src/tracelab/webdata.py` | the exporter (`tracelab webdata`) |
| `tests/test_server.py` | checks for the server's input rules, limits and HTTP behaviour |
