# Reference review sheet

Generated from `data/eval/references.json` by `python -m nocap.review_sheet ../docs/EVAL_REVIEW.md`
(run in `backend/`); do not edit the text by hand, only the boxes (a test checks the rest against
the references). Regenerating keeps every tick whose case did not change, and every note.

51 cases and 6 templates. For each case, read what the model is given, then the reference answer, and tick
the box only if all three hold:

1. **Correct:** the answer says what this rule text (or message) says, no more and no less.
2. **Nothing invented:** no invoice value, no law or deadline, no rule id that is not in the input.
3. **who_should_fix_it:** `sender` if the sender has to change the invoice (the usual case), `both`
   if the sender needs something only the recipient knows, `recipient` only if the rule is about
   something the recipient controls (the same definitions the model gets).

Something wrong? Leave the box empty and add a line starting with `Note:` under the case;
regenerating keeps every `Note:` line. The German text is also
marked TODO(de-review) for the native reviewer; this sheet checks content, not style.
When every box is ticked, `hand_checked_by` in references.json and EVAL.md can name the reviewer.

The templates at the end are for schema and XML errors with the API off: one text per error
code, with the element or type names the validator printed filled in. Same three checks, for
every name that could be filled in; the filled example shows one.

## BR-06

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-no-seller-name`

Business terms: BT-27

**What the model is given**

> [BR-06]-An Invoice shall contain the Seller name (BT-27).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt der Name des Verkäufers (BT-27). | The seller name (BT-27) is missing from the invoice. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass jede Rechnung den Namen des Verkäufers enthält. | NoCap has not yet determined whether this point matters for VAT. The rule says every invoice must contain the seller name. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die den Namen des Verkäufers enthält. | Ask the sender for a corrected invoice that includes the seller name. |

Grounded check looks for (one word per group): DE Name · Verkäufer | EN seller · name

## BR-07

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-no-buyer-name`

Business terms: BT-44

**What the model is given**

> [BR-07]-An Invoice shall contain the Buyer name (BT-44).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt der Name des Käufers (BT-44). | The buyer name (BT-44) is missing from the invoice. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass jede Rechnung den Namen des Käufers enthält. | NoCap has not yet determined whether this point matters for VAT. The rule says every invoice must contain the buyer name. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die den Namen des Käufers enthält. | Ask the sender for a corrected invoice that includes the buyer name. |

Grounded check looks for (one word per group): DE Name · Käufer | EN buyer · name

## BR-27

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-negative-item-price`

Business terms: BT-146

**What the model is given**

> [BR-27]-The Item net price (BT-146) shall NOT be negative.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Nettopreis eines Artikels (BT-146) ist negativ. | The item net price (BT-146) is negative. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel erlaubt keinen negativen Nettopreis für einen Artikel. | NoCap has not yet determined whether this point matters for VAT. The rule does not allow a negative net price for an item. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der Nettopreis jedes Artikels nicht negativ ist. | Ask the sender for a corrected invoice in which no item net price is negative. |

Grounded check looks for (one word per group): DE Nettopreis · negativ | EN net price · negative

## BR-29

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-invoice-period-end-before-start`

Business terms: BT-73, BT-74

**What the model is given**

> [BR-29]-If both Invoicing period start date (BT-73) and Invoicing period end date (BT-74) are given then the Invoicing period end date (BT-74) shall be later or equal to the Invoicing period start date (BT-73).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Das Enddatum des Abrechnungszeitraums (BT-74) liegt vor seinem Anfangsdatum (BT-73). | The invoicing period end date (BT-74) is before the invoicing period start date (BT-73). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass der Abrechnungszeitraum nicht vor seinem Anfang endet. | NoCap has not yet determined whether this point matters for VAT. The rule asks that the invoicing period does not end before it starts. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der das Enddatum des Abrechnungszeitraums gleich dem Anfangsdatum ist oder danach liegt. | Ask the sender for a corrected invoice in which the invoicing period end date is the same as or later than the start date. |

Grounded check looks for (one word per group): DE Abrechnungszeitraum · Enddatum / Ende | EN invoicing period · end date

## BR-30

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-line-period-end-before-start`, `zugferd-en16931-line-period-end-before-start`

Business terms: BT-134, BT-135

**What the model is given**

> [BR-30]-If both Invoice line period start date (BT-134) and Invoice line period end date (BT-135) are given then the Invoice line period end date (BT-135) shall be later or equal to the Invoice line period start date (BT-134).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Bei einer Rechnungsposition liegt das Enddatum des Abrechnungszeitraums (BT-135) vor seinem Anfangsdatum (BT-134). | For an invoice line, the line period end date (BT-135) is before the line period start date (BT-134). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass der Zeitraum einer Position nicht vor seinem Anfang endet. | NoCap has not yet determined whether this point matters for VAT. The rule asks that the period of an invoice line does not end before it starts. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der bei jeder Position das Enddatum des Zeitraums gleich dem Anfangsdatum ist oder danach liegt. | Ask the sender for a corrected invoice in which each line period end date is the same as or later than its start date. |

Grounded check looks for (one word per group): DE Position · Enddatum / Ende | EN line · end date

## BR-62

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-seller-e-address-without-scheme`

Business terms: BT-34

**What the model is given**

> [BR-62]-The Seller electronic address (BT-34) shall have a Scheme identifier.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Bei der elektronischen Adresse des Verkäufers (BT-34) fehlt die Kennung des Schemas, also die Angabe, um welche Art von Adresse es sich handelt. | The seller electronic address (BT-34) has no scheme identifier, which says what kind of address it is. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt zu dieser Adresse immer eine Kennung des Schemas. | NoCap has not yet determined whether this point matters for VAT. The rule always asks for a scheme identifier with this address. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der die elektronische Adresse des Verkäufers eine Kennung des Schemas hat. | Ask the sender for a corrected invoice in which the seller electronic address has a scheme identifier. |

Grounded check looks for (one word per group): DE elektronische Adresse / elektronischen Adresse · Schema | EN electronic address · scheme

## BR-AE-02

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-reverse-charge-without-buyer-vat-id`, `ubl-reverse-charge-without-buyer-vat-id`, `zugferd-en16931-reverse-charge-without-buyer-vat-id`

Business terms: BG-25, BT-151, BT-31, BT-32, BT-63, BT-48, BT-47

**What the model is given**

> [BR-AE-02]-An Invoice that contains an Invoice line (BG-25) where the Invoiced item VAT category code (BT-151) is "Reverse charge" shall contain the Seller VAT Identifier (BT-31), the Seller Tax registration identifier (BT-32) and/or the Seller tax representative VAT identifier (BT-63) and the Buyer VAT identifier (BT-48) and/or the Buyer legal registration identifier (BT-47).

**who_should_fix_it:** `both`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Rechnungsposition hat die Kategorie „Reverse charge“ (BT-151), aber der Rechnung fehlt eine Kennung des Verkäufers (BT-31, BT-32 oder BT-63) oder eine Kennung des Käufers (Umsatzsteuer-Identifikationsnummer BT-48 oder Registrierungskennung BT-47). | An invoice line has the VAT category "reverse charge" (BT-151), but the invoice is missing an identifier of the seller (BT-31, BT-32 or BT-63) or an identifier of the buyer (VAT identifier BT-48 or registration identifier BT-47). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Bei dieser Kategorie verlangt die Regel eine Kennung von beiden Seiten, Verkäufer und Käufer. | NoCap has not yet determined whether this point matters for VAT. With this category, the rule asks for an identifier from both sides, seller and buyer. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit einer Kennung des Verkäufers und einer des Käufers. Fehlt die Kennung des Käufers, nennen Sie dem Absender Ihre Umsatzsteuer-Identifikationsnummer. | Ask the sender for a corrected invoice with an identifier of the seller and one of the buyer. If the buyer identifier is missing, give the sender your VAT identifier. |

Grounded check looks for (one word per group): DE Reverse charge · Kennung | EN reverse charge · identifier

## BR-AE-04

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-reverse-charge-without-buyer-vat-id`, `ubl-reverse-charge-without-buyer-vat-id`, `zugferd-en16931-reverse-charge-without-buyer-vat-id`

Business terms: BG-21, BT-102, BT-31, BT-32, BT-63, BT-48, BT-47

**What the model is given**

> [BR-AE-04]-An Invoice that contains a Document level charge (BG-21) where the Document level charge VAT category code (BT-102) is "Reverse charge" shall contain the Seller VAT Identifier (BT-31), the Seller tax registration identifier (BT-32) and/or the Seller tax representative VAT identifier (BT-63) and the Buyer VAT identifier (BT-48) and/or the Buyer legal registration identifier (BT-47).

**who_should_fix_it:** `both`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Zuschlag auf Rechnungsebene hat die Kategorie „Reverse charge“ (BT-102), aber der Rechnung fehlt eine Kennung des Verkäufers (BT-31, BT-32 oder BT-63) oder eine Kennung des Käufers (Umsatzsteuer-Identifikationsnummer BT-48 oder Registrierungskennung BT-47). | A document level charge has the VAT category "reverse charge" (BT-102), but the invoice is missing an identifier of the seller (BT-31, BT-32 or BT-63) or an identifier of the buyer (VAT identifier BT-48 or registration identifier BT-47). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Bei dieser Kategorie verlangt die Regel eine Kennung von beiden Seiten, Verkäufer und Käufer. | NoCap has not yet determined whether this point matters for VAT. With this category, the rule asks for an identifier from both sides, seller and buyer. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit einer Kennung des Verkäufers und einer des Käufers. Fehlt die Kennung des Käufers, nennen Sie dem Absender Ihre Umsatzsteuer-Identifikationsnummer. | Ask the sender for a corrected invoice with an identifier of the seller and one of the buyer. If the buyer identifier is missing, give the sender your VAT identifier. |

Grounded check looks for (one word per group): DE Reverse charge · Kennung | EN reverse charge · identifier

## BR-CL-01

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-unknown-invoice-type`

**What the model is given**

> [BR-CL-01]-The document type code MUST be coded by the invoice and credit note related code lists of UNTDID 1001.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Code für die Dokumentart ist keiner der Codes, die die Codeliste UNTDID 1001 für Rechnungen und Gutschriften erlaubt. | The document type code is not one of the codes that the UNTDID 1001 code list allows for invoices and credit notes. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Der Code sagt der Software, um welche Art von Dokument es sich handelt. | NoCap has not yet determined whether this point matters for VAT. The code tells software what kind of document this is. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit einem Code für die Dokumentart aus der Liste UNTDID 1001 für Rechnungen oder Gutschriften. | Ask the sender for a corrected invoice with a document type code from the UNTDID 1001 list for invoices or credit notes. |

Grounded check looks for (one word per group): DE Dokumentart / Dokumenttyp / Rechnungsart | EN document type

## BR-CL-04

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-unknown-currency`, `ubl-unknown-currency`

**What the model is given**

> [BR-CL-04]-Invoice currency code MUST be coded using ISO code list 4217 alpha-3

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Währungscode der Rechnung ist kein Code aus drei Buchstaben aus der Liste ISO 4217. | The invoice currency code is not a three-letter code from the ISO 4217 list. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt den üblichen Code aus drei Buchstaben für die Währung. | NoCap has not yet determined whether this point matters for VAT. The rule asks for the standard three-letter code of the currency. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die die Währung als Code nach ISO 4217 mit drei Buchstaben angibt. | Ask the sender for a corrected invoice that gives the currency as an ISO 4217 code with three letters. |

Grounded check looks for (one word per group): DE Währung | EN currency

## BR-CL-10-tolerated

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: yes · from: `extension/04.05a-INVOICE_uncefact.xml`

**What the model is given**

> [BR-CL-10]-Any identifier identification scheme identifier MUST be coded using one of the ISO 6523 ICD list.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Kennung in der Rechnung gibt ein Schema an, das nicht in der Codeliste ISO 6523 ICD steht. | An identifier in the invoice names a scheme that is not on the ISO 6523 ICD code list. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Der offizielle Validator toleriert diesen Fehler derzeit. Das Schema sagt der Software, aus welchem Register oder Nummernsystem eine Kennung stammt. | NoCap has not yet determined whether this point matters for VAT. The official validator currently tolerates this error. The scheme tells software which register or numbering system an identifier comes from. |
| what_to_do | Weisen Sie den Absender auf diese Regel hin, damit Kennungen in seinen Rechnungen ein Schema aus der Liste ISO 6523 ICD angeben. | Tell the sender about this rule, so that identifiers in their invoices name a scheme from the ISO 6523 ICD list. |

Grounded check looks for (one word per group): DE Kennung · ISO 6523 | EN identifier · ISO 6523

## BR-CL-13-tolerated

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: yes · from: `technical-cases/cvd/02.01a-cvd_INVOICE_ubl.xml`, `technical-cases/cvd/02.01a-cvd_INVOICE_uncefact.xml`

**What the model is given**

> [BR-CL-13]-Item classification identifier identification scheme identifier MUST be coded using one of the UNTDID 7143 list.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Bei der Klassifizierung eines Artikels steht das angegebene Schema nicht in der Codeliste UNTDID 7143. | For the classification identifier of an item, the scheme it names is not on the UNTDID 7143 code list. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Der offizielle Validator toleriert diesen Fehler derzeit. Das Schema sagt der Software, aus welchem Klassifizierungssystem der Artikelcode stammt. | NoCap has not yet determined whether this point matters for VAT. The official validator currently tolerates this error. The scheme tells software which classification system the item code comes from. |
| what_to_do | Weisen Sie den Absender auf diese Regel hin, damit Artikelklassifizierungen ein Schema aus der Liste UNTDID 7143 angeben. | Tell the sender about this rule, so that item classifications name a scheme from the UNTDID 7143 list. |

Grounded check looks for (one word per group): DE Klassifi · UNTDID 7143 | EN classification · UNTDID 7143

## BR-CL-14

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-buyer-country-three-letters`

**What the model is given**

> [BR-CL-14]-Country codes in an invoice MUST be coded using ISO code list 3166-1

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Ländercode in der Rechnung ist kein Code aus der Liste ISO 3166-1. | A country code in the invoice is not a code from the ISO 3166-1 list. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt für jedes Land einen Code aus dieser Liste. | NoCap has not yet determined whether this point matters for VAT. The rule asks for a code from this list for every country. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jeder Ländercode aus der Liste ISO 3166-1 stammt. | Ask the sender for a corrected invoice in which every country code comes from the ISO 3166-1 list. |

Grounded check looks for (one word per group): DE Ländercode / Land | EN country

## BR-CL-16

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `zugferd-en16931-unknown-payment-means-code`

**What the model is given**

> [BR-CL-16]-Payment means in an invoice MUST be coded using UNTDID 4461 code list

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Zahlungsart in der Rechnung ist nicht mit einem Code aus der Liste UNTDID 4461 angegeben. | The payment means in the invoice is not given as a code from the UNTDID 4461 list. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt für die Zahlungsart einen Code aus dieser Liste. | NoCap has not yet determined whether this point matters for VAT. The rule asks for a code from this list for the payment means. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der die Zahlungsart mit einem Code aus der Liste UNTDID 4461 angegeben ist. | Ask the sender for a corrected invoice in which the payment means is given as a code from the UNTDID 4461 list. |

Grounded check looks for (one word per group): DE Zahlungsart | EN payment means

## BR-CL-21-tolerated

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: yes · from: `extension/04.05a-INVOICE_uncefact.xml`

**What the model is given**

> [BR-CL-21]-Item standard identifier scheme identifier MUST belong to the ISO 6523 ICD code list

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Bei der Standardkennung eines Artikels steht das angegebene Schema nicht in der Codeliste ISO 6523 ICD. | For the standard identifier of an item, the scheme it names is not on the ISO 6523 ICD code list. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Der offizielle Validator toleriert diesen Fehler derzeit. Das Schema sagt der Software, aus welchem Nummernsystem die Artikelkennung stammt. | NoCap has not yet determined whether this point matters for VAT. The official validator currently tolerates this error. The scheme tells software which numbering system the item identifier comes from. |
| what_to_do | Weisen Sie den Absender auf diese Regel hin, damit Artikelkennungen ein Schema aus der Liste ISO 6523 ICD angeben. | Tell the sender about this rule, so that item identifiers name a scheme from the ISO 6523 ICD list. |

Grounded check looks for (one word per group): DE Artikel · ISO 6523 | EN item · ISO 6523

## BR-CO-09

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-vat-id-without-country-code`

Business terms: BT-31, BT-63, BT-48

**What the model is given**

> [BR-CO-09]-The Seller VAT identifier (BT-31), the Seller tax representative VAT identifier (BT-63) and the Buyer VAT identifier (BT-48) shall have a prefix in accordance with ISO code ISO 3166-1 alpha-2 by which the country of issue may be identified. Nevertheless, Greece may use the prefix ‘EL’.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31), seines Steuervertreters (BT-63) oder des Käufers (BT-48) beginnt nicht mit dem Ländercode nach ISO 3166-1 alpha-2, zum Beispiel DE für Deutschland. | The VAT identifier of the seller (BT-31), of the seller's tax representative (BT-63) or of the buyer (BT-48) does not start with an ISO 3166-1 alpha-2 country code, for example DE for Germany. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Am Ländercode erkennt man, welcher Staat die Nummer vergeben hat. | NoCap has not yet determined whether this point matters for VAT. The country code shows which country issued the identifier. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jede Umsatzsteuer-Identifikationsnummer mit dem Ländercode beginnt. | Ask the sender for a corrected invoice in which every VAT identifier starts with its country code. |

Grounded check looks for (one word per group): DE Ländercode / Länderkennzeichen / Präfix | EN country code / prefix

## BR-CO-10

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `ubl-line-total-mismatch`

Business terms: BT-106, BT-131

**What the model is given**

> [BR-CO-10]-Sum of Invoice line net amount (BT-106) = Σ Invoice line net amount (BT-131).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Summe der Nettobeträge der Rechnungspositionen (BT-106) stimmt nicht mit der Summe der einzelnen Nettobeträge der Positionen (BT-131) überein. | The sum of the invoice line net amounts (BT-106) is not equal to the total of the net amounts of all invoice lines (BT-131). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass die Beträge der Positionen und die Summe zusammenpassen. | The invoice is missing something the law requires. The rule makes sure that the line amounts and the invoice total add up. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der die Summe der Nettobeträge zu den Beträgen der einzelnen Positionen passt. | Ask the sender for a corrected invoice in which the sum of the line net amounts matches the net amounts of the lines. |

Grounded check looks for (one word per group): DE Nettobetr · Position | EN net amount · line

## BR-CO-13

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `ubl-wrong-net-total`

Business terms: BT-109, BT-131, BT-107, BT-108

**What the model is given**

> [BR-CO-13]-Invoice total amount without VAT (BT-109) = Σ Invoice line net amount (BT-131) - Sum of allowances on document level (BT-107) + Sum of charges on document level (BT-108).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Gesamtbetrag ohne Umsatzsteuer (BT-109) ist nicht gleich der Summe der Nettobeträge der Positionen (BT-131) minus der Nachlässe (BT-107) plus der Zuschläge (BT-108) auf Dokumentenebene. | The invoice total without VAT (BT-109) is not equal to the sum of the invoice line net amounts (BT-131) minus the document level allowances (BT-107) plus the document level charges (BT-108). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass der Nettobetrag der Rechnung aus den Positionen, Nachlässen und Zuschlägen folgt. | The invoice is missing something the law requires. The rule makes sure that the invoice's net total follows from its lines, allowances and charges. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der Gesamtbetrag ohne Umsatzsteuer zu den Positionen, Nachlässen und Zuschlägen passt. | Ask the sender for a corrected invoice in which the total without VAT matches the lines, allowances and charges. |

Grounded check looks for (one word per group): DE ohne Umsatzsteuer / Nettogesamt / Gesamtbetrag ohne | EN without VAT / net total

## BR-CO-14

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `ubl-wrong-vat-amount`

Business terms: BT-110, BT-117

**What the model is given**

> [BR-CO-14]-Invoice total VAT amount (BT-110) = Σ VAT category tax amount (BT-117).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Umsatzsteuerbetrag der Rechnung (BT-110) ist nicht gleich der Summe der Steuerbeträge je Umsatzsteuerkategorie (BT-117). | The invoice total VAT amount (BT-110) is not equal to the sum of the VAT amounts per VAT category (BT-117). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass die Steuersumme zur Aufschlüsselung nach Kategorien passt. | The invoice is missing something the law requires. The rule makes sure that the VAT total matches the VAT breakdown. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der gesamte Umsatzsteuerbetrag gleich der Summe der Steuerbeträge je Kategorie ist. | Ask the sender for a corrected invoice in which the total VAT amount equals the sum of the VAT amounts per category. |

Grounded check looks for (one word per group): DE Steuerbetr · kategorie | EN VAT amount · categor

## BR-CO-15

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-grand-total-mismatch`, `cii-unknown-currency`, `ubl-unknown-currency`, `ubl-wrong-net-total`

Business terms: BT-112, BT-109, BT-110

**What the model is given**

> [BR-CO-15]-Invoice total amount with VAT (BT-112) = Invoice total amount without VAT (BT-109) + Invoice total VAT amount (BT-110).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Rechnungsbetrag mit Umsatzsteuer (BT-112) ist nicht gleich der Summe ohne Umsatzsteuer (BT-109) plus dem Umsatzsteuerbetrag (BT-110). | The invoice total with VAT (BT-112) is not equal to the total without VAT (BT-109) plus the total VAT amount (BT-110). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass die Summen der Rechnung zusammenpassen. | The invoice is missing something the law requires. The rule makes sure that the totals of the invoice add up. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der Betrag mit Umsatzsteuer gleich dem Betrag ohne Umsatzsteuer plus dem Steuerbetrag ist. | Ask the sender for a corrected invoice in which the total with VAT is the total without VAT plus the VAT amount. |

Grounded check looks for (one word per group): DE Betrag / Summe · Umsatzsteuer / MwSt | EN total · VAT

## BR-CO-16

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-grand-total-mismatch`

Business terms: BT-115, BT-112, BT-113, BT-114

**What the model is given**

> [BR-CO-16]-Amount due for payment (BT-115) = Invoice total amount with VAT (BT-112) -Paid amount (BT-113) +Rounding amount (BT-114).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der fällige Zahlbetrag (BT-115) ist nicht gleich dem Rechnungsbetrag mit Umsatzsteuer (BT-112) minus dem bereits gezahlten Betrag (BT-113) plus dem Rundungsbetrag (BT-114). | The amount due for payment (BT-115) is not equal to the invoice total with VAT (BT-112) minus the paid amount (BT-113) plus the rounding amount (BT-114). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel stellt sicher, dass sich der Zahlbetrag aus dem Rechnungsbetrag ergibt. | NoCap has not yet determined whether this point matters for VAT. The rule makes sure that the amount to pay follows from the invoice total. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der Zahlbetrag gleich dem Betrag mit Umsatzsteuer minus bereits gezahlter Beträge plus einer Rundung ist. | Ask the sender for a corrected invoice in which the amount due is the total with VAT minus amounts already paid plus any rounding. |

Grounded check looks for (one word per group): DE Zahlbetrag | EN amount due

## BR-CO-16-tolerated

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: yes · from: `extension/05.01a-INVOICE_ubl.xml`

Business terms: BT-115, BT-112, BT-113, BT-114

**What the model is given**

> [BR-CO-16]-Amount due for payment (BT-115) = Invoice total amount with VAT (BT-112) -Paid amount (BT-113) +Rounding amount (BT-114).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der fällige Zahlbetrag (BT-115) ist nicht gleich dem Rechnungsbetrag mit Umsatzsteuer (BT-112) minus dem bereits gezahlten Betrag (BT-113) plus dem Rundungsbetrag (BT-114). | The amount due for payment (BT-115) is not equal to the invoice total with VAT (BT-112) minus the paid amount (BT-113) plus the rounding amount (BT-114). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Der offizielle Validator toleriert diesen Fehler derzeit. Die Regel stellt sicher, dass sich der Zahlbetrag aus dem Rechnungsbetrag ergibt. | NoCap has not yet determined whether this point matters for VAT. The official validator currently tolerates this error. The rule makes sure that the amount to pay follows from the invoice total. |
| what_to_do | Weisen Sie den Absender auf diese Regel hin, damit seine Rechnungen den Zahlbetrag als Betrag mit Umsatzsteuer minus bereits gezahlter Beträge plus einer Rundung angeben. | Tell the sender about this rule, so that their invoices state the amount due as the total with VAT minus amounts already paid plus any rounding. |

Grounded check looks for (one word per group): DE Zahlbetrag | EN amount due

## BR-CO-17

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-wrong-vat-rate`

Business terms: BT-117, BT-116, BT-119

**What the model is given**

> [BR-CO-17]-VAT category tax amount (BT-117) = VAT category taxable amount (BT-116) x (VAT category rate (BT-119) / 100), rounded to two decimals.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Aufschlüsselung nach Umsatzsteuerkategorien ist der Steuerbetrag (BT-117) nicht gleich dem steuerpflichtigen Betrag (BT-116) mal dem Steuersatz (BT-119), auf zwei Nachkommastellen gerundet. | In the VAT breakdown, the VAT category tax amount (BT-117) is not equal to the taxable amount (BT-116) times the VAT rate (BT-119), rounded to two decimals. |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass der Steuerbetrag aus Betrag und Steuersatz folgt. | The invoice is missing something the law requires. The rule makes sure that the VAT amount follows from the taxable amount and the rate. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der Steuerbetrag, steuerpflichtiger Betrag und Steuersatz jeder Kategorie zusammenpassen. | Ask the sender for a corrected invoice in which the VAT amount, taxable amount and rate of each category agree. |

Grounded check looks for (one word per group): DE Steuerbetr · Steuersatz | EN VAT amount / tax amount · rate

## BR-DE-1

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-no-payment-instructions`

Business terms: BG-16

**What the model is given**

> [BR-DE-1] Eine Rechnung (INVOICE) muss Angaben zu "PAYMENT INSTRUCTIONS" (BG-16) enthalten.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Rechnung enthält keine Zahlungsanweisungen (BG-16). XRechnung verlangt diese Angaben in jeder Rechnung. | The invoice contains no payment instructions (BG-16). XRechnung requires them in every invoice. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass jede Rechnung angibt, wie sie bezahlt werden soll. | NoCap has not yet determined whether this point matters for VAT. The rule says every invoice must say how it is to be paid. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit den Zahlungsanweisungen, zum Beispiel der Zahlungsart und dem Konto für die Zahlung. | Ask the sender for a corrected invoice that includes the payment instructions, for example the payment method and the account to pay to. |

Grounded check looks for (one word per group): DE Zahlungsanweisung / Zahlungsangaben / Zahlungsinformation | EN payment instructions

## BR-DE-15

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `other_business_rule` · tolerated: no · from: `cii-no-buyer-reference`, `ubl-no-buyer-reference`

Business terms: BT-10

**What the model is given**

> [BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.

**who_should_fix_it:** `both`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt die Käuferreferenz (BT-10). XRechnung verlangt dieses Feld in jeder Rechnung. | The invoice does not contain the buyer reference (BT-10). XRechnung requires this field in every invoice. |
| why_it_matters | Technisch fehlerhaft, aber dieser Punkt ist für die Umsatzsteuer nicht relevant. Die Regel verlangt, dass dieses Feld immer übermittelt wird. | Technically invalid, but this point is not relevant for VAT. The rule says this field must always be sent. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit der Käuferreferenz (BT-10). Wenn Sie dem Absender eine Referenz für Ihre Bestellungen genannt haben, teilen Sie ihm mit, welche er angeben soll. | Ask the sender for a corrected invoice that includes the buyer reference (BT-10). If you gave the sender a reference for your orders, tell them which one to use. |

Grounded check looks for (one word per group): DE Käuferreferenz / Referenz des Käufers / Buyer reference | EN buyer reference

## BR-DE-16

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-no-seller-vat-id`, `ubl-no-seller-vat-id`

Business terms: BT-31, BT-32, BG-11

**What the model is given**

> [BR-DE-16] Wenn in einer Rechnung die Steuercodes S, Z, E, AE, K, G, L oder M verwendet werden, muss mindestens eines der Elemente "Seller VAT identifier" (BT-31), "Seller tax registration identifier" (BT-32) oder "SELLER TAX REPRESENTATIVE PARTY" (BG-11) übermittelt werden.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Rechnung verwendet einen Steuercode (zum Beispiel S, Z oder E), enthält aber weder die Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31) noch seine Steuernummer (BT-32) noch Angaben zu einem Steuervertreter (BG-11). | The invoice uses a VAT category code (such as S, Z or E) but contains none of the seller's VAT identifier (BT-31), the seller's tax registration identifier (BT-32) or details of a seller tax representative (BG-11). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Bei diesen Steuercodes verlangt die Regel mindestens eine dieser Angaben zum Verkäufer. | The invoice is missing something the law requires. With these VAT category codes, the rule asks for at least one of these details about the seller. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit der Umsatzsteuer-Identifikationsnummer oder der Steuernummer des Verkäufers. | Ask the sender for a corrected invoice that includes the seller's VAT identifier or tax registration identifier. |

Grounded check looks for (one word per group): DE Umsatzsteuer-Identifikationsnummer / USt-IdNr / Steuernummer | EN VAT identifier

## BR-DE-18

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-malformed-skonto`

Business terms: BT-20, BT-115

**What the model is given**

> [BR-DE-18] Skonto Zeilen in {name()} müssen diesem regulärem Ausdruck entsprechen: {$XR-SKONTO-REGEX}. Die Informationen zur Gewährung von Skonto müssen wie folgt im Element "Payment terms" (BT-20) übermittelt werden: Anzugeben ist im ersten Segment "SKONTO", im zweiten "TAGE=n", im dritten "PROZENT=n". Prozentzahlen sind ohne Vorzeichen sowie mit Punkt getrennt von zwei Nachkommastellen anzugeben. Liegt dem zu berechnenden Betrag nicht BT-115, "fälliger Betrag" zugrunde, sondern nur ein Teil des fälligen Betrags der Rechnung, ist der Grundwert zur Berechnung von Skonto als viertes Segment "BASISBETRAG=n" gemäß dem semantischen Datentypen Amount anzugeben. Jeder Eintrag beginnt mit einer #, die Segmente sind mit einer # getrennt und eine Zeile schließt mit einer # ab. Am Ende einer vollständigen Skontoangabe muss ein XML-konformer Zeilenumbruch folgen. Alle Angaben zur Gewährung von Skonto müssen in Großbuchstaben gemacht werden. Zusätzliches Whitespace (Leerzeichen, Tabulatoren oder Zeilenumbrüche) ist nicht zulässig. Andere Zeichen oder Texte als in den oberen Vorgaben genannt sind nicht zulässig.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Skonto-Angabe in den Zahlungsbedingungen (BT-20) hat nicht das Format, das XRechnung vorschreibt, zum Beispiel ein Komma statt eines Punkts im Prozentwert, ein Leerzeichen oder Kleinbuchstaben. | A cash discount (Skonto) entry in the payment terms (BT-20) does not have the format XRechnung requires, for example a comma instead of a point in the percentage, a space, or lower-case letters. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nur im vorgeschriebenen Format kann Software den Skonto automatisch lesen. | NoCap has not yet determined whether this point matters for VAT. Software can only read the discount automatically when it has the required format. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der die Skonto-Angabe dem XRechnung-Format folgt, oder klären Sie den Skonto direkt mit dem Absender. | Ask the sender for a corrected invoice in which the Skonto entry follows the XRechnung format, or agree the discount directly with the sender. |

Grounded check looks for (one word per group): DE Skonto | EN Skonto / cash discount

## BR-DE-3

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `ubl-no-seller-city`

Business terms: BT-37

**What the model is given**

> [BR-DE-3] Das Element "Seller city" (BT-37) muss übermittelt werden.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt der Ort des Verkäufers (BT-37). | The seller's city (BT-37) is missing from the invoice. |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel verlangt, dass dieses Feld immer übermittelt wird. | The invoice is missing something the law requires. The rule says this field must always be sent. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die den Ort in der Anschrift des Verkäufers enthält. | Ask the sender for a corrected invoice that includes the city in the seller's address. |

Grounded check looks for (one word per group): DE Ort / Stadt / Seller city | EN city

## BR-DE-4

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-no-seller-postcode`

Business terms: BT-38

**What the model is given**

> [BR-DE-4] Das Element "Seller post code" (BT-38) muss übermittelt werden.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt die Postleitzahl des Verkäufers (BT-38). | The seller's post code (BT-38) is missing from the invoice. |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel verlangt, dass dieses Feld immer übermittelt wird. | The invoice is missing something the law requires. The rule says this field must always be sent. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die die Postleitzahl in der Anschrift des Verkäufers enthält. | Ask the sender for a corrected invoice that includes the post code in the seller's address. |

Grounded check looks for (one word per group): DE Postleitzahl / PLZ | EN post code / postcode / postal code

## BR-DE-7

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-no-seller-email`

Business terms: BT-43

**What the model is given**

> [BR-DE-7] Das Element "Seller contact email address" (BT-43) muss übermittelt werden.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt die E-Mail-Adresse des Ansprechpartners beim Verkäufer (BT-43). | The seller's contact e-mail address (BT-43) is missing from the invoice. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass dieses Feld immer übermittelt wird. | NoCap has not yet determined whether this point matters for VAT. The rule says this field must always be sent. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit einer E-Mail-Adresse des Ansprechpartners beim Verkäufer. | Ask the sender for a corrected invoice that includes an e-mail address for the seller's contact. |

Grounded check looks for (one word per group): DE E-Mail / Email | EN e-mail / email

## BR-DE-8

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `ubl-no-buyer-city`

Business terms: BT-52

**What the model is given**

> [BR-DE-8] Das Element "Buyer city" (BT-52) muss übermittelt werden.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt der Ort des Käufers (BT-52). | The buyer's city (BT-52) is missing from the invoice. |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel verlangt, dass dieses Feld immer übermittelt wird. | The invoice is missing something the law requires. The rule says this field must always be sent. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die den Ort in der Anschrift des Käufers enthält. | Ask the sender for a corrected invoice that includes the city in the buyer's address. |

Grounded check looks for (one word per group): DE Ort / Stadt / Buyer city | EN city

## BR-DE-9

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-no-buyer-postcode`

Business terms: BT-53

**What the model is given**

> [BR-DE-9] Das Element "Buyer post code" (BT-53) muss übermittelt werden.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Rechnung fehlt die Postleitzahl des Käufers (BT-53). | The buyer's post code (BT-53) is missing from the invoice. |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel verlangt, dass dieses Feld immer übermittelt wird. | The invoice is missing something the law requires. The rule says this field must always be sent. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die die Postleitzahl in der Anschrift des Käufers enthält. | Ask the sender for a corrected invoice that includes the post code in the buyer's address. |

Grounded check looks for (one word per group): DE Postleitzahl / PLZ | EN post code / postcode / postal code

## BR-DEC-23

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-line-amount-with-three-decimals`, `ubl-line-amount-with-three-decimals`, `zugferd-en16931-line-amount-with-three-decimals`

Business terms: BT-131

**What the model is given**

> [BR-DEC-23]-The allowed maximum number of decimals for the Invoice line net amount (BT-131) is 2.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Der Nettobetrag einer Rechnungsposition (BT-131) hat mehr als 2 Nachkommastellen. Erlaubt sind höchstens 2. | The net amount of an invoice line (BT-131) has more than 2 decimals. At most 2 are allowed. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nach der Regel darf der Nettobetrag einer Position höchstens 2 Nachkommastellen haben. | NoCap has not yet determined whether this point matters for VAT. According to the rule, the net amount of a line may have at most 2 decimals. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der Nettobetrag jeder Position höchstens 2 Nachkommastellen hat. | Ask the sender for a corrected invoice in which every line's net amount has at most 2 decimals. |

Grounded check looks for (one word per group): DE Nettobetrag · Nachkommastellen | EN net amount · decimals

## BR-DEX-03

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-extension-subline-without-vat`

**What the model is given**

> [BR-DEX-03] Eine Sub Invoice Line (BG-DEX-01) muss genau eine "SUB INVOICE LINE VAT INFORMATION" (BG-DEX-06) enthalten.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Unterposition (Sub Invoice Line, BG-DEX-01) enthält keine oder mehr als eine Umsatzsteuerangabe (BG-DEX-06). Verlangt ist genau eine. | A sub invoice line (BG-DEX-01) contains no VAT information (BG-DEX-06), or more than one. Exactly one is required. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nach der Regel muss jede Unterposition genau eine Umsatzsteuerangabe enthalten. | NoCap has not yet determined whether this point matters for VAT. According to the rule, each sub invoice line must contain exactly one VAT information. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jede Unterposition genau eine Umsatzsteuerangabe enthält. | Ask the sender for a corrected invoice in which each sub invoice line contains exactly one VAT information. |

Grounded check looks for (one word per group): DE Unterposition · Umsatzsteuerangabe | EN sub invoice line · VAT information

## BR-E-10

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-exempt-without-reason`

Business terms: BG-23, BT-118, BT-121, BT-120

**What the model is given**

> [BR-E-10]-A VAT breakdown (BG-23) with VAT Category code (BT-118) "Exempt from VAT" shall have a VAT exemption reason code (BT-121) or a VAT exemption reason text (BT-120).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Aufschlüsselung für die Kategorie „Exempt from VAT“ (BT-118) nennt keinen Grund für die Steuerbefreiung, weder als Code (BT-121) noch als Text (BT-120). | The VAT breakdown with the category "exempt from VAT" (BT-118) gives no VAT exemption reason, neither as a code (BT-121) nor as text (BT-120). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel verlangt, dass eine Aufschlüsselung mit dieser Kategorie einen Befreiungsgrund nennt. | NoCap has not yet determined whether this point matters for VAT. The rule asks that a VAT breakdown with this category gives an exemption reason. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die bei der Kategorie „Exempt from VAT“ einen Befreiungsgrund nennt, als Code oder als Text. | Ask the sender for a corrected invoice that gives an exemption reason for the "exempt from VAT" category, as a code or as text. |

Grounded check looks for (one word per group): DE befreiung · Exempt | EN exemption reason · exempt

## BR-IC-02

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-intra-community-without-buyer-vat-id`, `ubl-intra-community-without-buyer-vat-id`, `zugferd-en16931-intra-community-without-buyer-vat-id`

Business terms: BG-25, BT-151, BT-31, BT-63, BT-48

**What the model is given**

> [BR-IC-02]-An Invoice that contains an Invoice line (BG-25) where the Invoiced item VAT category code (BT-151) is "Intra-community supply" shall contain the Seller VAT Identifier (BT-31) or the Seller tax representative VAT identifier (BT-63) and the Buyer VAT identifier (BT-48).

**who_should_fix_it:** `both`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Rechnungsposition hat die Kategorie „Intra-community supply“ (BT-151), aber der Rechnung fehlt die Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31) oder seines Steuervertreters (BT-63) oder die Umsatzsteuer-Identifikationsnummer des Käufers (BT-48). | An invoice line has the VAT category "intra-community supply" (BT-151), but the invoice is missing the VAT identifier of the seller (BT-31) or of the seller's tax representative (BT-63), or the buyer's VAT identifier (BT-48). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Bei dieser Kategorie verlangt die Regel die Umsatzsteuer-Identifikationsnummer von beiden Seiten, Verkäufer und Käufer. | NoCap has not yet determined whether this point matters for VAT. With this category, the rule asks for a VAT identifier from both sides, seller and buyer. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit beiden Umsatzsteuer-Identifikationsnummern. Fehlt die des Käufers, nennen Sie dem Absender Ihre Umsatzsteuer-Identifikationsnummer. | Ask the sender for a corrected invoice with both VAT identifiers. If the buyer's is missing, give the sender your VAT identifier. |

Grounded check looks for (one word per group): DE Intra-community supply · Umsatzsteuer-Identifikationsnummer | EN intra-community supply · VAT identifier

## BR-O-02

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-not-subject-to-vat-with-seller-vat-id`, `ubl-not-subject-to-vat-with-seller-vat-id`, `zugferd-en16931-not-subject-to-vat-with-seller-vat-id`

Business terms: BG-25, BT-151, BT-31, BT-63, BT-48

**What the model is given**

> [BR-O-02]-An Invoice that contains an Invoice line (BG-25) where the Invoiced item VAT category code (BT-151) is "Not subject to VAT" shall not contain the Seller VAT identifier (BT-31), the Seller tax representative VAT identifier (BT-63) or the Buyer VAT identifier (BT-48).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Rechnungsposition hat die Kategorie „Not subject to VAT“ (BT-151), aber die Rechnung enthält eine Umsatzsteuer-Identifikationsnummer: die des Verkäufers (BT-31), die seines Steuervertreters (BT-63) oder die des Käufers (BT-48). Bei dieser Kategorie ist das nicht erlaubt. | An invoice line has the VAT category "not subject to VAT" (BT-151), but the invoice contains a VAT identifier: the seller's (BT-31), the seller's tax representative's (BT-63) or the buyer's (BT-48). This category may not have one. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nach der Regel passen diese Kategorie und eine Umsatzsteuer-Identifikationsnummer nicht zusammen. | NoCap has not yet determined whether this point matters for VAT. According to the rule, this category and a VAT identifier do not go together. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung ohne diese Umsatzsteuer-Identifikationsnummern. | Ask the sender for a corrected invoice without these VAT identifiers. |

Grounded check looks for (one word per group): DE Not subject to VAT · Umsatzsteuer-Identifikationsnummer | EN not subject to VAT · VAT identifier

## BR-S-02

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-no-seller-vat-id`, `ubl-no-seller-vat-id`

Business terms: BG-25, BT-151, BT-31, BT-32, BT-63

**What the model is given**

> [BR-S-02]-An Invoice that contains an Invoice line (BG-25) where the Invoiced item VAT category code (BT-151) is "Standard rated" shall contain the Seller VAT Identifier (BT-31), the Seller tax registration identifier (BT-32) and/or the Seller tax representative VAT identifier (BT-63).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Rechnung hat eine Position mit der Umsatzsteuerkategorie „Standard rated“ (BT-151), aber sie enthält weder die Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31) noch seine Steuernummer (BT-32) noch die Umsatzsteuer-Identifikationsnummer seines Steuervertreters (BT-63). | The invoice has a line with the VAT category "standard rated" (BT-151), but it gives none of the seller's VAT identifier (BT-31), the seller's tax registration identifier (BT-32) or the VAT identifier of the seller's tax representative (BT-63). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Hat eine Position den Normalsatz, verlangt die Regel eine dieser Nummern. | The invoice is missing something the law requires. When an invoice line is standard rated, the rule asks for one of these identifiers. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung mit der Umsatzsteuer-Identifikationsnummer oder der Steuernummer des Verkäufers. | Ask the sender for a corrected invoice that includes the seller's VAT identifier or tax registration identifier. |

Grounded check looks for (one word per group): DE Umsatzsteuer-Identifikationsnummer / USt-IdNr / Steuernummer | EN VAT identifier

## BR-S-08

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-wrong-vat-rate`

Business terms: BT-119, BT-118, BT-116, BG-23, BT-131, BT-99, BT-92, BT-151, BT-102, BT-95, BT-152, BT-103, BT-96

**What the model is given**

> [BR-S-08]-For each different value of VAT category rate (BT-119) where the VAT category code (BT-118) is "Standard rated", the VAT category taxable amount (BT-116) in a VAT breakdown (BG-23) shall equal the sum of Invoice line net amounts (BT-131) plus the sum of document level charge amounts (BT-99) minus the sum of document level allowance amounts (BT-92) where the VAT category code (BT-151, BT-102, BT-95) is "Standard rated" and the VAT rate (BT-152, BT-103, BT-96) equals the VAT category rate (BT-119).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Für einen Steuersatz der Kategorie „Standard rated“ ist der steuerpflichtige Betrag in der Aufschlüsselung (BT-116) nicht gleich der Summe der Nettobeträge der Positionen (BT-131) mit diesem Steuersatz, plus Zuschläge (BT-99) und minus Nachlässe (BT-92) mit diesem Steuersatz. | For a standard rated VAT rate, the taxable amount in the VAT breakdown (BT-116) is not equal to the sum of the line net amounts (BT-131) with that rate, plus the charges (BT-99) and minus the allowances (BT-92) with that rate. |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass die Aufschlüsselung je Steuersatz zu den Positionen passt. | The invoice is missing something the law requires. The rule makes sure that the breakdown per VAT rate matches the invoice lines. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der steuerpflichtige Betrag je Steuersatz zu den Positionen mit diesem Steuersatz passt. | Ask the sender for a corrected invoice in which the taxable amount per VAT rate matches the lines with that rate. |

Grounded check looks for (one word per group): DE steuerpflichtige · Steuersatz | EN taxable amount · rate

## BR-S-09

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `vat_relevant` · tolerated: no · from: `cii-wrong-vat-rate`

Business terms: BT-117, BG-23, BT-118, BT-116, BT-119

**What the model is given**

> [BR-S-09]-The VAT category tax amount (BT-117) in a VAT breakdown (BG-23) where VAT category code (BT-118) is "Standard rated" shall equal the VAT category taxable amount (BT-116) multiplied by the VAT category rate (BT-119).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | In der Aufschlüsselung für die Kategorie „Standard rated“ ist der Steuerbetrag (BT-117) nicht gleich dem steuerpflichtigen Betrag (BT-116) mal dem Steuersatz (BT-119). | In the VAT breakdown for the category "standard rated", the VAT category tax amount (BT-117) is not equal to the taxable amount (BT-116) multiplied by the VAT rate (BT-119). |
| why_it_matters | Der Rechnung fehlt etwas, das das Gesetz verlangt. Die Regel stellt sicher, dass die Steuer zum Normalsatz aus Betrag und Steuersatz folgt. | The invoice is missing something the law requires. The rule makes sure that standard rated VAT follows from the taxable amount and the rate. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der der Steuerbetrag gleich dem steuerpflichtigen Betrag mal dem Steuersatz ist. | Ask the sender for a corrected invoice in which the VAT amount equals the taxable amount times the rate. |

Grounded check looks for (one word per group): DE Steuerbetr · Steuersatz | EN VAT amount / tax amount · rate

## BR-S-10

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-exemption-reason-on-standard-rate`

Business terms: BG-23, BT-118, BT-121, BT-120

**What the model is given**

> [BR-S-10]-A VAT breakdown (BG-23) with VAT Category code (BT-118) "Standard rate" shall not have a VAT exemption reason code (BT-121) or VAT exemption reason text (BT-120).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Aufschlüsselung für die Kategorie „Standard rate“ (BT-118) enthält einen Grund für eine Steuerbefreiung, als Code (BT-121) oder als Text (BT-120). Bei dieser Kategorie ist das nicht erlaubt. | The VAT breakdown with the category "standard rate" (BT-118) has a VAT exemption reason, as a code (BT-121) or as text (BT-120). This category may not have one. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Ein Befreiungsgrund passt nicht zu einem Betrag, auf den Umsatzsteuer berechnet wird. | NoCap has not yet determined whether this point matters for VAT. An exemption reason does not fit an amount on which VAT is charged. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung ohne Befreiungsgrund bei der Kategorie „Standard rate“. | Ask the sender for a corrected invoice without an exemption reason for the "standard rate" category. |

Grounded check looks for (one word per group): DE Befreiung | EN exemption

## BR-Z-05

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-zero-rated-line-with-vat-rate`, `ubl-zero-rated-line-with-vat-rate`, `zugferd-en16931-zero-rated-line-with-vat-rate`

Business terms: BG-25, BT-151, BT-152

**What the model is given**

> [BR-Z-05]-In an Invoice line (BG-25) where the Invoiced item VAT category code (BT-151) is "Zero rated" the Invoiced item VAT rate (BT-152) shall be 0 (zero).

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Rechnungsposition hat die Kategorie „Zero rated“ (BT-151), aber ihr Steuersatz (BT-152) ist nicht 0. Bei dieser Kategorie muss der Steuersatz der Position 0 sein. | An invoice line has the VAT category "zero rated" (BT-151), but its VAT rate (BT-152) is not 0. With this category the line's VAT rate must be 0. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nach der Regel passen diese Kategorie und ein anderer Steuersatz als 0 nicht zusammen. | NoCap has not yet determined whether this point matters for VAT. According to the rule, this category and a VAT rate other than 0 do not go together. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der Kategorie und Steuersatz dieser Position zusammenpassen. | Ask the sender for a corrected invoice in which this line's category and VAT rate match. |

Grounded check looks for (one word per group): DE Zero rated · Steuersatz | EN zero rated · VAT rate

## CII-DT-097

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-iso-date-format`

**What the model is given**

> [CII-DT-097] - Date time string with format attribute 102 shall be YYYYMMDD.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Datum in der Rechnung ist mit dem Format 102 gekennzeichnet, aber nicht als YYYYMMDD geschrieben (Jahr, Monat und Tag ohne Trennzeichen). | A date in the invoice is marked with format 102 but is not written as YYYYMMDD (year, month and day without separators). |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Format 102 bedeutet, dass das Datum als acht Ziffern YYYYMMDD geschrieben wird. | NoCap has not yet determined whether this point matters for VAT. Format 102 means that the date is written as eight digits, YYYYMMDD. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jedes Datum mit Format 102 als YYYYMMDD geschrieben ist. | Ask the sender for a corrected invoice in which every date with format 102 is written as YYYYMMDD. |

Grounded check looks for (one word per group): DE Datum · YYYYMMDD | EN date · YYYYMMDD

## CII-SR-455

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-seller-with-two-contacts`, `zugferd-en16931-seller-with-two-contacts`

**What the model is given**

> [CII-SR-455] - DefinedTradeContact of SellerTradeParty shall exist maximum once

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Rechnung enthält für den Verkäufer mehr als einen Kontakt (DefinedTradeContact). Erlaubt ist höchstens einer. | The invoice contains more than one contact (DefinedTradeContact) for the seller. At most one is allowed. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nach der Regel darf die Rechnung für den Verkäufer höchstens einen Kontakt enthalten. | NoCap has not yet determined whether this point matters for VAT. According to the rule, the invoice may contain at most one contact for the seller. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, die für den Verkäufer höchstens einen Kontakt enthält. | Ask the sender for a corrected invoice that contains at most one contact for the seller. |

Grounded check looks for (one word per group): DE Kontakt · Verkäufer | EN contact · seller

## PEPPOL-EN16931-R054

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `cii-unknown-currency`

Business terms: BT-6

**What the model is given**

> [PEPPOL-EN16931-R054]-Only one tax total amount must be provided where currency id equals tax currency code, if tax currency code (BT-6) is provided.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Wenn die Rechnung einen Code für die Währung der Umsatzsteuerbuchung (BT-6) angibt, darf sie in dieser Währung nur einen Steuergesamtbetrag enthalten. Der Validator hat festgestellt, dass das nicht so ist. | If the invoice gives a VAT accounting currency code (BT-6), it may contain only one tax total in that currency. The validator found that this is not the case. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel sorgt dafür, dass der Steuergesamtbetrag in dieser Währung eindeutig ist. | NoCap has not yet determined whether this point matters for VAT. The rule keeps the tax total in that currency unambiguous. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung und nennen Sie ihm diese Regel und die Währung der Umsatzsteuerbuchung (BT-6). | Ask the sender for a corrected invoice and point them to this rule and the VAT accounting currency (BT-6). |

Grounded check looks for (one word per group): DE Währung · Steuergesamtbetrag | EN currency · tax total

## UBL-DT-01

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-line-amount-with-three-decimals`

**What the model is given**

> [UBL-DT-01]-Amounts shall be decimal up to two fraction digits

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Betrag in der Rechnung hat mehr als 2 Nachkommastellen. Beträge dürfen höchstens 2 Nachkommastellen haben. | An amount in the invoice has more than 2 decimals. Amounts may have at most 2 decimals. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Die Regel gilt für jeden Betrag in der Rechnung, nicht nur für einen bestimmten. | NoCap has not yet determined whether this point matters for VAT. The rule applies to every amount in the invoice, not only to one particular amount. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jeder Betrag höchstens 2 Nachkommastellen hat. | Ask the sender for a corrected invoice in which every amount has at most 2 decimals. |

Grounded check looks for (one word per group): DE Betrag / Beträge · Nachkommastellen | EN amount · decimals

## UBL-SR-34

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `business_rules` · category `unclassified` · tolerated: no · from: `ubl-line-with-two-notes`

**What the model is given**

> [UBL-SR-34]-Invoice line note shall occur maximum once

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Eine Rechnungsposition enthält mehr als eine Notiz zur Position (Note). Erlaubt ist höchstens eine. | An invoice line contains more than one invoice line note (Note). At most one is allowed. |
| why_it_matters | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. Nach der Regel darf jede Rechnungsposition höchstens eine Notiz enthalten. | NoCap has not yet determined whether this point matters for VAT. According to the rule, each invoice line may contain at most one note. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jede Rechnungsposition höchstens eine Notiz enthält. | Ask the sender for a corrected invoice in which each invoice line contains at most one note. |

Grounded check looks for (one word per group): DE Notiz · Rechnungsposition | EN note · invoice line

## cvc-complex-type.2.2

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `schema` · category `format` · tolerated: no · from: `ubl-german-date-format`

**What the model is given**

> KoSIT's message, masked: Element 'cbc:IssueDate' must have no element [children], and the value must be valid.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Das Element für das Rechnungsdatum (cbc:IssueDate) enthält keinen Wert, den das Schema für dieses Element erlaubt. | The issue date element (cbc:IssueDate) does not hold a value of the kind the schema allows for it. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, was jedes Element enthalten darf. | This is not an e-invoice in the legal sense. The XML schema says what each element may contain. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der das Rechnungsdatum so geschrieben ist, wie das Schema es verlangt. | Ask the sender for a corrected invoice in which the issue date is written the way the schema requires. |

Grounded check looks for (one word per group): DE IssueDate / Rechnungsdatum | EN IssueDate / issue date

## cvc-complex-type.2.4.a

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `schema` · category `format` · tolerated: no · from: `ubl-no-invoice-number`

**What the model is given**

> KoSIT's message, masked: Invalid content was found starting with element '{"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":IssueDate}'. One of '{"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":ProfileExecutionID, "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":ID}' is expected.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die XML-Struktur stimmt nicht: Beim Element für das Rechnungsdatum (IssueDate) hat der Validator zuerst ein anderes Element erwartet, das Element ID. An dieser Stelle fehlt ein Element, das das Format verlangt. | The XML structure is out of order: at the issue date element (IssueDate) the validator expected another element first, the ID element. An element that the format requires is missing at this point. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Die Datei hat nicht die Struktur, die das XML-Schema des Formats erlaubt. | This is not an e-invoice in the legal sense. The file does not have the structure that the XML schema of the format allows. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Datei. Die Software des Absenders muss das fehlende Element (ID) vor dem Rechnungsdatum einfügen. | Ask the sender for a corrected file. The sender's software has to add the missing element (ID) before the issue date. |

Grounded check looks for (one word per group): DE IssueDate / Rechnungsdatum · erwartet | EN IssueDate / issue date · expected

## cvc-datatype-valid.1.2.1

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `schema` · category `format` · tolerated: no · from: `ubl-german-date-format`

**What the model is given**

> KoSIT's message, masked: '…' is not a valid value for 'date'.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Feld, das ein Datum enthalten muss, hat einen Wert, der für das XML-Schema kein gültiges Datum ist. | A field that must contain a date holds a value that is not a valid date for the XML schema. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Werte ein Datumsfeld haben darf. | This is not an e-invoice in the legal sense. The XML schema decides which values a date field may hold. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der jedes Datum so geschrieben ist, wie das XML-Schema es verlangt. | Ask the sender for a corrected invoice in which every date is written the way the XML schema requires. |

Grounded check looks for (one word per group): DE Datum | EN date

## generic-error

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Step `xml` · category `format` · tolerated: no · from: `ubl-truncated`

**What the model is given**

> KoSIT's message, masked: IOException while reading resource /in/…: SXXP0003   Error reported by XML parser: XML document structures must start and end within the same entity.

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Datei lässt sich nicht als XML lesen: Der XML-Parser hat festgestellt, dass die Struktur des Dokuments nicht vollständig ist, zum Beispiel weil die Datei endet, bevor jedes Element geschlossen ist. | The file cannot be read as XML: the XML parser found that the structure of the document is not complete, for example because the file ends before every element is closed. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Eine E-Rechnung muss eine vollständige, wohlgeformte XML-Datei sein, damit Software sie lesen kann. | This is not an e-invoice in the legal sense. An e-invoice has to be a complete, well-formed XML file so that software can read it. |
| what_to_do | Bitten Sie den Absender, die Datei noch einmal zu senden. Ist sie wieder unvollständig, muss die Software des Absenders eine vollständige XML-Datei erzeugen. | Ask the sender to send the file again. If it is incomplete again, the sender's software has to produce a complete XML file. |

Grounded check looks for (one word per group): DE XML · Struktur / vollständig | EN XML · structure / complete / closed

## template:cvc-complex-type.2.2

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Template for every `cvc-complex-type.2.2` error (step `schema`), not for one file. Each `{placeholder}` is filled with a name copied from the validator's message, and only if that name is defined in the pinned XML schemas (`schema_names.json`; `{type}` may also be an XML Schema built-in type such as `date`; `{attribute}` only an attribute name); otherwise the user sees KoSIT's own message. Tick only if the text is right whatever name is filled in.

Used only when KoSIT's masked message matches, as a whole: `Element '(?P<element>[^']+)' must have no element \[children\], and the value must be valid\.`

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Das Element {element} enthält nicht, was das XML-Schema für dieses Element erlaubt: Es darf keine weiteren Elemente enthalten, und sein Wert muss die Form haben, die das Schema vorgibt. | The element {element} does not hold what the XML schema allows for it: it may not contain other elements, and its value must have the form the schema sets. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, was jedes Element enthalten darf. | This is not an e-invoice in the legal sense. The XML schema says what each element may contain. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der das Element {element} so geschrieben ist, wie das XML-Schema es verlangt. | Ask the sender for a corrected invoice in which the element {element} is written the way the XML schema requires. |

**Filled in for a real message** (from `ubl-german-date-format`):

> KoSIT's message, masked: Element 'cbc:IssueDate' must have no element [children], and the value must be valid.

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Das Element cbc:IssueDate enthält nicht, was das XML-Schema für dieses Element erlaubt: Es darf keine weiteren Elemente enthalten, und sein Wert muss die Form haben, die das Schema vorgibt. | The element cbc:IssueDate does not hold what the XML schema allows for it: it may not contain other elements, and its value must have the form the schema sets. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, was jedes Element enthalten darf. | This is not an e-invoice in the legal sense. The XML schema says what each element may contain. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der das Element cbc:IssueDate so geschrieben ist, wie das XML-Schema es verlangt. | Ask the sender for a corrected invoice in which the element cbc:IssueDate is written the way the XML schema requires. |

## template:cvc-complex-type.2.4.a

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Template for every `cvc-complex-type.2.4.a` error (step `schema`), not for one file. Each `{placeholder}` is filled with a name copied from the validator's message, and only if that name is defined in the pinned XML schemas (`schema_names.json`; `{type}` may also be an XML Schema built-in type such as `date`; `{attribute}` only an attribute name); otherwise the user sees KoSIT's own message. Tick only if the text is right whatever name is filled in.

Used only when KoSIT's masked message matches, as a whole: `Invalid content was found starting with element '(?P<element>[^']+)'\. One of '(?P<expected>[^']+)' is expected\.`

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die XML-Struktur stimmt nicht: An der Stelle des Elements {element} hat der Validator eines dieser Elemente erwartet: {expected}. Dort fehlt ein Element, oder ein Element steht an der falschen Stelle. | The XML structure is out of order: where the element {element} is, the validator expected one of these elements: {expected}. An element is missing there, or an element is in the wrong place. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Elemente in welcher Reihenfolge vorkommen müssen. | This is not an e-invoice in the legal sense. The XML schema says which elements must appear and in which order. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Datei. Die Software des Absenders muss die Elemente in der Reihenfolge erzeugen, die das XML-Schema verlangt, und darf kein verlangtes Element weglassen. | Ask the sender for a corrected file. The sender's software has to write the elements in the order the XML schema requires and must not leave out any element it requires. |

**Filled in for a real message** (from `ubl-no-invoice-number`):

> KoSIT's message, masked: Invalid content was found starting with element '{"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":IssueDate}'. One of '{"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":ProfileExecutionID, "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":ID}' is expected.

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die XML-Struktur stimmt nicht: An der Stelle des Elements IssueDate hat der Validator eines dieser Elemente erwartet: ProfileExecutionID, ID. Dort fehlt ein Element, oder ein Element steht an der falschen Stelle. | The XML structure is out of order: where the element IssueDate is, the validator expected one of these elements: ProfileExecutionID, ID. An element is missing there, or an element is in the wrong place. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Elemente in welcher Reihenfolge vorkommen müssen. | This is not an e-invoice in the legal sense. The XML schema says which elements must appear and in which order. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Datei. Die Software des Absenders muss die Elemente in der Reihenfolge erzeugen, die das XML-Schema verlangt, und darf kein verlangtes Element weglassen. | Ask the sender for a corrected file. The sender's software has to write the elements in the order the XML schema requires and must not leave out any element it requires. |

## template:cvc-datatype-valid.1.2.1

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Template for every `cvc-datatype-valid.1.2.1` error (step `schema`), not for one file. Each `{placeholder}` is filled with a name copied from the validator's message, and only if that name is defined in the pinned XML schemas (`schema_names.json`; `{type}` may also be an XML Schema built-in type such as `date`; `{attribute}` only an attribute name); otherwise the user sees KoSIT's own message. Tick only if the text is right whatever name is filled in.

Used only when KoSIT's masked message matches, as a whole: `'…' is not a valid value for '(?P<type>[^']+)'\.`

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Wert in der Datei hat nicht die Form, die das XML-Schema für den Datentyp {type} verlangt. | A value in the file does not have the form the XML schema requires for the data type {type}. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Form ein Wert dieses Datentyps haben muss. | This is not an e-invoice in the legal sense. The XML schema sets which form a value of this data type must have. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der dieser Wert so geschrieben ist, wie das XML-Schema es für den Datentyp {type} verlangt. | Ask the sender for a corrected invoice in which this value is written the way the XML schema requires for the data type {type}. |

**Filled in for a real message** (from `ubl-german-date-format`):

> KoSIT's message, masked: '…' is not a valid value for 'date'.

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Ein Wert in der Datei hat nicht die Form, die das XML-Schema für den Datentyp date verlangt. | A value in the file does not have the form the XML schema requires for the data type date. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Form ein Wert dieses Datentyps haben muss. | This is not an e-invoice in the legal sense. The XML schema sets which form a value of this data type must have. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der dieser Wert so geschrieben ist, wie das XML-Schema es für den Datentyp date verlangt. | Ask the sender for a corrected invoice in which this value is written the way the XML schema requires for the data type date. |

## template:generic-error

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Template for every `generic-error` error (step `xml`), not for one file. No placeholders: every message that matches gets exactly this text.

Used only when KoSIT's masked message matches, as a whole: `IOException while reading resource /in/…: SXXP0003\s+Error reported by XML parser: .+`

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Datei lässt sich nicht als XML lesen: Der XML-Parser hat einen Fehler gemeldet, weil die Datei kein vollständiges, wohlgeformtes XML ist. | The file cannot be read as XML: the XML parser reported an error because the file is not complete, well-formed XML. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Eine E-Rechnung muss eine vollständige, wohlgeformte XML-Datei sein, damit Software sie lesen kann. | This is not an e-invoice in the legal sense. An e-invoice has to be a complete, well-formed XML file so that software can read it. |
| what_to_do | Bitten Sie den Absender, die Datei noch einmal zu senden. Ist sie wieder nicht lesbar, muss die Software des Absenders eine vollständige XML-Datei erzeugen. | Ask the sender to send the file again. If it cannot be read again, the sender's software has to produce a complete XML file. |

**Filled in for a real message** (from `ubl-truncated`):

> KoSIT's message, masked: IOException while reading resource /in/…: SXXP0003   Error reported by XML parser: XML document structures must start and end within the same entity.

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Die Datei lässt sich nicht als XML lesen: Der XML-Parser hat einen Fehler gemeldet, weil die Datei kein vollständiges, wohlgeformtes XML ist. | The file cannot be read as XML: the XML parser reported an error because the file is not complete, well-formed XML. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Eine E-Rechnung muss eine vollständige, wohlgeformte XML-Datei sein, damit Software sie lesen kann. | This is not an e-invoice in the legal sense. An e-invoice has to be a complete, well-formed XML file so that software can read it. |
| what_to_do | Bitten Sie den Absender, die Datei noch einmal zu senden. Ist sie wieder nicht lesbar, muss die Software des Absenders eine vollständige XML-Datei erzeugen. | Ask the sender to send the file again. If it cannot be read again, the sender's software has to produce a complete XML file. |

## template:cvc-complex-type.2.4.b

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Template for every `cvc-complex-type.2.4.b` error (step `schema`), not for one file. Each `{placeholder}` is filled with a name copied from the validator's message, and only if that name is defined in the pinned XML schemas (`schema_names.json`; `{type}` may also be an XML Schema built-in type such as `date`; `{attribute}` only an attribute name); otherwise the user sees KoSIT's own message. Tick only if the text is right whatever name is filled in.

Used only when KoSIT's masked message matches, as a whole: `The content of element '(?P<element>[^']+)' is not complete\. One of '(?P<expected>[^']+)' is expected\.`

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Das Element {element} ist nicht vollständig: Es fehlt mindestens ein Element, das das XML-Schema darin verlangt. An seinem Ende hat der Validator eines dieser Elemente erwartet: {expected}. | The element {element} is not complete: at least one element the XML schema requires in it is missing. At its end, the validator expected one of these elements: {expected}. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Elemente in welcher Reihenfolge vorkommen müssen. | This is not an e-invoice in the legal sense. The XML schema says which elements must appear and in which order. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Datei. Die Software des Absenders muss im Element {element} jedes Element erzeugen, das das XML-Schema dort verlangt. | Ask the sender for a corrected file. The sender's software has to write every element the XML schema requires inside the element {element}. |

**Filled in for a real message** (from `ubl-no-payable-amount`):

> KoSIT's message, masked: The content of element 'cac:LegalMonetaryTotal' is not complete. One of '{"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":AllowanceTotalAmount, "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":ChargeTotalAmount, "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":PrepaidAmount, "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":PayableRoundingAmount, "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2":PayableAmount}' is expected.

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Das Element cac:LegalMonetaryTotal ist nicht vollständig: Es fehlt mindestens ein Element, das das XML-Schema darin verlangt. An seinem Ende hat der Validator eines dieser Elemente erwartet: AllowanceTotalAmount, ChargeTotalAmount, PrepaidAmount, PayableRoundingAmount, PayableAmount. | The element cac:LegalMonetaryTotal is not complete: at least one element the XML schema requires in it is missing. At its end, the validator expected one of these elements: AllowanceTotalAmount, ChargeTotalAmount, PrepaidAmount, PayableRoundingAmount, PayableAmount. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Elemente in welcher Reihenfolge vorkommen müssen. | This is not an e-invoice in the legal sense. The XML schema says which elements must appear and in which order. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Datei. Die Software des Absenders muss im Element cac:LegalMonetaryTotal jedes Element erzeugen, das das XML-Schema dort verlangt. | Ask the sender for a corrected file. The sender's software has to write every element the XML schema requires inside the element cac:LegalMonetaryTotal. |

## template:cvc-complex-type.4

- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right

Template for every `cvc-complex-type.4` error (step `schema`), not for one file. Each `{placeholder}` is filled with a name copied from the validator's message, and only if that name is defined in the pinned XML schemas (`schema_names.json`; `{type}` may also be an XML Schema built-in type such as `date`; `{attribute}` only an attribute name); otherwise the user sees KoSIT's own message. Tick only if the text is right whatever name is filled in.

Used only when KoSIT's masked message matches, as a whole: `Attribute '(?P<attribute>[^']+)' must appear on element '(?P<element>[^']+)'\.`

**who_should_fix_it:** `sender`

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Am Element {element} fehlt das Attribut {attribute}. Das XML-Schema verlangt dieses Attribut an diesem Element. | The element {element} is missing the attribute {attribute}. The XML schema requires this attribute on this element. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Attribute ein Element haben muss. | This is not an e-invoice in the legal sense. The XML schema says which attributes an element must have. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der das Element {element} das Attribut {attribute} hat. | Ask the sender for a corrected invoice in which the element {element} has the attribute {attribute}. |

**Filled in for a real message** (from `ubl-amount-without-currency`):

> KoSIT's message, masked: Attribute 'currencyID' must appear on element 'cbc:PayableAmount'.

| | Deutsch | English |
|---|---|---|
| what_is_wrong | Am Element cbc:PayableAmount fehlt das Attribut currencyID. Das XML-Schema verlangt dieses Attribut an diesem Element. | The element cbc:PayableAmount is missing the attribute currencyID. The XML schema requires this attribute on this element. |
| why_it_matters | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. Das XML-Schema legt fest, welche Attribute ein Element haben muss. | This is not an e-invoice in the legal sense. The XML schema says which attributes an element must have. |
| what_to_do | Bitten Sie den Absender um eine korrigierte Rechnung, in der das Element cbc:PayableAmount das Attribut currencyID hat. | Ask the sender for a corrected invoice in which the element cbc:PayableAmount has the attribute currencyID. |
