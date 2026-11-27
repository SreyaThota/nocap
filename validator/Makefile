# Usage (from repo root):  make -C validator validate FILE=$(pwd)/validator/fixtures/01.01a-INVOICE_ubl.xml
# Reports land in validator/out/<name>-report.xml and -report.html.
IMAGE ?= nocap-validator:1.6.3-xr3.0.2-2026-08-31
OUT   ?= $(CURDIR)/out

.PHONY: build validate

build:
	docker build -t $(IMAGE) .

validate: build
	@test -n "$(FILE)" || (echo "usage: make validate FILE=/absolute/path/invoice.xml" && exit 2)
	@# The container's user (uid 10001) must be able to write the reports here (Linux checks this).
	@mkdir -p $(OUT) && chmod 777 $(OUT)
	docker run --rm --network none --read-only --tmpfs /tmp --tmpfs /jansi:exec,size=4m\
		-v "$(abspath $(dir $(FILE)))":/in:ro -v "$(OUT)":/out \
		$(IMAGE) "/in/$(notdir $(FILE))"
