# Project-Traceroute

[yarrp-paper]: https://doi.org/10.1145/2987443.2987479
[yarrp]: https://github.com/cmand/yarrp
[paris]: https://github.com/libparistraceroute/libparistraceroute
[dublin]: https://github.com/insomniacslk/dublin-traceroute
[dublin-site]: https://dublin-traceroute.net/
[guide]: docs/Project-Guide.pdf
[findings]: docs/findings.md
[tour]: docs/tour.md
[lab-doc]: docs/lab.md
[algorithms]: docs/algorithms.md
[website-doc]: docs/website.md
[reading]: docs/reading-list.md
[experiments]: experiments/README.md
[eval-report]: results/07-evaluation/report.md

A course project that replicates [*Yarrp'ing the Internet: Randomized High-Speed Active Topology
Discovery*][yarrp-paper] (Beverly, IMC 2016) by comparing three traceroute tools: [Yarrp][yarrp],
[Paris traceroute][paris] and [Dublin traceroute][dublin]. The repository contains the three
tools built from source, a simulated network in which the true topology is known, the
experiments we ran in it and on a real network, a learning website, and a lab report that
explains all of it.

The full write-up is the lab report, [docs/Project-Guide.pdf][guide].

## Table of contents

- [Introduction](#introduction)
  - [What the project measures](#what-the-project-measures)
  - [Main results](#main-results)
  - [Next phase](#next-phase)
- [Getting started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Installation](#installation)
- [Usage](#usage)
  - [Run one tool in the lab](#run-one-tool-in-the-lab)
  - [Run the experiments](#run-the-experiments)
  - [Run the website](#run-the-website)
  - [Measure the real network](#measure-the-real-network)
  - [Use the VS Code buttons](#use-the-vs-code-buttons)
- [Documentation](#documentation)
  - [Repository structure](#repository-structure)
  - [Tool names in tracelab](#tool-names-in-tracelab)
  - [Further reading](#further-reading)
  - [Working on libparistraceroute](#working-on-libparistraceroute)
- [Contribution](#contribution)
- [Acknowledgement](#acknowledgement)
- [License](#license)
- [Citation](#citation)
- [Contact](#contact)

## Introduction

### What the project measures

Traceroute finds the routers on a path by sending probes that expire after 1, 2, 3 and more
hops and recording which router reports each expiry. Many routers split traffic over parallel
paths, and classic traceroute changes the probe header fields those routers use to choose a
path, so its probes can take different paths and it reports links that do not exist. Paris,
Dublin and Yarrp all keep those fields fixed. They differ in how they label probes, in the
order they send them, and in when they stop:

| Tool | Version | Approach |
|---|---|---|
| Paris traceroute | libparistraceroute (master) | one target at a time, hop by hop, stops at the destination |
| Dublin traceroute | 0.4.2 | all hops of a target at once, works through NAT and detects it |
| Yarrp | v0.8 (`b621084`) | every (target, TTL) pair in random order, no waiting, no per-probe state |

We test the tools in netlab, a simulated network built from Linux namespaces where every real
router and link is known, so each link a tool reports can be marked right or wrong. We then
measure the real network from one computer at a low probing rate.

### Main results

All numbers come from [docs/findings.md][findings] and the lab report.

- On networks whose load balancers choose a path per flow, Paris, Dublin and Yarrp reported no
  false links. Classic traceroute reported one in 57 to 98% of traces. A balancer that picks a
  path for every packet at random defeats all of them.
- Over 43 simulated targets the three tools found the same 22 router interfaces. Paris sent
  about a quarter of the probes, because it stops at each destination; Yarrp finished first.
- Load balancing affects ICMP traceroute as well as UDP. Routers that hash the ICMP checksum
  split classic ICMP traceroutes (false links in 40% of traces) and the libparistraceroute
  ICMP mode, which stores its probe tag in that checksum (100%). Yarrp keeps the checksum
  constant per target and reported none (experiment 08).
- On the real network, classic UDP traceroute was split by load balancers on 7 of 8 paths and
  Paris never was. Paris found about 15 interfaces against about 22 for Dublin and Yarrp,
  because by default it stops after three silent hops in a row (experiment 09).
- Paris TCP probes carry no TCP flags, so a Linux NAT refuses to translate them and Paris sees
  only the NAT router (experiment 06).

### Next phase

The second phase of the course extends Yarrp with a new idea. The options under discussion:

1. Probe-budget allocation with a bandit. Divide the probing space into cells (prefix × TTL),
   probe in short epochs, and between epochs use a multi-armed bandit (for example Thompson
   sampling) to move the probe budget toward cells that recently produced new interfaces.
2. Prefix-level distance priors. A sparse first pass, one target per /16, estimates the
   typical path length per prefix so later passes skip TTLs that rarely answer.

A third option is to combine the strongest parts of Yarrp, Paris and Dublin into a new
traceroute variant.

## Getting started

### Prerequisites

You need a Linux computer that allows unprivileged user namespaces (most distributions do;
`make doctor` checks it) and these packages:

- `gcc` and `g++`, `cmake`, autotools (`autoconf`, `automake`, `libtool`) and `pkg-config`
- libpcap development headers
- `python3` 3.11 or newer
- `iproute2`, `nftables` and `traceroute`
- `git`

On Ubuntu or Debian, `scripts/bootstrap.sh --apt` installs them (it uses `sudo`). The lab itself
never needs `sudo`.

### Installation

Run these commands in a terminal. In VS Code, open one with **Terminal › New Terminal**.

1. Clone the repository with its submodules (the three tools' source code):

   ```bash
   git clone --recurse-submodules -b comparison_Paris_dublin_yarp https://github.com/Rybread100/Project-Traceroute.git
   ```

2. Go into the project folder:

   ```bash
   cd Project-Traceroute
   ```

3. Build Paris, Dublin and Yarrp into `.prefix/`, check the lab and run the tests:

   ```bash
   make setup
   ```

   If it reports a missing package, install it (step 4) and run `make setup` again.

4. Only if step 3 reported missing packages, on Ubuntu or Debian:

   ```bash
   scripts/bootstrap.sh --apt
   ```

5. Check that everything is in place:

   ```bash
   make doctor
   make test          # 64 tests, about 20 seconds
   ```

## Usage

### Run one tool in the lab

`bin/netlab run TOPOLOGY -n src -- COMMAND` runs a command on the host `src` inside a lab
network, and `dst` is the destination host. Classic traceroute on the network
`unequal-diamond` reports a loop that does not exist:

```console
$ bin/netlab run unequal-diamond -n src -- traceroute -n dst
 1  10.0.1.2  0.056 ms  0.006 ms  0.005 ms
 2  10.0.3.2  0.021 ms  0.006 ms  0.015 ms
 3  10.0.4.2  0.029 ms 10.0.5.2  0.025 ms 10.0.4.2  0.008 ms
 4  10.0.4.2  0.015 ms 10.0.7.2  0.021 ms 10.0.4.2  0.008 ms     <- 10.0.4.2 at hops 3 AND 4: a loop that does not exist
```

Paris traceroute on the same network follows one real path:

```console
$ bin/netlab run unequal-diamond -n src -- paris-traceroute -n dst
 1  10.0.1.2  0.063ms    0.060ms    0.042ms
 2  10.0.2.2  0.044ms    0.034ms    0.029ms
 3  10.0.4.2  0.046ms    0.035ms    0.023ms
 4  10.0.7.2  0.049ms    0.036ms    0.023ms
```

`tracelab trace` runs any tool, prints router names, and marks every link the real topology
contradicts with `!`:

```console
$ bin/netlab run unequal-diamond -n src -- tracelab trace -t tracelab-classic dst
  ...
  ! loop: m at hops 3 and 4
  ! FALSE LINK (not in topology): b -> m
```

To compare the three tools on one network:

```bash
bin/netlab run unequal-diamond -n src -- sh -c 'for t in paris-traceroute dublin yarrp-udp; do tracelab trace -t $t -m 32 -q 1 dst; done'
```

Other useful commands:

```bash
bin/netlab list                    # every lab network
bin/netlab show wide-diamond       # one network's routers, addresses and balanced routes
make lab TOPO=diamond              # a shell inside a lab; 'ns NODE COMMAND' runs on a node
make help                          # every make target
```

### Run the experiments

Each experiment is one script in `experiments/` that writes raw traces to `data/raw/` and
summary tables to `results/`. [experiments/README.md][experiments] lists the questions.

```bash
make exp-01                              # one experiment
make experiments RUNS=100                # experiments 01 to 06
experiments/07-evaluation/run.sh         # the 12-metric evaluation, about 5 minutes
experiments/08-icmp-balancing/run.sh     # ICMP through a checksum-hashing balancer
```

| # | Question |
|---|---|
| 01 | Do traceroute loops come from the flow identifier changing? |
| 02 | Which false links appear with branches of equal length? |
| 03 | How much does MDA find, at what probe cost? |
| 04 | Where does keeping the flow fixed stop helping (per-packet balancing)? |
| 05 | How do Paris, Dublin and Yarrp compare on every lab network? |
| 06 | Which tools and protocols work from behind a NAT? |
| 07 | How do the three tools score on the team's 12 metrics over 43 targets? |
| 08 | Is load balancing only a problem for UDP traceroute? |
| 09 | What happens on the real network? |

The evaluation's tables are in [results/07-evaluation/report.md][eval-report], and
`results/07-evaluation/dashboard.html` shows them interactively.

### Run the website

`web/` is a learning site: five interactive lessons, a lab page that runs any tool on any lab
network and draws the reported path on the real topology, the experiments and the evaluation
dashboard. Its run buttons use a small server that runs everything inside netlab, so no probe
reaches the real Internet.

```bash
bin/tracelab serve --site web      # then open http://localhost:8080
```

Publishing the site on GitHub Pages and running a public lab server are described in
[docs/website.md][website-doc].

### Measure the real network

Real measurements need raw sockets. Give Paris and Dublin that permission once (it asks for your
password):

```bash
scripts/grant-raw-sockets.sh
```

Then run the real-network experiment in two parts. Yarrp only runs as root, so the second part
needs `sudo`:

```bash
experiments/09-real-network/run.sh balance          # UDP vs ICMP, no sudo
sudo experiments/09-real-network/run.sh evaluate    # Paris, Dublin, Yarrp: the 12 metrics
```

Appendix B of the [lab report][guide] gives a single command for each tool, for example
`paris-traceroute -n www.google.com`.

Probe only hosts you are allowed to measure, keep at least 20 ms between probes, and ask the
network administrator before scaling up. From behind a home router or WSL2, read the NAT
results (experiment 06) first: Paris with TCP probes does not work through a NAT. The results
of experiment 09 stay out of git because they contain the measuring network's addresses.

### Use the VS Code buttons

The VS Code status bar has buttons for the common tasks (they need the recommended extension
*VsCode Action Buttons*; the same tasks are under **Terminal › Run Task…**). Evaluate runs the
12-metric evaluation, Report recomputes it from saved runs, Dashboard opens the results,
Website starts the local site, and Topology, Trace, Compare, Probes, Lab shell, Experiment and
Tests cover the lab. [docs/tour.md][tour] walks through them step by step.

## Documentation

### Repository structure

| Path | Contents |
|---|---|
| `bin/netlab`, `bin/tracelab` | launchers that work straight from the checkout |
| `src/tracelab/` | `netlab.py` (the emulator), `probing.py` (our classic, Paris and MDA probers), `parsers.py`, `anomalies.py`, `evaluate.py` (the 12 metrics), `server.py` (the website's lab server), `cli.py` |
| `lab/topologies/` | lab network definitions (TOML) |
| `experiments/NN-name/run.sh` | one script per experiment; `_template/` starts a new one |
| `results/` | summary tables, graphs and the evaluation dashboard (committed) |
| `data/raw/` | raw traces as JSON lines, regenerated by the experiments (not committed) |
| `web/` | the learning website (GitHub Pages) |
| `docs/` | the lab report and the guides listed below |
| `third_party/` | the tools' source code as submodules, with their libraries (libtins, jsoncpp, zlib) |
| `scripts/` | setup, build, report and helper scripts |
| `tests/` | unit tests and live-lab tests |

### Tool names in tracelab

`tracelab trace -t NAME` and `tracelab campaign --tools NAME,...` accept these names:

| Name | Implementation | Algorithm |
|---|---|---|
| `traceroute`, `traceroute-icmp` | system traceroute(8) | classic |
| `paris-traceroute` | libparistraceroute | Paris |
| `paris-traceroute-mda` | libparistraceroute | MDA |
| `paris-traceroute-tcp`, `paris-traceroute-icmp` | libparistraceroute | Paris, TCP or ICMP probes |
| `dublin` | Dublin traceroute 0.4.2, `--npaths=1` (how the team runs it) | Paris, one flow |
| `dublin-multi` | Dublin traceroute, `--npaths=20` (`--paths N`) | one Paris path per flow, merged |
| `yarrp-udp`, `yarrp-tcp`, `yarrp-icmp` | Yarrp v0.8 (`TCP_ACK` for tcp) | randomized, stateless, one flow per target |
| `tracelab-classic`, `tracelab-paris`, `tracelab-mda` | ours, `src/tracelab/probing.py` | classic, Paris, hop-level MDA |

Dublin and Yarrp probe every TTL up to `-m` and never stop early, so use the team's `-m 32`.
`--gap MS` sets their spacing (Dublin `--delay`, Yarrp at 1000/MS probes per second). Inside the
lab tracelab runs `yarrp-lab`, a build that waits 2 s instead of 60 s for late replies and
waits for its listener before the first probe (see `scripts/build-tools.sh`); outside the lab
it runs the unmodified `yarrp`.

### Further reading

| Document | What it covers |
|---|---|
| [docs/Project-Guide.pdf][guide] | the lab report: how each tool works, methods, all results, commands |
| [docs/findings.md][findings] | the findings log, experiment by experiment |
| [docs/tour.md][tour] | a guided walk through the lab with the VS Code buttons |
| [docs/lab.md][lab-doc] | using netlab and writing your own topology |
| [docs/algorithms.md][algorithms] | classic, Paris and MDA traceroute |
| [docs/website.md][website-doc] | the website and its lab server |
| [docs/reading-list.md][reading] | papers |

### Working on libparistraceroute

The submodule tracks upstream `master`. Its algorithms are in
`third_party/libparistraceroute/libparistraceroute/algorithms/` (`traceroute.c` and `mda/`).
After editing, `make build` rebuilds it into `.prefix/` and the lab uses the new build. To keep
your changes, push them to a fork and point the submodule at it.

## Contribution

Work on a branch, run `make test` before you push, and open a pull request. Record what an
experiment teaches in [docs/findings.md][findings]. To add an experiment, copy
`experiments/_template/` to `experiments/NN-name/` and edit its `run.sh`. If something in this
README is missing or wrong, open an issue.

## Acknowledgement

The project builds on Yarrp by Robert Beverly; Paris traceroute, designed by Brice Augustin and
colleagues, in its libparistraceroute implementation by Jordan Augé, Marc-Olivier Buob and Ines
Ribeiro; and Dublin traceroute by Andrea Barberio ([dublin-traceroute.net][dublin-site]).
Their source code is included unchanged as submodules in `third_party/`.

## License

The project's own code and documentation are released under the MIT License; see
[LICENSE](LICENSE). The tools in `third_party/` are separate projects under their own licenses
(libparistraceroute is LGPL-3.0; Yarrp and Dublin traceroute are BSD-licensed).

## Citation

The paper this project replicates:

```bibtex
@inproceedings{beverly2016yarrp,
  author    = {Robert Beverly},
  title     = {Yarrp'ing the Internet: Randomized High-Speed Active Topology Discovery},
  booktitle = {Proceedings of the 2016 Internet Measurement Conference (IMC)},
  pages     = {413--420},
  year      = {2016},
  doi       = {10.1145/2987443.2987479}
}
```

## Contact

Open an issue in this repository for questions about the code, the experiments or the report.
