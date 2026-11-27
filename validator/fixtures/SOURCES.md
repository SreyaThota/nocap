# Fixture sources

| File | Source | Licence | Expected result |
|---|---|---|---|
| `01.01a-INVOICE_ubl.xml` | KoSIT xrechnung-testsuite, tag `v2026-08-31`, `src/test/business-cases/standard/01.01a-INVOICE_ubl.xml` ([link](https://github.com/itplr-kosit/xrechnung-testsuite/blob/v2026-08-31/src/test/business-cases/standard/01.01a-INVOICE_ubl.xml)) | Apache-2.0 | ACCEPTABLE |
| `01.01a-INVOICE_uncefact.xml` | same suite and tag, `…/standard/01.01a-INVOICE_uncefact.xml` (CII syntax) | Apache-2.0 | ACCEPTABLE |
| `broken-no-buyer-reference_ubl.xml` | Derived from `01.01a-INVOICE_ubl.xml` by removing `cbc:BuyerReference` (BT-10). A comment in the file says so. | Apache-2.0 (derivative) | REJECT, `BR-DE-15` |

The official files contain placeholder data only (e.g. `[Seller name]`, a dummy IBAN); no real
company or person data.

Both official files also report `BR-DE-TMP-32` at level *information* (no delivery date given).
That does not affect acceptance.
