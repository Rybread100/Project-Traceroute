# Reading list

Core (the results this project reproduces):

1. B. Augustin, X. Cuvellier, B. Orgogozo, F. Viger, T. Friedman, M. Latapy, C. Magnien, R. Teixeira.
   *Avoiding traceroute anomalies with Paris traceroute.* IMC 2006. Loops, cycles, diamonds and the constant flow identifier.
2. B. Augustin, T. Friedman, R. Teixeira. *Measuring load-balanced paths in the Internet.* IMC 2007.
   How common per-flow, per-packet and per-destination balancing are.
3. B. Augustin, T. Friedman, R. Teixeira. *Multipath tracing with Paris traceroute.* E2EMON 2007. First description of the MDA.
4. D. Veitch, B. Augustin, R. Teixeira, T. Friedman. *Failure control in multipath route tracing.* INFOCOM 2009.
   The stopping rule and its failure probability.
5. K. Vermeulen, S. Strowes, O. Fourmaux, T. Friedman. *Multilevel MDA-Lite Paris traceroute.* IMC 2018.
   Cheaper MDA and router-level views.

Background and related tools:

- F. Viger et al. *Detection, understanding, and prevention of traceroute measurement artifacts.* Computer Networks, 2008. Journal version of (1).
- B. Donnet, P. Raoult, T. Friedman, M. Crovella. *Efficient algorithms for large-scale topology discovery.* SIGMETRICS 2005. Doubletree.
- M. Luckie. *Scamper: a scalable and extensible packet prober for active measurement of the Internet.* IMC 2010.
- R. Beverly. *Yarrp'ing the Internet: randomized high-speed active topology discovery.* IMC 2016.
- K. Vermeulen et al. *Diamond-Miner: comprehensive discovery of the Internet's topology diamonds.* NSDI 2020.
- Y. Huang, M. Rabinovich, R. Al-Dalky. *FlashRoute: efficient traceroute on a massive scale.* IMC 2020.

Code:

- libparistraceroute: `third_party/libparistraceroute`, wiki at https://github.com/libparistraceroute/libparistraceroute/wiki
