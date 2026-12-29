# Root entry points. Each target delegates to the folder that owns the real recipe.
# Usage:  make validate FILE=validator/fixtures/01.01a-INVOICE_ubl.xml
# FILE may be relative to the repo root; it is made absolute before handing it on,
# because validator/Makefile runs in validator/ and mounts the file's folder into Docker.
# Windows without make: powershell -ExecutionPolicy Bypass -File .\validator\validate.ps1 -File <path>
#
# make samples   downloads the pinned ZUGFeRD samples (not committed; see data/samples/SOURCES.md).
#                Windows without make: python data\samples\zugferd\fetch.py
#
# make venv      .venv with exactly the locked packages (hash-checked) from backend/requirements-dev.lock
# make lint      ruff check + ruff format --check (from .venv)
# make types     mypy --strict on backend/ (from .venv)
# make test      every test, as CI runs them (tests/ci.py). Docker must be running.
# make test-fast the quick local run: tests marked @slow are left to CI. Under 3 minutes.
#                Windows without make: .venv\Scripts\python tests\ci.py --fast
# make cost-report LOG=app.log   sums the Claude cost lines in a log (USD, tokens, latency; nocap.cost_report)
# make eval      scores the explanation references (self-check) and every recording in data/eval/recorded/,
#                offline, no API (nocap.evaluation). Recording a model is a manual, paid step:
#                ANTHROPIC_API_KEY=... NOCAP_MODEL=... python -m nocap.evaluation record --max-usd N OUT.json
#                Then the model comparison's offline self-test with fake models (nocap.compare; docs/COMPARE_RUN.md).
#                (from backend/; step by step in docs/FIRST_RUN.md)
# make lock      regenerate both lock files after editing backend/pyproject.toml. Runs pip-compile
#                inside the pinned Python 3.12 image, so the pins match CI, not the laptop's Python.
#                pip-compile keeps every pin that is already in a lock, so this alone updates nothing:
#                make lock UPGRADE=all            every package to its newest allowed version
#                make lock UPGRADE="anthropic"    only the named packages (and what they need)
#                Step by step, also for Windows without make: backend/README.md

PYTHON_IMAGE := python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b
PIP_TOOLS    := pip-tools==7.7.0
COMPILE      := pip-compile -q --strip-extras --generate-hashes --allow-unsafe
UPGRADE      :=
UPGRADE_ARGS := $(if $(filter all,$(UPGRADE)),--upgrade,$(foreach p,$(UPGRADE),--upgrade-package $(p)))

.PHONY: validate validator-image samples venv lint types test test-fast lock cost-report eval

validate:
	@test -n "$(FILE)" || (echo "usage: make validate FILE=path/to/invoice.xml" && exit 2)
	$(MAKE) -C validator validate FILE="$(abspath $(FILE))"

validator-image:
	$(MAKE) -C validator build

samples:
	python3 data/samples/zugferd/fetch.py

venv:
	python3 -m venv .venv
	.venv/bin/pip install -q --require-hashes --no-deps -r backend/requirements-dev.lock

lint:
	.venv/bin/ruff check --config backend/pyproject.toml .
	.venv/bin/ruff format --config backend/pyproject.toml --check .

types:
	cd backend && ../.venv/bin/mypy

test:
	.venv/bin/python tests/ci.py

test-fast:
	.venv/bin/python tests/ci.py --fast

cost-report:
	@test -n "$(LOG)" || (echo "usage: make cost-report LOG=path/to/app.log" && exit 2)
	cd backend && ../.venv/bin/python -m nocap.cost_report "$(abspath $(LOG))"

eval:
	cd backend && ../.venv/bin/python -m nocap.evaluation
	cd backend && ../.venv/bin/python -m nocap.compare selftest

lock:
	docker run --rm -v "$(CURDIR)/backend":/src -w /src $(PYTHON_IMAGE) sh -c '\
		pip install -q --root-user-action=ignore "$(PIP_TOOLS)" && \
		$(COMPILE) $(UPGRADE_ARGS) -o requirements.lock pyproject.toml && \
		$(COMPILE) $(UPGRADE_ARGS) --extra dev -o requirements-dev.lock pyproject.toml'
