# Root entry points. Each target delegates to the folder that owns the real recipe.
# Usage:  make validate FILE=validator/fixtures/01.01a-INVOICE_ubl.xml
# FILE may be relative to the repo root; it is made absolute before handing it on,
# because validator/Makefile runs in validator/ and mounts the file's folder into Docker.
# Windows without make: .\validator\validate.ps1 -File <path>
#
# make samples   downloads the pinned ZUGFeRD samples (not committed; see data/samples/SOURCES.md).
#                Windows without make: python data\samples\zugferd\fetch.py

.PHONY: validate validator-image samples

validate:
	@test -n "$(FILE)" || (echo "usage: make validate FILE=path/to/invoice.xml" && exit 2)
	$(MAKE) -C validator validate FILE="$(abspath $(FILE))"

validator-image:
	$(MAKE) -C validator build

samples:
	python3 data/samples/zugferd/fetch.py
