# Project-Traceroute

A workspace for studying traceroute algorithms: reproducing the results of
[Paris traceroute](https://github.com/libparistraceroute/libparistraceroute)
and comparing classic traceroute, Paris traceroute and the Multipath Detection
Algorithm (MDA) against topologies whose ground truth we control.

What is in here:

- **libparistraceroute**, pinned as a git submodule and built locally into `.prefix/` (no system install).
- **netlab**, a rootless network emulator: routers, hosts and load balancers as Linux
  network namespaces. No sudo, nothing touches the real network, raw sockets work inside.
- **tracelab**, a Python package (standard library only) with our own implementations of
  classic, Paris and MDA probing, parsers for `traceroute` / `paris-traceroute` output,
  anomaly detection (loops, cycles, diamonds) and comparison against lab ground truth.
- **experiments** that reproduce the headline Paris traceroute results end to end.

## Quick start

```bash
git clone --recurse-submodules -b research/paris-traceroute <repo-url>
cd Project-Traceroute
make setup        # checks tools, builds libparistraceroute, runs the tests
```

Requires Linux with unprivileged user namespaces, `gcc`, autotools, `python3` (3.11+),
`iproute2`, `nftables` and `traceroute`. `make setup` tells you what is missing;
`scripts/bootstrap.sh --apt` installs it.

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
| `third_party/libparistraceroute/` | Upstream source (submodule) |
| `scripts/` | Setup, build and git helpers |
| `tests/` | Unit tests plus live-lab end-to-end tests |

## Everyday commands

```bash
make help                      # all targets
make test                      # 32 tests, ~6 s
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
| `tracelab-classic`, `tracelab-paris`, `tracelab-mda` | ours, `src/tracelab/probing.py` | classic / Paris / hop-level MDA |

## Measuring the real Internet

The lab needs no privileges. On the real network raw sockets do:
`scripts/grant-raw-sockets.sh` gives the locally built `paris-traceroute` the
`CAP_NET_RAW` capability (uses sudo once); the Python probers need `sudo bin/tracelab ...`.
Outside the lab there is no ground truth, so `tracelab analyze` reports anomaly
signatures only. Probe responsibly: low rates, and only towards hosts you are allowed to measure.

## Working on libparistraceroute itself

The submodule tracks upstream `master`. The algorithms live in
`third_party/libparistraceroute/libparistraceroute/algorithms/` (`traceroute.c`, `mda/`).
After editing, `make build` rebuilds into `.prefix/` and the lab picks it up. To keep
changes, push them to a fork and point the submodule at it.
