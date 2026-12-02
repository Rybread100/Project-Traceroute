# Project-Traceroute

## WORK PLAN options: 
* We will combine the best aspects of each different traceroute: Yarrp, Paris, and Dublin to create our own traceroute varient called "___"
* We will have a new addition to yarrp to make it more reliable: There is multiple options but a few we've determined are:
  1. Probe-budget allocation with a bandit. Divide the space into cells (prefix × TTL). Probe in short epochs, and between epochs use a multi-armed bandit (e.g. Thompson sampling) to shift the probe budget toward cells that recently produced new interfaces.
  2. Prefix-level distance priors. A sparse first pass (one target per /16) estimates typical path length per prefix.

## Links to Yarrp, Paris, and Dublin repos: 
* Yarrp: https://github.com/cmand/yarrp
* Paris: https://github.com/libparistraceroute/libparistraceroute
* Dublin: https://github.com/insomniacslk/dublin-traceroute?tab=readme-ov-file

---

## The lab: Paris vs Dublin vs Yarrp against known ground truth

All three tools, built from source and run through a simulated network where the
right answer is known. That lets us check each tool for correctness before
spending probes on the real Internet, and reproduce problems (like Paris failing
behind NAT) in a controlled way. Results: [docs/findings.md](docs/findings.md);
the comparison itself is experiments 05 and 06.

What is in here:

- **The three tools**, pinned as git submodules in `third_party/` (Paris: libparistraceroute;
  Dublin traceroute 0.4.2; Yarrp v0.8 `b621084`, the versions in `CLAUDE.md`) and built
  locally into `.prefix/`. No sudo, no system install.
- **netlab**, a rootless network emulator: routers, hosts, load balancers and NAT routers as
  Linux network namespaces. No sudo, nothing touches the real network, raw sockets work inside.
- **tracelab**, a Python package (standard library only) that runs any of the tools, parses
  their output (traceroute text, Dublin JSON, Yarrp `.yrp`) into one format, detects anomalies
  (loops, cycles, diamonds) and compares every trace with the lab's ground truth. It also has
  our own implementations of classic, Paris and MDA probing.
- **experiments** 01-04 reproduce the Paris traceroute paper; 05 compares Paris, Dublin and
  Yarrp on every lab network; 06 tests which tools and protocols survive a NAT; 07 runs the
  team's evaluation framework (12 metrics, graphs) over 43 targets:
  [results/07-evaluation/report.md](results/07-evaluation/report.md).

## The website: Traceroute Lab

`web/` is a learning site for the project: interactive lessons (TTL, load balancers, the three
tools, NAT, the 12 metrics), a Lab where you run any tool on any lab network and see its path
drawn on the real topology, the experiments with their results, and the evaluation dashboard.
It publishes to GitHub Pages; its **Run** buttons use a lab server (`bin/tracelab serve`) that
runs everything inside netlab, so no probe reaches the real Internet.

```bash
bin/tracelab serve --site web     # site + lab server on http://localhost:8080
```

Publishing it and running a public lab server: [docs/website.md](docs/website.md).

## Quick start

```bash
git clone --recurse-submodules -b comparison_Paris_dublin_yarp <repo-url>
cd Project-Traceroute
make setup        # checks tools, builds Paris, Dublin and Yarrp, runs the tests
```

Requires Linux with unprivileged user namespaces, `gcc`/`g++`, `cmake`, autotools,
`pkg-config`, libpcap headers, `python3` (3.11+), `iproute2`, `nftables` and `traceroute`.
`make setup` tells you what is missing; `scripts/bootstrap.sh --apt` installs it.

Compare the three tools on one network:

```console
$ bin/netlab run unequal-diamond -n src -- sh -c 'for t in paris-traceroute dublin yarrp-udp; do tracelab trace -t $t -m 32 -q 1 dst; done'
```

In VS Code, the status bar has a row of buttons (Topology, Trace, Compare, Probes, Lab shell,
Experiment, Tests) that run everything below with a click; [docs/tour.md](docs/tour.md) walks
through them step by step.

See the classic failure and the Paris fix in one command each:

```console
$ bin/netlab run unequal-diamond -n src -- traceroute -n dst
 1  10.0.1.2  0.056 ms  0.006 ms  0.005 ms
 2  10.0.3.2  0.021 ms  0.006 ms  0.015 ms
 3  10.0.4.2  0.029 ms 10.0.5.2  0.025 ms 10.0.4.2  0.008 ms
 4  10.0.4.2  0.015 ms 10.0.7.2  0.021 ms 10.0.4.2  0.008 ms     <- 10.0.4.2 at hops 3 AND 4: a loop that does not exist

$ bin/netlab run unequal-diamond -n src -- paris-traceroute -n dst
 1  10.0.1.2  0.063ms    0.060ms    0.042ms
 2  10.0.2.2  0.044ms    0.034ms    0.029ms
 3  10.0.4.2  0.046ms    0.035ms    0.023ms
 4  10.0.7.2  0.049ms    0.036ms    0.023ms
```

`tracelab trace` runs any tool and checks its output against the real topology:

```console
$ bin/netlab run unequal-diamond -n src -- tracelab trace -t tracelab-classic dst
  ...
  ! loop: m at hops 3 and 4
  ! FALSE LINK (not in topology): b -> m
```

## Layout

| Path | What it is |
|---|---|
| `bin/netlab`, `bin/tracelab` | Launchers; work straight from the checkout |
| `src/tracelab/` | `netlab.py` emulator, `probing.py` our algorithms, `parsers.py`, `anomalies.py`, `cli.py` |
| `lab/topologies/` | Topology definitions (TOML) |
| `experiments/NN-name/run.sh` | One script per experiment; `_template/` to start a new one |
| `data/raw/` | Raw traces as JSONL, one file per experiment and topology (not committed, regenerated) |
| `results/` | Summary tables and Graphviz graphs per experiment (committed) |
| `docs/` | [lab guide](docs/lab.md), [algorithms](docs/algorithms.md), [findings](docs/findings.md), [reading list](docs/reading-list.md) |
| `third_party/` | Upstream sources (submodules): libparistraceroute, dublin-traceroute, yarrp, and their dependencies libtins, jsoncpp, zlib |
| `scripts/` | Setup, build and git helpers |
| `tests/` | Unit tests plus live-lab end-to-end tests |

## Everyday commands

```bash
make help                      # all targets
make test                      # 53 tests, ~20 s
make lab TOPO=diamond          # interactive shell inside a lab ('ns NODE CMD' runs on a node)
make exp-01                    # one experiment;  make experiments RUNS=200  for all
bin/netlab list                # available topologies
bin/netlab show wide-diamond   # nodes, addresses, load-balanced routes
bin/tracelab analyze data/raw/01-loops/unequal-diamond.jsonl --topo unequal-diamond --show 3
```

Tools understood by `tracelab trace -t` and `tracelab campaign --tools`:

| Name | Implementation | Algorithm |
|---|---|---|
| `traceroute`, `traceroute-icmp` | system traceroute(8) | classic |
| `paris-traceroute` | libparistraceroute | Paris |
| `paris-traceroute-mda` | libparistraceroute | MDA |
| `paris-traceroute-tcp`, `paris-traceroute-icmp` | libparistraceroute | Paris, TCP / ICMP probes |
| `dublin` | Dublin traceroute 0.4.2, `--npaths=1` (how the team runs it) | Paris (one flow) |
| `dublin-multi` | Dublin traceroute, `--npaths=20` (`--paths N`) | one Paris path per flow, all merged |
| `yarrp-udp`, `yarrp-tcp`, `yarrp-icmp` | Yarrp v0.8 (`TCP_ACK` for tcp) | randomized, stateless, one flow per target |
| `tracelab-classic`, `tracelab-paris`, `tracelab-mda` | ours, `src/tracelab/probing.py` | classic / Paris / hop-level MDA |

Dublin and Yarrp probe every TTL up to `-m` (no early stop), so use the team's `-m 32`;
`--gap MS` sets their spacing (Dublin `--delay`, Yarrp rate 1000/MS pps). Inside the lab
tracelab runs `yarrp-lab`, a build that waits 2 s instead of 60 s for late replies and
fixes a startup race (see `scripts/build-tools.sh`); outside the lab it runs plain `yarrp`.

## Measuring the real Internet

The lab needs no privileges. On the real network raw sockets do:
`scripts/grant-raw-sockets.sh` gives the locally built `paris-traceroute`, `dublin-traceroute`
and `yarrp` the `CAP_NET_RAW` capability (uses sudo once); the Python probers need `sudo bin/tracelab ...`.
Before measuring from home or WSL2, read the NAT results (experiment 06): Paris with TCP
probes cannot work through a NAT.
Outside the lab there is no ground truth, so `tracelab analyze` reports anomaly
signatures only. Probe responsibly: low rates, and only towards hosts you are allowed to measure.

## Working on libparistraceroute itself

The submodule tracks upstream `master`. The algorithms live in
`third_party/libparistraceroute/libparistraceroute/algorithms/` (`traceroute.c`, `mda/`).
After editing, `make build` rebuilds into `.prefix/` and the lab picks it up. To keep
changes, push them to a fork and point the submodule at it.
