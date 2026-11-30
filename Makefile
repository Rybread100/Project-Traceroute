# Project-Traceroute workspace. `make help` lists the targets.
SHELL := /bin/bash
RUNS ?= 100
TOPO ?= unequal-diamond
EXPERIMENTS := $(sort $(filter-out experiments/_template/run.sh,$(wildcard experiments/*/run.sh)))

.PHONY: help setup build build-paris build-tools test doctor lab topologies experiments clean distclean

help:            ## show this help
	@grep -hE '^[a-zA-Z0-9_%-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

setup:           ## first-time setup: check tools, build Paris/Dublin/Yarrp, run tests
	scripts/bootstrap.sh

build:           ## (re)build Paris, Dublin and Yarrp from third_party/ into .prefix/
	scripts/build-libparistraceroute.sh
	scripts/build-tools.sh

build-paris:     ## rebuild only libparistraceroute / paris-traceroute
	scripts/build-libparistraceroute.sh

build-tools:     ## rebuild only Dublin traceroute and Yarrp
	scripts/build-tools.sh

test:            ## run the test suite (includes live-lab tests when namespaces work)
	python3 -m unittest discover -s tests -t .

doctor:          ## show which tools are available
	@for t in gcc autoreconf libtoolize unshare ip nft traceroute tcpdump tshark mtr dot gh; do \
	  printf '  %-12s %s\n' $$t "$$(command -v $$t || echo MISSING)"; done
	@for t in paris-traceroute dublin-traceroute yarrp yarrp-lab; do \
	  printf '  %-12s %s\n' $$t "$$(ls .prefix/bin/$$t 2>/dev/null || echo 'MISSING (make build)')"; done
	@printf '  %-12s %s\n' userns "$$(unshare -Urnm true 2>/dev/null && echo ok || echo UNAVAILABLE)"

topologies:      ## list lab topologies
	@bin/netlab list

lab:             ## interactive shell inside a lab: make lab TOPO=diamond
	bin/netlab shell $(TOPO)

experiments:     ## run every experiment: make experiments RUNS=200
	@for e in $(EXPERIMENTS); do RUNS=$(RUNS) $$e || exit 1; done

exp-%:           ## run one experiment by number: make exp-01
	RUNS=$(RUNS) experiments/$*-*/run.sh

clean:           ## remove build products and caches (keeps data and results)
	rm -rf build .prefix
	find . -name __pycache__ -not -path './third_party/*' -prune -exec rm -rf {} +

distclean: clean ## also remove raw measurement data
	rm -rf data/raw/*/
