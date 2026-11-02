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
