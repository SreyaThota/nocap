# Sample sources

Official test files, plus four ZUGFeRD 2.1 sample PDFs from a public corpus where no official
file exists (see `zugferd/`). No real invoices, no personal data.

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

## `zugferd/`: ZUGFeRD / Factur-X samples (downloaded, not committed)

These files are **not in the repo**. FeRD publishes its samples without a licence or terms of
use, so this public repo must not redistribute them. `zugferd/manifest.json` pins every file
by URL + SHA-256, and `zugferd/fetch.py` (standard library only) downloads them into
`zugferd/files/`, which is git-ignored:

    python data/samples/zugferd/fetch.py          # or: make samples
    python data/samples/zugferd/fetch.py --check  # offline: are all files there and unchanged?

A download whose checksum differs is rejected and never lands in `files/`.

| Source | What | Pinned by | Licence |
|---|---|---|---|
| FeRD (Forum elektronische Rechnung Deutschland, at AWV e.V.), release `Beispiele_Bereitstellung_ZF_2_5_2_22_09_2026` on https://awv-git.de/outreach/examples | ZUGFeRD 2.5.2 sample package, 22 Sep 2026: 53 invoices as PDF + the same XML next to each (BASIC 3, EN 16931 25, EXTENDED 25), FeRD's own validation reports, `Liste_der_Beispielrechnungen.md` | Release asset zip, SHA-256 `2471cb1177f371cf54d0479f12c1d6df4afcee58f5a52eaa1d52e5eea04689f4` (5,865,776 bytes) | None stated (zip, GitLab project and ferd-net.de say nothing) |
| https://github.com/ZUGFeRD/corpus, commit `02d4b5684738cb2d9faac2cec6599dc0e86c16d5`, folder `ZUGFeRDv2/correct/symtrax/Beispiele/` | 2 MINIMUM + 2 BASIC-WL PDFs (ZUGFeRD 2.1): `zugferd_2p1_MINIMUM_Rechnung`, `_MINIMUM_Buchungshilfe`, `_BASIC-WL_Einfach`, `_BASIC-WL_Buchungshilfe` | Raw URL at that commit + SHA-256 per file (in the manifest) | Repo: Apache-2.0. The files themselves carry no licence of their own |

Why the corpus: the FeRD 2.5.2 package has **no MINIMUM and no BASIC-WL samples**, and NoCap
must recognise exactly those two profiles to say "not a valid e-invoice" (PROBLEM.md). From the
corpus only these four files are taken: they sit under `correct/` (the corpus README: files
readers "should understand"), their names match the sample names of FeRD's ZUGFeRD 2.1 package,
and their content is placeholder data ("Lieferant GmbH", "Kunden AG Mitte"). Nothing the
corpus describes as real invoices is used.

### Expected content (checked by `tests/test_zugferd_samples.py`)

Every PDF embeds a CII invoice whose `GuidelineSpecifiedDocumentContextParameter` ID matches
its folder: `urn:factur-x.eu:1p0:minimum` (MINIMUM), `urn:factur-x.eu:1p0:basicwl` (BASIC-WL),
`urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic` (BASIC),
`urn:cen.eu:en16931:2017` (EN 16931),
`urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended` (EXTENDED).
For the FeRD package, the XML next to each PDF declares the same ID. The download-dependent
tests skip if the files are missing; with `NOCAP_REQUIRE_SAMPLES=1` (CI) they fail instead.

## Updating

When the validator configuration in `validator/Dockerfile` moves to a new release, take the
test-suite release with the same date, replace `xrechnung/`, regenerate `SHA256SUMS`
(`sha256sum` over every `*.xml`, relative paths), and update this file and the tolerated-error
list in `tests/test_samples.py` from the new reports.
