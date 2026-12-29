# Datasheet: the Phase H upload-classifier data

Built by `ml/dataset.py` into `ml/data/index.csv` on 29 Dec 2026. **No real customer invoices, no
personal data**: every file is a public sample, NoCap's own broken copy of one, or made from one
here.

## What a row is
One file, its label (what kind of upload it is), its origin group (files made from the same
template) and its SHA-256. Files with identical bytes are kept once.

## Sources and licences

| Source | Files | Licence | In git? |
|---|---|---|---|
| KoSIT XRechnung samples, `data/samples/xrechnung` | UBL and CII XML | Apache-2.0 (`data/samples/xrechnung/LICENSE`) | yes |
| NoCap broken files, `data/broken` (frozen) | KoSIT samples with one mistake, 8 ZUGFeRD PDFs, 1 synthetic non-invoice | derived from the KoSIT samples | yes |
| FeRD ZUGFeRD 2.5.2 package | BASIC, EN 16931, EXTENDED PDFs, their validation-report PDFs, attachment PDFs | **none given**: not redistributed (`data/samples/SOURCES.md`) | no, fetched by `data/samples/zugferd/fetch.py` |
| ZUGFeRD corpus (GitHub, pinned commit) | 2 MINIMUM, 2 BASIC-WL PDFs | repo Apache-2.0, files carry none | no, fetched |
| Generated here, `ml/data/generated` | each FeRD/corpus invoice PDF with its embedded XML removed | made from the FeRD files, so not redistributed either | no (git-ignored) |

Only `ml/data/index.csv` (paths, labels, groups, hashes) is committed; it contains no invoice
content.

## How labels are set
From where a file comes from: the KoSIT file name suffix (`_ubl` / `_uncefact`), the FeRD profile
folder, the broken-file recipe, and "generated without XML". FeRD validation reports and
attachments are labelled `not-an-invoice`. **Labels never come from `nocap.formats`**, because the
rules are one of the methods being measured.

## Counts (`python ml/dataset.py`, 29 Dec 2026)

315 files in 97 origin groups.

| Class | Files |
|---|---|
| xrechnung-ubl | 75 |
| xrechnung-cii | 58 |
| zugferd-minimum | 2 |
| zugferd-basic-wl | 2 |
| zugferd-basic | 3 |
| zugferd-en16931 | 33 |
| zugferd-extended | 25 |
| pdf-invoice-without-xml | 57 |
| not-an-invoice | 60 |

## Known weaknesses
- **Too small for three classes.** MINIMUM, BASIC-WL and BASIC have 2, 2 and 3 files. No number
  about them can be trusted, and a split can leave one with no test file at all.
- **Few templates.** 315 files but only 97 groups; many files are near-copies (twins, broken
  variants, stripped copies), so the real sample size is closer to the group count.
- **`pdf-invoice-without-xml` is synthetic**: real scanned or exported PDF invoices look different
  (other layouts, no FeRD pages). A model trained on these may learn "FeRD page without XML".
- **`not-an-invoice` is mostly FeRD validation reports**, a narrow kind of PDF; real uploads of
  wrong files (contracts, photos, Word exports) are not represented.
- One publisher style per class; no real-world sender variety.
