# Broken test invoices

Each file here is an official KoSIT sample with one deliberate mistake (or, for
`not-an-invoice.xml`, a small synthetic file; for the three `*-intra-community-without-buyer-vat-id` files, an
official sample made into a valid VAT category K invoice first, see below). They test that NoCap reports the right rule
for the right mistake. No real invoices, no personal data: the sources are the placeholder
invoices in `data/samples/xrechnung` (see `data/samples/SOURCES.md`, Apache-2.0).

`cases.json` is the single source of truth: source sample, the exact text edit, why, and what
the pinned KoSIT validator says about the result. Do not edit the `.xml` or `.pdf` files by hand:

    python data/broken/generate.py          # rebuild the files from cases.json
    python data/broken/generate.py --check  # fail if a file differs from cases.json

`tests/test_broken.py` checks both: the files are up to date, and KoSIT rejects every file with
exactly the listed error-level rules (warnings and information messages are not pinned).

| File | Mistake | KoSIT errors |
|---|---|---|
| `ubl-no-buyer-reference` | Buyer reference (BT-10, Leitweg-ID) removed | BR-DE-15 |
| `ubl-no-invoice-number` | Invoice number (BT-1) removed | cvc-complex-type.2.4.a (schema) |
| `ubl-german-date-format` | Issue date written as 04.04.2016 | cvc-datatype-valid.1.2.1, cvc-complex-type.2.2 (schema) |
| `ubl-unknown-invoice-type` | Invoice type code 999 | BR-CL-01 (plus warning BR-DE-17) |
| `ubl-unknown-currency` | Currency EURO instead of EUR | BR-CL-04, BR-CO-15 |
| `ubl-no-seller-city` | Seller city (BT-37) removed | BR-DE-3 |
| `ubl-no-seller-email` | Seller contact e-mail (BT-43) removed | BR-DE-7 |
| `ubl-no-seller-vat-id` | Seller VAT identifier (BT-31) removed | BR-S-02, BR-DE-16 |
| `ubl-no-payment-instructions` | Payment instructions (BG-16) removed | BR-DE-1 |
| `ubl-line-total-mismatch` | One line amount changed, lines no longer add up | BR-CO-10 |
| `ubl-wrong-vat-amount` | VAT breakdown amount 22.05 instead of 22.04 | BR-CO-14 |
| `ubl-vat-id-without-country-code` | Seller VAT identifier (BT-31) without its `DE` prefix | BR-CO-09 |
| `ubl-wrong-net-total` | Total without VAT (BT-109) 314.87 instead of 314.86 | BR-CO-13, BR-CO-15 |
| `ubl-exemption-reason-on-standard-rate` | VAT exemption reason (BT-120) on the standard-rated breakdown | BR-S-10 |
| `ubl-malformed-skonto` | Skonto line in the payment terms (BT-20) with a decimal comma | BR-DE-18 |
| `ubl-no-buyer-city` | Buyer city (BT-52) removed | BR-DE-8 |
| `ubl-negative-item-price` | Item net price (BT-146) of the second line written as -26.07 | BR-27 (plus warning PEPPOL-EN16931-R120) |
| `ubl-invoice-period-end-before-start` | From 01.05a (01.01a has no invoicing period): invoicing period (BT-73/74) ends 14.04.2015, starts 20.04.2015 | BR-29 |
| `ubl-buyer-country-three-letters` | Buyer country code (BT-55) `DEU` instead of `DE` | BR-CL-14 |
| `ubl-no-payable-amount` | Amount due for payment (BT-115) removed | cvc-complex-type.2.4.b (schema) |
| `ubl-amount-without-currency` | Amount due for payment (BT-115) without its `currencyID` attribute | cvc-complex-type.4 (schema) |
| `ubl-exempt-without-reason` | From 02.02a (VAT category E (exempt) only): the VAT exemption reason code (BT-121) removed from the VAT breakdown; the sample has no reason text (BT-120) | BR-E-10 |
| `ubl-reverse-charge-without-buyer-vat-id` | From 01.21a (VAT category AE (reverse charge)): the buyer VAT identifier (BT-48) removed; two rules fail because the sample has an AE line and an AE document level charge, see below | BR-AE-02, BR-AE-04 |
| `ubl-not-subject-to-vat-with-seller-vat-id` | From 01.04a (VAT category O (not subject to VAT), the only O sample): a seller VAT identifier (BT-31) `DE123456789` added next to the seller's tax number (BT-32); see below | BR-O-02 |
| `ubl-intra-community-without-buyer-vat-id` | 6 edits from 01.01a, because no official XRechnung sample has VAT category K (intra-community supply), give a valid K invoice; then the buyer VAT identifier (BT-48) removed; see below | BR-IC-02 |
| `ubl-zero-rated-line-with-vat-rate` | From 03.06a (VAT category Z (zero rated) on one line, S 19 on the others): the Z line's VAT rate (BT-152) 0.00 -> 19.00; the breakdown and totals are unchanged and still add up | BR-Z-05 |
| `ubl-line-amount-with-three-decimals` | From 03.01a (electricity and gas, prices with 4 decimals): invoice line net amount (BT-131) of line 2.1 (gas) 13.28 -> 13.284, the exact 328 kWh x 0.0405 EUR without rounding to cents; totals unchanged, see below | BR-DEC-23, UBL-DT-01 |
| `ubl-line-with-two-notes` | The first invoice line's note (BT-127) split into two `cbc:Note` where its text already reads as two sentences; the UBL schema allows several, the UBL syntax rule only one. The first file for a UBL syntax rule (UBL-SR) | UBL-SR-34 |
| `ubl-extension-subline-without-vat` | From 04.02a, an XRechnung Extension invoice (BT-24 = `urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0#conformant#urn:xeinkauf.de:kosit:extension:xrechnung_3.0`): the first sub invoice line's VAT information (`cac:ClassifiedTaxCategory`, BG-DEX-06) removed, one deletion; the UBL schema makes it optional. BR-DEX rules only fire on the extension: in the pinned schematron each one is gated by that BT-24 id, so a standard XRechnung never gets them. The first file for the BR-DEX family | BR-DEX-03 |
| `ubl-no-seller-name` | From 01.01a: seller name (BT-27, `cbc:RegistrationName`) removed, one deletion of an optional element; the seller's `cac:PartyLegalEntity` keeps its other children. Not an emptied value: an empty element also fails PEPPOL-EN16931-R008 | BR-06 |
| `ubl-no-buyer-name` | From 01.01a: buyer name (BT-44) removed by deleting the buyer's `cac:PartyLegalEntity`, which holds only the name, one deletion of an optional element. Not only the name: the emptied `cac:PartyLegalEntity` would also fail PEPPOL-EN16931-R008 | BR-07 |
| `ubl-truncated` | Closing tag missing, not well-formed XML | generic-error, no scenario |
| `cii-no-buyer-reference` | Buyer reference (BT-10) removed | BR-DE-15 |
| `cii-iso-date-format` | Date 2016-04-04 where format 102 needs 20160404 | CII-DT-097 (plus warning BR-TMP-7) |
| `cii-unknown-currency` | Currency EURO instead of EUR | BR-CL-04, BR-CO-15, PEPPOL-EN16931-R054 |
| `cii-no-seller-vat-id` | Seller VAT identifier (BT-31) removed | BR-S-02, BR-DE-16 |
| `cii-grand-total-mismatch` | Total with VAT 336.99 instead of 336.90 | BR-CO-15, BR-CO-16 |
| `cii-no-seller-postcode` | Seller post code (BT-38) removed | BR-DE-4 |
| `cii-wrong-vat-rate` | VAT breakdown rate (BT-119) 19 while the lines say 7 | BR-CO-17, BR-S-08, BR-S-09 |
| `cii-no-buyer-postcode` | Buyer post code (BT-53) removed | BR-DE-9 |
| `cii-line-period-end-before-start` | Line period (BT-134/135) ends 31.12.2015, starts 01.01.2016 | BR-30 |
| `cii-seller-e-address-without-scheme` | Seller electronic address (BT-34) without its `schemeID` | BR-62 |
| `cii-exempt-without-reason` | From 02.02a CII (VAT category E (exempt) only): the same edit as `ubl-exempt-without-reason`, the VAT exemption reason code (BT-121) removed; the sample has no reason text (BT-120) | BR-E-10 (rule text worded differently from UBL, see below) |
| `cii-reverse-charge-without-buyer-vat-id` | From 01.21a CII (VAT category AE (reverse charge)): the same edit as `ubl-reverse-charge-without-buyer-vat-id`, the buyer VAT identifier (BT-48) removed; same two rules, same rule text as UBL | BR-AE-02, BR-AE-04 |
| `cii-not-subject-to-vat-with-seller-vat-id` | From 01.04a CII (VAT category O (not subject to VAT)): the same edit as `ubl-not-subject-to-vat-with-seller-vat-id`, a seller VAT identifier (BT-31, scheme `VA`) `DE123456789` added next to the seller's tax number (BT-32, scheme `FC`); same rule, same rule text as UBL | BR-O-02 |
| `cii-intra-community-without-buyer-vat-id` | From 01.01a CII: the same 6 edits as `ubl-intra-community-without-buyer-vat-id` give a valid VAT category K (intra-community supply) invoice (no official XRechnung sample has K); then the buyer VAT identifier (BT-48, scheme `VA`) removed; same rule, same rule text as UBL, reported once per K line | BR-IC-02 |
| `cii-zero-rated-line-with-vat-rate` | From 03.06a CII (VAT category Z (zero rated) on one line, S 19 on the others): the same edit as `ubl-zero-rated-line-with-vat-rate`, the Z line's VAT rate (BT-152) 0.00 -> 19.00; same rule, same rule text as UBL | BR-Z-05 |
| `cii-line-amount-with-three-decimals` | From 03.01a CII: the same edit as `ubl-line-amount-with-three-decimals`, line 2.1's net amount (BT-131) 13.28 -> 13.284; same BR-DEC-23 text as UBL, and no second rule: UBL-DT-01 is a UBL syntax rule and no CII rule is about decimals | BR-DEC-23 |
| `cii-seller-with-two-contacts` | A second seller contact (`DefinedTradeContact` with placeholder name, phone and e-mail) after the first; the CII schema allows several, the CII syntax rule only one. The first file for a CII syntax rule (CII-SR) | CII-SR-455 |
| `zugferd-en16931-unknown-payment-means-code` (`.xml` and `.pdf`) | ZUGFeRD EN 16931: payment means code (BT-81) 999, not in UNCL 4461 | BR-CL-16 |
| `zugferd-en16931-line-period-end-before-start` (`.xml` and `.pdf`) | ZUGFeRD EN 16931: line period (BT-134/135) ends before it starts | BR-30 |
| `zugferd-en16931-reverse-charge-without-buyer-vat-id` (`.xml` and `.pdf`) | ZUGFeRD EN 16931, from 01.21a CII (VAT category AE (reverse charge)): the same edit as `cii-reverse-charge-without-buyer-vat-id`, the buyer VAT identifier (BT-48) removed; same two rules, same rule text | BR-AE-02, BR-AE-04 |
| `zugferd-en16931-not-subject-to-vat-with-seller-vat-id` (`.xml` and `.pdf`) | ZUGFeRD EN 16931, from 01.04a CII (VAT category O (not subject to VAT)): the same edit as `cii-not-subject-to-vat-with-seller-vat-id`, a seller VAT identifier (BT-31) `DE123456789` added; same rule, same rule text | BR-O-02 |
| `zugferd-en16931-intra-community-without-buyer-vat-id` (`.xml` and `.pdf`) | ZUGFeRD EN 16931, from 01.01a CII: 7 edits give a valid ZUGFeRD EN 16931 VAT category K (intra-community supply) invoice, BT-24 changed to the EN 16931 id plus the same 6 as `cii-intra-community-without-buyer-vat-id`; then the same mistake, the buyer VAT identifier (BT-48) removed; same rule, same rule text, reported once per K line | BR-IC-02 |
| `zugferd-en16931-zero-rated-line-with-vat-rate` (`.xml` and `.pdf`) | ZUGFeRD EN 16931, from 03.06a CII (VAT category Z (zero rated) on one line): the same edit as `cii-zero-rated-line-with-vat-rate`, the Z line's VAT rate (BT-152) 0.00 -> 19.00; same rule, same rule text | BR-Z-05 |
| `zugferd-en16931-line-amount-with-three-decimals` (`.xml` and `.pdf`) | ZUGFeRD EN 16931, from 03.01a CII: the same edit as `cii-line-amount-with-three-decimals`, line 2.1's net amount (BT-131) 13.28 -> 13.284; same rule, same rule text | BR-DEC-23 |
| `zugferd-en16931-seller-with-two-contacts` (`.xml` and `.pdf`) | ZUGFeRD EN 16931, from 01.01a CII: the same edit as `cii-seller-with-two-contacts`, a second seller contact (`DefinedTradeContact`) after the first; same rule, same rule text | CII-SR-455 |
| `not-an-invoice` | Well-formed XML, but not UBL or CII | none, no scenario |

## VAT categories with a broken file

Each VAT category (BT-151, BT-118) has its own family of 10 to 14 EN 16931 rules. A broken file
counts for a category when it breaks a rule of that family. Every other file starts from a
standard-rated (S) sample, except `not-an-invoice`, which has no VAT at all.

| Category | Rule family | Broken file | Why (not) |
|---|---|---|---|
| S, standard rated | BR-S | yes: `ubl-no-seller-vat-id`, `cii-no-seller-vat-id`, `ubl-exemption-reason-on-standard-rate`, `cii-wrong-vat-rate` | from 01.01a |
| E, exempt from VAT | BR-E | yes: `ubl-exempt-without-reason`, `cii-exempt-without-reason` | from 02.02a |
| AE, reverse charge | BR-AE | yes: `ubl-reverse-charge-without-buyer-vat-id`, `cii-reverse-charge-without-buyer-vat-id`, `zugferd-en16931-reverse-charge-without-buyer-vat-id` | from 01.21a, the only AE sample |
| O, not subject to VAT | BR-O | yes: `ubl-not-subject-to-vat-with-seller-vat-id`, `cii-not-subject-to-vat-with-seller-vat-id`, `zugferd-en16931-not-subject-to-vat-with-seller-vat-id` | from 01.04a |
| Z, zero rated | BR-Z | yes: `ubl-zero-rated-line-with-vat-rate`, `cii-zero-rated-line-with-vat-rate`, `zugferd-en16931-zero-rated-line-with-vat-rate` | from 03.06a (UBL and CII), the only Z sample |
| K, intra-community supply | BR-IC | yes (synthetic): `ubl-intra-community-without-buyer-vat-id`, `cii-intra-community-without-buyer-vat-id`, `zugferd-en16931-intra-community-without-buyer-vat-id` | 6 edits from 01.01a (UBL and CII; 7 for the ZUGFeRD PDF, which also changes BT-24): no official XRechnung sample has K, and the only K samples in the repo are FeRD's (E12, X09), which may not be committed (no licence, see the PDF section below) |
| G, export outside the EU | BR-G | no | no sample in the repo has G |
| L, IGIC | BR-AF | no | no sample in the repo has L |
| M, IPSI | BR-AG | no | no sample in the repo has M |

The category names are the ones in the official rule texts (`backend/nocap/rule_texts.json`).

## The ZUGFeRD PDFs

German small businesses mostly receive e-invoices as ZUGFeRD PDFs, so eight cases also exist as a
PDF (`"pdf": true` in `cases.json`). They test NoCap's real path for a PDF upload: find the
attached `factur-x.xml`, read the profile from BT-24, send that XML to KoSIT.

- **Provenance:** the XML is an official KoSIT CII sample (Apache-2.0, see
  `data/samples/SOURCES.md`) with two edits: BT-24 changed from the XRechnung id to
  `urn:cen.eu:en16931:2017` (the ZUGFeRD / Factur-X EN 16931 profile), and one mistake. Three come
  from `01.01a-INVOICE_uncefact.xml`: two with one value made wrong, one with a second seller contact added; the reverse-charge one comes from
  `01.21a-INVOICE_uncefact.xml` (01.01a has no VAT category AE) with the buyer VAT identifier
  removed; the not-subject-to-VAT one comes from `01.04a-INVOICE_uncefact.xml` (the only O
  sample) with a seller VAT identifier added; the intra-community one comes from 01.01a after the
  same 6 K edits as `cii-intra-community-without-buyer-vat-id` (so 7 edits with BT-24 before the one
  mistake), with the buyer VAT identifier removed; the zero-rated one comes from
  `03.06a-INVOICE_uncefact.xml` (the only Z sample) with the Z line's VAT rate set to 19; the three-decimals one comes from
  `03.01a-INVOICE_uncefact.xml` (prices with 4 decimals) with line 2.1's net amount 13.284. KoSIT then checks each in its EN 16931 (CII) scenario, without the German BR-DE rules.
- **The PDF is ours:** `generate.py` writes it by hand (standard library, no pypdf): one page of
  text saying it is a synthetic test file, and the XML attached byte for byte. No bytes from FeRD's
  samples: those have no licence, so this public repo must not redistribute them.
- **Honest limit:** it is not PDF/A-3 (no XMP metadata, no embedded fonts, no `/AF` entry) and
  the page shows no invoice. A real ZUGFeRD PDF has both. NoCap never reads the picture and does
  not check PDF/A, so for NoCap the path is the same; a PDF/A validator would reject these files.
- `tests/test_broken.py` (`BrokenPdfTest`) checks that NoCap extracts exactly the committed `.xml`
  and that a check of the `.pdf` through KoSIT gives the expected rule.

## What these files taught us

- **One mistake can break several rules.** A wrong currency code also breaks BR-CO-15,
  because KoSIT only adds up VAT amounts in the invoice currency. Explanations must not
  treat every rule as a separate mistake.
- **"Rejected" can come with no rule at all.** For `not-an-invoice` KoSIT finds no matching
  scenario and rejects with zero messages. For `ubl-truncated` the only message is
  `generic-error`. Both are "this is not an e-invoice we can read", not a business-rule error.
- **Schema errors have no BR id.** They carry Xerces codes (`cvc-…`) and a line number, so the
  validation service must handle findings without a business rule.
- **Some schema codes cannot happen with this validator.** The UBL 2.1 and CII D16B schemas in the
  pinned configuration (zip sha256 `2530cd10…`, see `backend/nocap/schema_names.json`) contain no
  `xsd:enumeration` and no `xsd:pattern` (the only ones are in KoSIT's own report and scenario
  schemas and in the UBL XAdES signature schema). So a wrong code is never `cvc-enumeration-valid`
  or `cvc-pattern-valid`; it reaches the business rules (BR-CL-…) instead. The schema codes a sender
  can still produce include the two files above: a required element missing at the end of a group
  (`cvc-complex-type.2.4.b`) and a required attribute missing (`cvc-complex-type.4`).
- **A missing seller VAT identifier can pass with VAT category AE (reverse charge).** BR-AE-02 asks
  for the seller VAT identifier (BT-31), the seller tax registration identifier (BT-32) and/or the
  seller tax representative VAT identifier (BT-63). 01.21a (category AE) has both BT-31 and BT-32,
  so a copy without BT-31 was accepted by the pinned validator. A copy without the buyer VAT
  identifier (BT-48) is `ubl-reverse-charge-without-buyer-vat-id`: one edit, rejected with two
  rules, BR-AE-02 (the line) and BR-AE-04 (the document level charge), both asking for the same
  missing buyer identifier. The CII version of 01.21a has the same charge, and its copy
  (`cii-reverse-charge-without-buyer-vat-id`) fails the same two rules, also as a ZUGFeRD EN 16931
  PDF (`zugferd-en16931-reverse-charge-without-buyer-vat-id`), where KoSIT runs the EN 16931
  scenario instead of XRechnung's.
- **With VAT category O (not subject to VAT), a VAT identifier is the mistake.** BR-O-02 forbids
  the seller VAT identifier (BT-31), the seller tax representative VAT identifier (BT-63) and the
  buyer VAT identifier (BT-48) on an invoice with an O line. 01.04a's seller has only a tax number
  (BT-32), so `ubl-not-subject-to-vat-with-seller-vat-id` adds one BT-31 (`DE123456789`, the
  placeholder most official samples use) before it: a sender whose invoice template always prints
  its VAT identifier would send exactly this. One edit, rejected with BR-O-02 only. It was chosen
  over removing the exemption reason (BR-O-10), which would be the same kind of mistake as
  `ubl-exempt-without-reason`. The CII version of 01.04a gives the same single rule
  (`cii-not-subject-to-vat-with-seller-vat-id`), also as a ZUGFeRD EN 16931 PDF
  (`zugferd-en16931-not-subject-to-vat-with-seller-vat-id`).
- **A zero-rated line with the standard rate.** 03.06a has one VAT category Z (zero rated) line next
  to standard-rated ones at 19 %; `ubl-zero-rated-line-with-vat-rate` gives that line the other
  lines' rate, 19, the kind of slip a template or a copied line makes. Only the line rate (BT-152)
  changes, so the Z breakdown and the totals still add up and KoSIT reports BR-Z-05 alone. It was
  chosen over an exemption reason on the Z breakdown (BR-Z-10, also one rule alone), which is the
  same kind of mistake as `ubl-exemption-reason-on-standard-rate`. The same edit on the CII version
  of 03.06a gives the same single rule (`cii-zero-rated-line-with-vat-rate`), also as a ZUGFeRD
  EN 16931 PDF (`zugferd-en16931-zero-rated-line-with-vat-rate`).
- **A line amount that was never rounded to cents.** 03.01a is an electricity invoice with prices
  per kWh to 4 decimals; `ubl-line-amount-with-three-decimals` writes line 2.1's net amount
  (BT-131) as the exact product, 328 x 0.0405 = 13.284, instead of 13.28: what a tool that
  multiplies but forgets to round would send. It was chosen over the 3-decimal price copied into a
  quantity-1 line of 02.05a, which is not a calculation. The XML schema accepts any decimal, so the
  business rules are what fail: BR-DEC-23 (at most 2 decimals for BT-131) and UBL-DT-01 (the UBL
  syntax rule: every amount at most 2 decimals), two rules for one mistake. The totals are
  unchanged and no sum rule fails, because KoSIT rounds the sum of the line amounts to cents
  before comparing it (13.284 instead of 13.28 changes the sum by 0.004). Measured on the same
  line: 13.285 and 13.286 also fail BR-CO-10, because the rounded sum is then a cent higher than
  the stated total (BT-106). Whether an unrounded amount breaks a sum rule depends on whether the
  dropped part is under half a cent; 13.284 is the real product, so this file shows the decimals
  rule on its own. The same edit on the CII version of 03.01a (`cii-line-amount-with-three-decimals`)
  gives BR-DEC-23 alone: UBL-DT-01 checks the UBL syntax only, and none of the CII rules in the
  pinned configuration is about the number of decimals. The same holds for the ZUGFeRD EN 16931 PDF
  (`zugferd-en16931-line-amount-with-three-decimals`).
- **VAT category K (intra-community supply) needed 6 edits, not one.** No official XRechnung
  sample has K, so the three K files are the only ones more than one edit away from an official
  sample. `cases.json` lists the 6 edits as `base_edits`, each one needed
  for KoSIT to accept the copy of 01.01a: (1) buyer country `DE` -> `FR` and a buyer VAT
  identifier (BT-48) `FR12345678901`; (2) a delivery: date (BT-72) and a deliver-to address
  (BG-15) with city, post code and country `FR`; (3) the VAT breakdown: category `S` -> `K`, rate
  7 -> 0, both VAT amounts 22.04 -> 0.00, exemption reason code (BT-121) `VATEX-EU-IC`; (4) amount
  with VAT (BT-112) and amount due (BT-115) 336.9 -> 314.86; (5) and (6) each of the two lines
  `S` 7 -> `K` 0. Without (2) KoSIT gives BR-IC-11 + BR-IC-12; with a deliver-to country but no
  city and post code, BR-DE-10 + BR-DE-11. The one mistake (`edits`) then removes the buyer VAT
  identifier again: BR-IC-02 only. `tests/test_broken.py` checks with KoSIT that the copy after
  the 6 edits is accepted with no message at all; that valid copy is built in a temp dir and not
  committed, because this folder holds broken files only. The same 6 edits on 01.01a CII
  (`cii-intra-community-without-buyer-vat-id`) give the same verdicts: the valid copy is accepted
  with no message, without the delivery it fails BR-IC-11 + BR-IC-12, and without the buyer VAT
  identifier BR-IC-02 only. In CII KoSIT reports BR-IC-02 once per K line (twice), in UBL once.
  The ZUGFeRD EN 16931 PDF (`zugferd-en16931-intra-community-without-buyer-vat-id`) is the CII file with BT-24 as a 7th base edit, and KoSIT's
  EN 16931 (CII) scenario gives the same three verdicts (valid copy accepted with no message, also
  tested; BR-IC-11 + BR-IC-12 without the delivery; BR-IC-02 twice without the buyer VAT identifier).
- **The same rule can be worded differently in UBL and CII.** KoSIT's message for BR-E-10 is
  "A VAT breakdown (BG-23) …" in UBL and "A VAT Breakdown (BG-23) …" in CII; nothing else differs.
  The explanation is built from the exact rule text, so the CII file's error is not the same eval
  case as the UBL one (`OTHER_WORDING` in `tests/test_evaluation.py`). The other rules that both
  syntaxes hit here (BR-DE-15, BR-DE-16, BR-S-02, BR-CL-04, BR-CO-15, BR-AE-02, BR-AE-04, BR-O-02, BR-IC-02, BR-Z-05) have the
  same text in both.
- **A wrong amount can pass the official check.** BR-S-08 (taxable amount per VAT rate = sum of
  the lines at that rate) only fails when the difference is 1.00 or more: the pinned schematron
  tests `TaxableAmount - 1 < sum < TaxableAmount + 1`. A UBL copy of 01.01a with the taxable amount
  0.10 too high was accepted, 1.00 too high was rejected. Removing the payment terms (no due date
  either) was accepted too. So "KoSIT found nothing" is not "every amount is right" (L-14).
- **Core rules need a value that is there but wrong.** Removing a mandatory field often fails the
  XML schema before any BR rule runs (no invoice number in UBL is `cvc-complex-type.2.4.a`, not
  BR-02). The four BR files keep every element and change one value: a negative price (BR-27),
  an invoicing period and a line period that end before they start (BR-29, BR-30), an e-address
  without its scheme (BR-62).
- **The sign is an error, the arithmetic only a warning.** With the second line's price at -26.07
  and its line amount still 26.07, KoSIT's error is BR-27 (negative price). That quantity × price
  no longer gives the line amount is only PEPPOL-EN16931-R120, a warning.
- **The profile id decides which rules run.** The unchanged 01.01a CII with BT-24 set to the
  ZUGFeRD EN 16931 id is accepted with no message at all; as XRechnung it gets the information
  message BR-DE-TMP-32. KoSIT picks its EN 16931 (CII) scenario from BT-24, so the German BR-DE
  rules are not checked for a ZUGFeRD EN 16931 file. An amount-due mistake (BR-CO-16) was the first
  choice for the second PDF; it was swapped for BR-CL-16 because BR-CO-16 already has an eval case,
  and a new file for it would have changed that case's sources in references.json.
- **XRechnung tolerates a wrong unit code.** A third file was planned for BR-CL-23 (unit of measure
  BT-130 not a UN/ECE Rec 20/21 code). With `Stk` KoSIT does report BR-CL-23, but the XRechnung
  scenario lowers it to a warning (`customLevel` in its scenarios.xml, like BR-CL-21), so the file is
  accepted and NoCap shows it as a tolerated error, "valid with notes". It is not a broken file, so
  it was dropped. The first try, `STK`, was not even reported: upper-case `STK` is a code in the list.
