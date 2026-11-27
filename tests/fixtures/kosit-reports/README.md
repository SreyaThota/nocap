# KoSIT reports used by tests/test_kosit.py

Real, unedited XML reports written by the pinned validator image
`nocap-validator:1.6.3-xr3.0.2-2026-08-31` (validator/) on 2026-11-27, so the parser is tested
offline against KoSIT's actual output, not a hand-written imitation.

| Report | Input file | Why it is here |
|---|---|---|
| 05.01a-INVOICE_ubl-report.xml | Official KoSIT sample `data/samples/xrechnung/extension/05.01a-INVOICE_ubl.xml` (branch be/P0-06) | accept with a tolerated error, a warning and an information |
| ubl-no-buyer-reference-report.xml | `data/broken/ubl-no-buyer-reference.xml` (be/P0-08, synthetic) | reject, business rule BR-DE-15 |
| cii-no-seller-vat-id-report.xml | `data/broken/cii-no-seller-vat-id.xml` (be/P0-08, synthetic) | reject, CII, repeated rule id |
| ubl-german-date-format-report.xml | `data/broken/ubl-german-date-format.xml` (be/P0-08, synthetic) | reject, schema error with line number |
| ubl-truncated-report.xml | `data/broken/ubl-truncated.xml` (be/P0-08, synthetic) | not well-formed XML, no scenario |
| not-an-invoice-report.xml | `data/broken/not-an-invoice.xml` (be/P0-08, synthetic) | well-formed, but no XRechnung scenario |

Regenerate: run `validator/validate.ps1 -File <input>` (or `make validate FILE=<input>`) and copy
`validator/out/<name>-report.xml` here. If the validator or configuration version changes, regenerate
all of them and update the expectations in tests/test_kosit.py.
