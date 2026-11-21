# Tour: understand it by clicking

Every step below uses one button from the row at the bottom-left of the VS Code window
(the status bar). Each button asks what it needs (which network, which tool), then runs
in the terminal panel. Nothing here needs sudo or touches your real network.

No buttons? Install the recommended extension **VsCode Action Buttons**
(`seunlanlege.action-buttons`), or use **Terminal > Run Task...**, which lists the same actions.
Press `Ctrl+Shift+V` to read this file as a formatted page.

| Button | What it does | Runs |
|---|---|---|
| Tour | opens this page | |
| Topology | prints a lab network: diagram, nodes, addresses, routes | `bin/netlab show TOPO` |
| Trace | runs one traceroute tool in a lab and checks it against the truth | `bin/netlab run TOPO -n src -- tracelab trace -t TOOL dst` |
| Compare | classic, Paris, Dublin, Yarrp and MDA on the same lab, one after the other | the same, six tools |
| Probes | every probe's ports and which router answered | `scripts/show-probes.sh TOPO` |
| Lab shell | interactive shell inside a lab | `bin/netlab shell TOPO` |
| Experiment | repeats traces many times and prints a statistics table | `experiments/NN-name/run.sh` |
| Tests | runs the test suite | `make test` |

## The idea in four sentences

Traceroute finds the routers on a path by sending probes that expire after 1, 2, 3, ... hops
and noting who reports each expiry. Many routers are **load balancers**: they spread traffic
over several paths, usually choosing by hashing each packet's addresses and ports (its **flow
identifier**). Classic traceroute changes the destination port on every probe, so its probes
can take different paths, and the output glues pieces of different paths into a route that
does not exist. Paris traceroute keeps the ports fixed, and MDA varies them on purpose to map
every path.

## 1. Look at the network: **Topology** > `unequal-diamond`

```
                .- a ------.
  src - lb -<               >- m - dst
                '- b - c --'
```

`lb` is the load balancer. Counting from `src`, the top path is `lb, a, m, dst` (4 hops) and
the bottom path is `lb, b, c, m, dst` (5 hops). That difference in length is what
produces the classic failure. This printout is the **ground truth**: we built the network,
so we know the right answer. The definition is [lab/topologies/unequal-diamond.toml](../lab/topologies/unequal-diamond.toml).

## 2. Watch classic traceroute get it wrong: **Trace** > `unequal-diamond` > `traceroute`

Read the output hop by hop. Typical result:

```
 3  m (10.0.4.2)  c (10.0.5.2)
 4  m (10.0.4.2)  dst (10.0.7.2)
  ! loop: m at hops 3 and 4
  ! FALSE LINK (not in topology): b -> m
```

`m` appears at hop 3 (via the short path) and again at hop 4 (via the long path). It looks like
a routing loop; there is none. Lines starting with `!` are tracelab comparing the output with
the ground truth. Run it a few times: each run builds a fresh lab with a new hash seed, so the
exact output changes and sometimes classic gets lucky.

## 3. See why: **Probes** > `unequal-diamond`

This lists every probe with its ports and the router that answered. In the classic half the
destination port goes up by one per probe, and within one hop the answers come from different
routers. In the Paris half the ports never change and each hop has exactly one router.
That is the whole trick.

## 4. Watch Paris fix it: **Trace** > `unequal-diamond` > `paris-traceroute`

One clean path, no `!` lines. Note what it does not tell you: the other branch exists.

## 5. Find all the paths: **Compare** > `unequal-diamond`

Runs classic, Paris and MDA in the same lab. MDA sends many more probes per hop, deliberately
using different flow identifiers, and prints the `link X -> Y` lines it inferred. Its
`! diamond` lines are correct discoveries here, not errors. Try **Compare** on `wide-diamond`
(four parallel paths) to see MDA keep probing until it is confident it has found them all.

## 6. Where Paris stops helping: **Compare** > `diamond-per-packet`

This balancer picks a path at random for every packet and ignores the flow identifier, so
fixed ports no longer pin the path.

## 7. Measure it properly: **Experiment** > `01 loops` > `20`

One trace is an anecdote. An experiment repeats the trace N times per tool and prints a table:

| Column | Meaning |
|---|---|
| loops % | traces where a router shows up at two consecutive hops |
| diamonds % | traces where one hop shows two or more routers |
| false-link % | traces implying a link that is not in the real network |
| routers/trace | how many of the real routers one trace found |

Expect classic tools to show loops and false links on `unequal-diamond`, Paris tools 0%, and
no anomalies from anyone on `line` (the control network with no balancer).
Running an experiment rewrites its tables in `results/`, which git tracks: the committed
ones used 100 runs, so `git checkout results/` puts them back if you only wanted a quick look.
The four experiments and their questions are listed in [experiments/README.md](../experiments/README.md),
and what we concluded from them is in [findings.md](findings.md).

## 8. Poke around yourself: **Lab shell** > any network

You get a shell inside the lab. `ns NODE COMMAND` runs a command on a node:

```bash
ns src traceroute -n dst          # classic, from the source host
ns src paris-traceroute -n dst    # Paris
ns src paris-traceroute -a mda dst
ns lb ip route                    # the load balancer's routing table: two next hops
ns src ping -c 2 dst
exit                              # tears the lab down
```

## 9. The team's three tools: **Compare** > `unequal-diamond`

Besides classic and Paris this runs **Dublin traceroute** (one flow, then 20 flows) and
**Yarrp**. Things to notice:

- `dublin` and `yarrp-udp` behave like Paris: one real path, no `!` lines. Both keep the
  flow identifier fixed, which is the Paris idea.
- `dublin-multi` sends 20 flows, each a Paris path, and merges them: it finds both branches,
  like MDA. Its `! diamond` lines are discoveries.
- Yarrp sends its probes in **random TTL order** and never waits for a reply before sending
  the next, so it cannot stop at the destination: it always sends all 32 TTLs. Use **Trace**
  with `yarrp-tcp` or `yarrp-icmp`: the destination never appears, because Yarrp only
  records "TTL expired" replies.

For numbers rather than one run: **Experiment** > `05 three tools` (about 10 minutes).

## 10. Behind a NAT: **Trace** > `nat` > `paris-traceroute-tcp`

`nat` puts the source behind a NAT router, like a home network or WSL2. Paris with TCP
probes sees only the NAT box at hop 1 and stars after it. Now try `yarrp-tcp` or `dublin`
on the same network: they see everything. The reason is in [findings.md](findings.md)
(experiment 06): Paris's TCP probes have no TCP flags, so the NAT refuses to translate them.

## Reading the code

Start with these, in this order:

1. [src/tracelab/probing.py](../src/tracelab/probing.py): `classic`, `paris` and `mda` are
   short functions; the only difference between them is which flow id each probe gets.
2. [src/tracelab/anomalies.py](../src/tracelab/anomalies.py): how loops, diamonds and false
   links are detected. [parsers.py](../src/tracelab/parsers.py) turns each tool's output
   (traceroute text, Dublin's `trace.json`, Yarrp's `.yrp`) into the same trace format, and
   `run_dublin` / `run_yarrp` in [cli.py](../src/tracelab/cli.py) show exactly how each tool is run.
3. [src/tracelab/netlab.py](../src/tracelab/netlab.py): how a topology file becomes network
   namespaces. `bin/netlab show diamond --commands` prints the exact `ip`/`nft` commands.
4. [algorithms.md](algorithms.md) for the theory, [lab.md](lab.md) for writing your own topology.

The **Testing** panel (flask icon in the left bar) lists the unit tests with a run button
next to each one; they are small, readable examples of every function.

## The team's 12 metrics: **Evaluate**, **Report**, **Dashboard**

Three buttons cover the evaluation framework (experiment 07):

| Button | What it does | Time |
|---|---|---|
| Evaluate | Starts the `internet-sim` lab, runs Paris, Dublin and Yarrp over 43 targets (3 runs each), computes the metrics, opens the dashboard | about 5 min |
| Report | Recomputes the metrics, graphs and dashboard from the saved runs in `data/raw/07-evaluation`, without probing again | seconds |
| Dashboard | Opens [results/07-evaluation/dashboard.html](../results/07-evaluation/dashboard.html) in the browser | instant |

The dashboard has one button per metric. Click one to see a chart, what it measures, how it
is computed, how to read the numbers, and every run's value. Metric 12 lists each path that
changed between runs, hop by hop. The bottom of the page repeats these steps with the exact
terminal commands, including how to run the same evaluation on a real network.

## Changing the buttons

Buttons are defined in [.vscode/settings.json](../.vscode/settings.json) under `actionButtons`;
each runs a task from [.vscode/tasks.json](../.vscode/tasks.json). The same list is repeated in
`Project-Traceroute.code-workspace` for when the workspace file is opened; change both. To add one, add a task, then
copy a button entry and change its `name` and the task label in `args`.

## Known limit on this kind of machine

`tcpdump` is confined by AppArmor on Ubuntu and does not work inside the lab (it captures
nothing and ignores being stopped). Use the **Probes** button to see per-probe ports instead.
