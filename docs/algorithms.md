# Algorithms

All three algorithms send TTL-limited probes and read the ICMP errors that come back.
They differ only in how they choose each probe's **flow identifier**, the header fields
a load balancer hashes to pick a next hop (addresses, protocol, ports).

## Classic traceroute

Each probe needs a unique tag so replies can be matched. Classic UDP traceroute uses the
destination port as that tag, incrementing it per probe. The port is part of the flow
identifier, so a per-flow load balancer may send consecutive probes down different paths.
The output then stitches hops from different paths into one route that may not exist:

- unequal path lengths: the same router answers at two consecutive TTLs (a **loop**);
- equal lengths: hop *i* from one branch next to hop *i+1* from another (a **false link**),
  and several addresses per hop (a **diamond**).

`tracelab-classic` (`probing.classic`) and system `traceroute` behave this way.

## Paris traceroute

Keep the flow identifier constant for the whole trace, and move the per-probe tag to a field
that load balancers do not hash but that still appears in the first 8 transport bytes quoted
back in ICMP errors: for UDP, the **checksum**. The payload is chosen so that the checksum
comes out equal to the tag and is still valid. `probing.udp_segment` implements this; the unit
tests verify the checksum for 2000 random header combinations.

All probes follow one path, so loops, cycles and diamonds caused by per-flow balancing
disappear. What Paris cannot fix: **per-packet** balancing (the flow id is ignored), and it
shows only one of the available paths.

`tracelab-paris` (`probing.paris`) and upstream `paris-traceroute`.

## MDA: Multipath Detection Algorithm

Turn the weakness into a feature: vary the flow id deliberately to enumerate all next hops
of each hop, and stop when confident none was missed. After seeing *k* interfaces, send
probes until *n_k* in total have revealed nothing new, where *n_k* bounds the probability
of missing a (k+1)-th interface by α:

    n_k = ceil( ln(α/(k+1)) / ln(k/(k+1)) )        α = 0.05:  6, 11, 16, 21, 27, 33, ...

(`probing.stopping_point`; a union bound, matching the published table for small k.)
Reusing the same flow id at consecutive TTLs gives links: under per-flow balancing a flow
follows one path, so its reply at TTL *h* and at *h+1* are adjacent routers.

`tracelab-mda` (`probing.mda`) is a **hop-level** simplification: the stopping rule is applied
to each hop as a whole, not to the successors of each individual interface (no "node
control"). It is exact with one load balancer per hop and can under-probe when several
balancers sit at the same hop. It is close to MDA-Lite without the meshing test. Upstream
`paris-traceroute -a mda` implements the full algorithm; comparing the two on harder
topologies is an open task (see findings).

## Reading the anomaly columns

`tracelab analyze` reports, per tool, the share of traces showing each signature
(definitions in `src/tracelab/anomalies.py`, after Augustin et al. 2006):

| Column | Meaning |
|---|---|
| loops % | an address at two consecutive hops |
| cycles % | an address at two non-adjacent hops with another address between |
| diamonds % | a hop with two or more addresses and responding hops on both sides |
| false-link % | lab only: traces that imply a link between routers that are not adjacent |
| routers/trace, routers (union) | lab only: coverage of the true topology per trace, and over all traces |

For MDA a diamond is a correct discovery, not an artefact; loops are counted only as
self-links. Links are inferred per flow when flow ids are known, otherwise by pairing the
k-th probe of consecutive hops, the way a traceroute table is normally read.
