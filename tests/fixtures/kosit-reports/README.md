# KoSIT reports used by tests/test_kosit.py

Real, unedited XML reports written by the pinned validator image
`nocap-validator:1.6.3-xr3.0.2-2026-08-31` (validator/) on 2026-11-27, so the parser is tested
offline against KoSIT's actual output, not a hand-written imitation.

| Report | Input file | Why it is here |
|---|---|---|
| 01.01a-INVOICE_ubl-report.xml | Official KoSIT sample `data/samples/xrechnung/standard/01.01a-INVOICE_ubl.xml`, recorded 2026-11-29 | accept with one information only (contract example result-valid.json) |
| 01.07a-INVOICE_ubl-report.xml | Official KoSIT sample `data/samples/xrechnung/standard/01.07a-INVOICE_ubl.xml`, recorded 2026-11-29 | accept with no findings, but payment was due 2016-08-14 (contract example result-valid-with-hints.json: green with a hint) |
| 05.01a-INVOICE_ubl-report.xml | Official KoSIT sample `data/samples/xrechnung/extension/05.01a-INVOICE_ubl.xml` (branch be/P0-06) | accept with a tolerated error, a warning and an information |
| ubl-no-buyer-reference-report.xml | `data/broken/ubl-no-buyer-reference.xml` (be/P0-08, synthetic) | reject, business rule BR-DE-15 |
| cii-no-seller-vat-id-report.xml | `data/broken/cii-no-seller-vat-id.xml` (be/P0-08, synthetic) | reject, CII, repeated rule id |
| ubl-german-date-format-report.xml | `data/broken/ubl-german-date-format.xml` (be/P0-08, synthetic) | reject, schema error with line number |
| ubl-no-seller-city-report.xml | `data/broken/ubl-no-seller-city.xml` (synthetic), recorded 2026-12-02 | reject, VAT-relevant BR-DE-3 (docs/DEMO.md, tests/test_demo.py) |
| ubl-truncated-report.xml | `data/broken/ubl-truncated.xml` (be/P0-08, synthetic) | not well-formed XML, no scenario |
| not-an-invoice-report.xml | `data/broken/not-an-invoice.xml` (be/P0-08, synthetic) | well-formed, but no XRechnung scenario |

Regenerate: run `powershell -ExecutionPolicy Bypass -File .\validator\validate.ps1 -File <input>` (or `make validate FILE=<input>`) and copy
`validator/out/<name>-report.xml` here. If the validator or configuration version changes, regenerate
all of them and update the expectations in tests/test_kosit.py.
tests/test_example_sources.py builds the contract examples' `validation` and `findings` from these
reports and, with Docker, checks each one against a fresh run.
