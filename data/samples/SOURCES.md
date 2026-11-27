# Sample sources

Official test files only. No real invoices, no personal data.

## `xrechnung/`: KoSIT XRechnung test suite

| | |
|---|---|
| Publisher | KoSIT (Koordinierungsstelle für IT-Standards) |
| Repository | https://github.com/itplr-kosit/xrechnung-testsuite |
| Release | `v2026-08-31` (commit `44c3905c69ca236aa3b94c04be1b7e9bd066ba03`), "compatible with XRechnung 3.0" |
| Archive | `xrechnung-3.0.2-testsuite-2026-08-31.zip`, SHA-256 `1e81ef7563e0fa04c0e0b0631318a7e0843a3c0beb57d83ef95ac0c4a095e3d7` (matches the digest GitHub publishes for the release asset) |
| Licence | Apache-2.0, copy in `xrechnung/LICENSE` (taken from the same commit; the archive has none) |
| Matches | the validator configuration pinned in `validator/Dockerfile` (same release date, 2026-08-31) |

Copied unchanged from the archive's `instances/` folder, plus `test-overview.md` (KoSIT's
description of every test case). `data/.gitattributes` turns off line-ending conversion so the
files stay byte-identical (they use CRLF); `xrechnung/SHA256SUMS` records every file's checksum.

| Folder | Files | What it is (from KoSIT's `doc/development.md`) |
|---|---|---|
| `standard/` | 66 (33 UBL + 33 CII) | Anonymised real-world business cases, XRechnung CIUS |
| `extension/` | 6 (5 UBL + 1 CII) | Business cases using the XRechnung Extension |
| `technical-cases/cius/` | 12 | Technically valid, not from real cases, "might be semantically inconsistent" |
| `technical-cases/cvd/` | 2 | Technical cases for the CVD (clean vehicles directive) profile |

The data inside is placeholder data (e.g. `[Seller name]`, dummy IBAN `DE79000000001234567890`).

### Expected result

All 86 files are ACCEPTABLE with the pinned validator (checked by `tests/test_samples.py`).
Four of them still report error-level rules that KoSIT tolerates in the extension and CVD
scenarios. The report says: "Es ist nicht konform zu den formalen Vorgaben … Es wird empfohlen
das Dokument anzunehmen und zu verarbeiten, da die vorhandenen Fehler derzeit toleriert werden."

| File | Tolerated error rules |
|---|---|
| `extension/04.05a-INVOICE_uncefact.xml` | BR-CL-10, BR-CL-21 |
| `extension/05.01a-INVOICE_ubl.xml` | BR-CO-16 |
| `technical-cases/cvd/02.01a-cvd_INVOICE_ubl.xml` | BR-CL-13 |
| `technical-cases/cvd/02.01a-cvd_INVOICE_uncefact.xml` | BR-CL-13 |

So "the report contains errors" and "KoSIT rejects the file" are not the same thing. The
validation service must read KoSIT's assessment (`rep:accept` / `rep:reject`), not count errors.

Warnings and information messages also appear (BR-DE-TMP-32 on 36 files, CII-SR-475/476,
UBL-CR-470, UBL-CR-646); none affect acceptance.

## Updating

When the validator configuration in `validator/Dockerfile` moves to a new release, take the
test-suite release with the same date, replace `xrechnung/`, regenerate `SHA256SUMS`
(`sha256sum` over every `*.xml`, relative paths), and update this file and the tolerated-error
list in `tests/test_samples.py` from the new reports.
