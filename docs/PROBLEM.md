# The problem: German e-invoicing for small businesses

Last verified: 2026-11-27. Every legal statement below has an ID (`L-xx`) and an official
source. Nothing goes into the product, the landing page or a post that is not in this file.

**NoCap checks against official rules. Not tax advice.**

## In one paragraph

Since 1 January 2025, every business in Germany must be able to *receive* e-invoices: structured
XML files (XRechnung, or ZUGFeRD with the XML embedded in a PDF). There is no transition period for
receiving. Issuing them becomes mandatory in steps (2027 for larger businesses, 2028 for everyone).
A small business that gets its first XRechnung often cannot even read it, and cannot tell whether
it is a valid invoice. The official KoSIT validator can tell, but its report is a technical XML/HTML
document full of rule ids like `BR-DE-15`. NoCap runs that official check and explains the result
in plain German and English.

## Legal facts

| ID | Fact | Source |
|---|---|---|
| L-01 | Since 1 Jan 2025 an "E-Rechnung" is only an invoice issued, transmitted **and received** in a structured electronic format that allows electronic processing. A plain PDF is not an e-invoice; it is a "sonstige Rechnung". | [§ 14 Abs. 1 UStG](https://www.gesetze-im-internet.de/ustg_1980/__14.html); [BMF FAQ, Q2](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html); BMF letter 15 Oct 2024, Rn. 4 and 7 |
| L-02 | Every domestic business must be able to **receive** e-invoices from 1 Jan 2025. There is **no** transition period for receiving. An e-mail inbox is enough; it does not have to be a separate one. | BMF letter 15 Oct 2024, Rn. 40 and 62; BMF letter 15 Oct 2025 (amended UStAE text on receiving) |
| L-03 | Kleinunternehmer (§ 19 UStG) do not have to issue e-invoices, but must still be able to receive them. | [BMF FAQ, Q4 and Q12](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html); BMF letter 15 Oct 2025 (amended UStAE text on receiving: also applies to § 19 UStG recipients) |
| L-04 | Transition for **issuing**: for supplies made in 2025 and 2026, any business may still send paper, or another electronic format (e.g. PDF) if the recipient agrees, until 31 Dec 2026. | [§ 27 Abs. 38 Nr. 1 UStG](https://www.gesetze-im-internet.de/ustg_1980/__27.html); [BMF FAQ, Q11](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) |
| L-05 | For supplies made in 2027, a business whose total turnover in the previous calendar year was **not more than €800,000** may still send paper or (with consent) another electronic format until 31 Dec 2027. Businesses above that must issue e-invoices from 1 Jan 2027. | [§ 27 Abs. 38 Nr. 2 UStG](https://www.gesetze-im-internet.de/ustg_1980/__27.html); [BMF FAQ, Q11](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) |
| L-06 | Existing EDI procedures that do not meet the e-invoice definition may be used (with consent) until 31 Dec 2027, regardless of turnover. | [§ 27 Abs. 38 Nr. 3 UStG](https://www.gesetze-im-internet.de/ustg_1980/__27.html); [BMF FAQ, Q11](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) |
| L-07 | After these transition periods end (i.e. from 1 Jan 2028 for everyone), e-invoices between domestic businesses are actually mandatory. The relevant date is when the **supply is made**, not when the invoice is written. | [BMF FAQ, Q2 and Q11](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html); [§ 27 Abs. 38 UStG](https://www.gesetze-im-internet.de/ustg_1980/__27.html) |
| L-08 | Exceptions where a "sonstige Rechnung" is still allowed: small-amount invoices up to €250 gross (§ 33 UStDV), tickets (§ 34 UStDV), supplies by Kleinunternehmer (§ 34a UStDV), supplies to non-business legal persons, certain property-related supplies to consumers. Private consumers (B2C) are not affected. | [BMF FAQ, intro and Q4](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) |
| L-09 | Formats that meet EN 16931 are always allowed. XRechnung and ZUGFeRD from version 2.0.1 qualify, **except the ZUGFeRD profiles MINIMUM and BASIC-WL**. | [BMF FAQ, Q7](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html); BMF letter 15 Oct 2024, Rn. 24 and 30 |
| L-10 | EN 16931 has two accepted XML syntaxes: UBL 2.1 (ISO/IEC 19845:2015) and UN/CEFACT CII D16B. | [Commission Implementing Decision (EU) 2017/1870, Annex](https://eur-lex.europa.eu/eli/dec_impl/2017/1870); [§ 14 Abs. 1 Satz 6 Nr. 1 UStG](https://www.gesetze-im-internet.de/ustg_1980/__14.html) (refers to Directive 2014/55/EU) |
| L-11 | All mandatory VAT invoice details must be in the **structured part**. A reference in the XML to an unstructured attachment is not enough. In a hybrid file (ZUGFeRD) the XML is the leading part: if XML and PDF picture differ, the XML wins, and input VAT can only be deducted from the structured part. | [BMF FAQ, Q7a and Q12a](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html); BMF letter 15 Oct 2024, Rn. 30–32; BMF letter 15 Oct 2025 (amended text on mandatory details in the structured part; UStAE 14c.1 Abs. 4a on hybrid files) |
| L-12 | A file with **format errors** (does not match the allowed syntax or its technical rules) is not an e-invoice; it counts as a "sonstige Rechnung". Whether a format error exists can be checked with a suitable validation tool. | BMF letter 15 Oct 2025, Rn. 6a (new) |
| L-13 | **Business-rule errors** are different from format errors. Only business-rule errors that concern the mandatory VAT details (§§ 14 Abs. 4, 14a UStG) make the invoice non-compliant. Business-rule errors about other content (example given: missing `BT-10 Buyer reference`) do not matter for VAT. | BMF letter 15 Oct 2025, Rn. 6b and 35a (new) |
| L-14 | Validation does **not** replace the recipient's duty to check the invoice for completeness and correctness; it supports it. Content can be wrong even when validation finds nothing (e.g. a wrong VAT rate). A business exercising due care may rely on the technical result of a suitable validator for format and business rules. Keeping the validation report as evidence is recommended. | BMF letter 15 Oct 2025, Rn. 35a (new) |
| L-15 | Invoices must be kept for **eight years**. For an e-invoice, at least the structured part must be kept unaltered in its original form. | [BMF FAQ, Q13](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) (§ 14b Abs. 1 UStG); BMF letter 15 Oct 2025 (amended UStAE text on retention) |
| L-16 | The official XRechnung standard is maintained by KoSIT, which also publishes the open-source validator and test suite. XRechnung 3.0 is in force since 1 Feb 2024 and stays in force until at least 31 Jul 2027; the current bundle is 3.0.2. XRechnung 4.0 (based on EN 16931-1:2026) is expected in spring 2027. | [xeinkauf.de — Versionen und Bundles](https://xeinkauf.de/xrechnung/versionen-und-bundles/); [BMF FAQ, Q16](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) |
| L-17 | The BMF FAQ itself says it is guidance without legal or binding effect; the detailed administrative view is in the BMF letters of 15 Oct 2024, 15 Oct 2025 and 15 Oct 2026. | [BMF FAQ, intro](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html) |
| L-18 | There are two views of a business-rule error. **Technical view:** breaking any business rule of the EN 16931 core data model, even for a detail that is not a mandatory VAT detail, means the file does not conform to EN 16931 and is technically no e-invoice. **VAT view:** this technical view does not decide VAT questions such as input VAT deduction. A file with a business-rule error but no format error is in principle still an e-invoice under § 14 UStG. The business-rule error only becomes a content error if it concerns a mandatory VAT detail; for the invoice to be proper, the mandatory details of §§ 14, 14a UStG must be complete and correct. | BMF letter 15 Oct 2026, Rn. 22–23 (refers to Rn. 6a, 6b and 35a of the letter of 15 Oct 2025) |
| L-19 | The mandatory VAT details come from §§ 14, 14a UStG and apply to e-invoices too. KoSIT and FeRD publish a mapping table ("Zuordnungstabelle") as an aid that shows which mandatory VAT detail belongs in which EN 16931-1 business term (BT) or business group (BG). The tax administration recommends basing e-invoices on the current version of that table. | BMF letter 15 Oct 2026, Rn. 8–9; table at [xeinkauf.de — Pflichtangaben nach UStG](https://xeinkauf.de/aktuelles/xrechnung/pflichtangaben-nach-ustg-en16931) and ferd-net.de/faqs/pflichtangaben-in-e-rechnungen |

### Official documents

- **UStG** § 14, § 27 Abs. 38 — [gesetze-im-internet.de](https://www.gesetze-im-internet.de/ustg_1980/)
- **BMF FAQ** "Fragen und Antworten zur Einführung der obligatorischen (verpflichtenden)
  E-Rechnung", page dated 29 Oct 2026 —
  <https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html>
- **BMF letter 15 Oct 2024**, GZ III C 2 - S 7287-a/23/10001 :007, DOK 2024/0883282,
  BStBl I S. 1320 —
  [PDF](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Umsatzsteuer/Umsatzsteuer-Anwendungserlass/2024-10-15-obligatorische-elektronische-rechnung.pdf?__blob=publicationFile)
- **BMF letter 15 Oct 2025**, GZ III C 2 - S 7287-a/00019/007/243, DOK COO.7005.100.4.13163130,
  BStBl I S. 1806 —
  [PDF](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Umsatzsteuer/Umsatzsteuer-Anwendungserlass/2025-10-15-einfuehrung-obligatorische-e-rechnung.pdf?__blob=publicationFile)
- **BMF letter 15 Oct 2026**, GZ III C 5 - S 7287-a/00019/021/017, DOK COO.7005.100.3.15923106
  (supplements the two above) —
  [PDF](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Umsatzsteuer/Umsatzsteuer-Anwendungserlass/2026-10-15-obligatorische-elektronische-rechnung.pdf?__blob=publicationFile).
  Two parts matter for NoCap: Rn. 22–23 on what a business-rule error means for VAT (L-18) and
  Rn. 8–9 on the official mapping table from mandatory VAT details to BT fields (L-19). It also
  covers partial payments in final invoices until 30 Jun 2030 and public fee notices, which do
  not change v0.1.
- **EN 16931** — Commission Implementing Decision (EU) 2017/1870 —
  <https://eur-lex.europa.eu/eli/dec_impl/2017/1870>
- **KoSIT / XRechnung** — <https://xeinkauf.de/xrechnung/>; validator
  <https://github.com/itplr-kosit/validator>; XRechnung configuration
  <https://github.com/itplr-kosit/validator-configuration-xrechnung>

## What this means for NoCap v0.1

These are product decisions that follow from the facts above, not legal claims.

1. **Receiving is the urgent problem (L-02, L-03).** Every business, including Kleinunternehmer,
   already has to handle incoming e-invoices today. Sending can wait for v0.2.
2. **Read only the XML (L-11).** For ZUGFeRD, NoCap extracts and checks the embedded XML and never
   reads invoice data from the PDF picture.
3. **Flag MINIMUM and BASIC-WL (L-09).** These ZUGFeRD files contain XML but are not valid
   e-invoices. NoCap says so explicitly instead of only showing rule errors.
4. **Separate three kinds of result (L-12, L-13, L-18).** KoSIT's "reject" is the technical
   view; it does not by itself say whether the file is an e-invoice for VAT purposes (L-18).
   - *Format error* (schema/syntax): "This is not an e-invoice in the legal sense."
   - *Business-rule error on VAT-relevant content*: "The invoice is missing something the law
     requires."
   - *Other business-rule error* (e.g. missing BT-10): "Technically invalid, but this point is not
     relevant for VAT." Mapping rule ids to these groups needs care and a source per rule. The
     source is the KoSIT/FeRD mapping table (L-19): a rule is VAT-relevant only if it checks a
     BT/BG that the table assigns to a mandatory VAT detail. Until a rule is mapped, NoCap shows
     it as an unclassified error and does not guess.
5. **Never claim more than the validator can know (L-14).** A green result means "passes the
   official format and business rules", never "this invoice is correct" or "you can deduct the
   VAT". Hence the line on every page: *Checks against official rules. Not tax advice.*
6. **The export includes the KoSIT report (L-14).** The BMF recommends keeping the validation
   report as evidence, so the accountant export should contain it.
7. **NoCap is not an archive (L-15).** Users must keep the original file for eight years. NoCap
   deletes uploads after a documented period and says so before upload.
8. **Pin the validator configuration (L-16).** Rule results change between KoSIT configuration
   releases. Every report records the validator and configuration versions used, and the version
   bump to XRechnung 4.0 (expected spring 2027) is a planned, tested change.

## Open questions (TODO)

- TODO: which BR-/BR-DE- rules map to the mandatory VAT details of §§ 14 Abs. 4, 14a UStG
  (needed for point 4). Started: the table (L-19, Stand 25 Jul 2025, EN 16931-1:2019) is read
  and recorded in backend/nocap/rule_map.json with a cited row per rule, for the 14 business
  rules our broken test files trigger. Every other rule is still shown as unclassified.
- TODO: who the users are and what actually confuses them — see docs/USER_RESEARCH.md (Sreya).
