SHELL := /bin/bash
.PHONY: repair support model thresholds regression demo report proxy test verify linux-check package-check infra-check ci
.DEFAULT_GOAL := verify

demo:
	@python3 scripts/drill.py

test:
	@python3 -m unittest discover -s tests -v
	@bash scripts/inspect.sh

verify: test report repair support
	@set -eu; tmp=$$(mktemp); trap 'rm -f "$$tmp"' EXIT; \
	python3 scripts/drill.py > "$$tmp"; diff -u evidence/local.csv "$$tmp"; \
	echo 'PASS all 24 HTTP requests matched evidence/local.csv'

linux-check:
	@bash -n linux/restore.sh
	@bash -n tests/bundle.sh
	@shellcheck linux/restore.sh tests/bundle.sh scripts/inspect.sh
	@systemd-analyze verify "$$PWD/linux/recovery.service"
	@echo 'PASS ShellCheck and systemd unit syntax'

package-check:
	terraform -chdir=infra/modules/bootstrap init -backend=false -input=false
	terraform -chdir=infra/modules/bootstrap validate
	terraform -chdir=infra/modules/bootstrap test
	bash tests/bundle.sh
	python3 -m scripts.regression

infra-check:
	terraform -chdir=infra fmt -recursive -check -diff
	terraform -chdir=infra init -backend=false -input=false -lockfile=readonly
	terraform -chdir=infra validate
	terraform -chdir=infra test

ci: verify linux-check package-check infra-check

report:
	@python3 -m scripts.report --check
	@python3 -m scripts.report evidence/recheck.csv --check
	@python3 -m scripts.thresholds --read evidence/thresholds.csv

RUNS ?= 5
proxy:
	@command -v haproxy >/dev/null || { echo 'HAProxy is required for make proxy' >&2; exit 1; }
	@mkdir -p private
	@python3 -m scripts.proxy --runs "$(RUNS)" > private/requests.csv
	@python3 -m scripts.report private/requests.csv --check

repair:
	@python3 -m scripts.repair_drill

support:
	@python3 -m scripts.support

model:
	@python3 model/demo.py

thresholds:
	@python3 -m scripts.thresholds --runs "$(RUNS)"

regression:
	@python3 -m scripts.regression
