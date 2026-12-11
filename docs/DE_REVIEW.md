# German strings for review

Written from the code by `python -m nocap.de_strings ../docs/DE_REVIEW.md` (run in `backend/`);
do not edit by hand (a test checks this page against the code). Every German text the backend
can show, 35 entries, each next to the English it must say the same as. Singular and
plural forms are separated by ` / `. The English is the reference: the German may be worded
differently, but must not say more or less.

Please check: natural, formal German ("Sie"); a small business owner without tax training
understands it; same meaning as the English. Write corrections next to the line number; the
team changes the code and removes the TODO(de-review) mark. The explanations in the eval are
reviewed separately in [EVAL_REVIEW.md](EVAL_REVIEW.md).

| Where | English | Deutsch |
|---|---|---|
| [`nocap/export.py:79`](../backend/nocap/export.py#L79) | NoCap check result | NoCap Prüfergebnis |
| [`nocap/export.py:80`](../backend/nocap/export.py#L80) | File | Datei |
| [`nocap/export.py:81`](../backend/nocap/export.py#L81) | Checked at (UTC) | Geprüft am (UTC) |
| [`nocap/export.py:82`](../backend/nocap/export.py#L82) | Invoice number | Rechnungsnummer |
| [`nocap/export.py:83`](../backend/nocap/export.py#L83) | Issue date | Rechnungsdatum |
| [`nocap/export.py:84`](../backend/nocap/export.py#L84) | Seller | Verkäufer |
| [`nocap/export.py:85`](../backend/nocap/export.py#L85) | Total including VAT | Bruttobetrag |
| [`nocap/export.py:86`](../backend/nocap/export.py#L86) | KoSIT's assessment | Bewertung der KoSIT |
| [`nocap/export.py:87`](../backend/nocap/export.py#L87) | not asked | nicht geprüft |
| [`nocap/export.py:88`](../backend/nocap/export.py#L88) | Messages from the official validator | Meldungen des offiziellen Prüftools |
| [`nocap/export.py:89`](../backend/nocap/export.py#L89) | none | keine |
| [`nocap/export.py:92`](../backend/nocap/export.py#L92) | KoSIT's reports are attached to this PDF. | Die Berichte der KoSIT hängen an dieser PDF. |
| [`nocap/export.py:96`](../backend/nocap/export.py#L96) | Checks against official rules. Not tax advice. | Prüfung gegen offizielle Regeln. Keine Steuerberatung. |
| [`nocap/headline.py:42`](../backend/nocap/headline.py#L42) | Passes the official format and business rules. | Entspricht den offiziellen Format- und Geschäftsregeln. |
| [`nocap/headline.py:46`](../backend/nocap/headline.py#L46) | The official validator rejects this file. | Der offizielle Validator weist diese Datei zurück. |
| [`nocap/headline.py:50`](../backend/nocap/headline.py#L50) | We could not check this file. | Wir konnten diese Datei nicht prüfen. |
| [`nocap/headline.py:67`](../backend/nocap/headline.py#L67) | The validator noted something you should look at. | Der Validator hat etwas angemerkt, das Sie ansehen sollten. |
| [`nocap/headline.py:76`](../backend/nocap/headline.py#L76) | No official XRechnung rule set matches this file. | Zu dieser Datei passt kein offizielles XRechnung-Regelwerk. |
| [`nocap/headline.py:86`](../backend/nocap/headline.py#L86) | This is not an e-invoice: the PDF contains no invoice data (XML). | Das ist keine E-Rechnung: Das PDF enthält keine Rechnungsdaten (XML). |
| [`nocap/headline.py:90`](../backend/nocap/headline.py#L90) | NoCap only reads the invoice XML, never the picture of the PDF. | NoCap liest nur das Rechnungs-XML, nie das Bild des PDFs. |
| [`nocap/headline.py:96`](../backend/nocap/headline.py#L96) | This ZUGFeRD profile (MINIMUM or BASIC-WL) is not a valid e-invoice. | Dieses ZUGFeRD-Profil (MINIMUM oder BASIC-WL) ist keine gültige E-Rechnung. |
| [`nocap/headline.py:100`](../backend/nocap/headline.py#L100) | The file contains XML, but this profile does not carry all the data an e-invoice needs. | Die Datei enthält XML, aber dieses Profil enthält nicht alle Angaben einer E-Rechnung. |
| [`nocap/headline.py:107`](../backend/nocap/headline.py#L107) | The XML contains a DTD or entities, which NoCap refuses for safety. | Das XML enthält eine DTD oder Entities; NoCap lehnt das aus Sicherheitsgründen ab. |
| [`nocap/headline.py:114`](../backend/nocap/headline.py#L114) | The PDF cannot be read. | Das PDF lässt sich nicht lesen. |
| [`nocap/headline.py:120`](../backend/nocap/headline.py#L120) | NoCap cannot check this ZUGFeRD profile (BASIC or EXTENDED) yet. | NoCap kann dieses ZUGFeRD-Profil (BASIC oder EXTENDED) noch nicht prüfen. |
| [`nocap/headline.py:125`](../backend/nocap/headline.py#L125) | The official XRechnung rule set NoCap uses does not cover this profile. This says nothing about whether the invoice is valid. | Das offizielle XRechnung-Regelwerk, das NoCap nutzt, deckt dieses Profil nicht ab. Das sagt nichts darüber aus, ob die Rechnung gültig ist. |
| [`nocap/headline.py:133`](../backend/nocap/headline.py#L133) | error / errors | Fehler / Fehler |
| [`nocap/headline.py:134`](../backend/nocap/headline.py#L134) | warning / warnings | Warnung / Warnungen |
| [`nocap/headline.py:137`](../backend/nocap/headline.py#L137) | information message / information messages | Information / Informationen |
| [`nocap/headline.py:142`](../backend/nocap/headline.py#L142) | The validator reported no errors or warnings. | Der Validator hat keine Fehler oder Warnungen gemeldet. |
| [`nocap/prompt.py:42`](../backend/nocap/prompt.py#L42) | This is not an e-invoice in the legal sense. | Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn. |
| [`nocap/prompt.py:47`](../backend/nocap/prompt.py#L47) | The invoice is missing something the law requires. | Der Rechnung fehlt etwas, das das Gesetz verlangt. |
| [`nocap/prompt.py:52`](../backend/nocap/prompt.py#L52) | Technically invalid, but this point is not relevant for VAT. | Technisch fehlerhaft, aber dieser Punkt ist für die Umsatzsteuer nicht relevant. |
| [`nocap/prompt.py:56`](../backend/nocap/prompt.py#L56) | NoCap has not yet determined whether this point matters for VAT. | NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist. |
| [`nocap/prompt.py:62`](../backend/nocap/prompt.py#L62) | The official validator currently tolerates this error. | Der offizielle Validator toleriert diesen Fehler derzeit. |

## Web app

Every text in [`frontend/messages/de.json`](../frontend/messages/de.json) needs the same check, next
to [`en.json`](../frontend/messages/en.json). These 10 are the ones in most doubt (the list is
[`de-review.json`](../frontend/messages/de-review.json)).

| Key | English | Deutsch | Why |
|---|---|---|---|
| `findings.groups.sender` | For the sender to fix | Beim Absender | A group heading under 'Was korrigiert werden muss'. Natural, or better 'Vom Absender zu korrigieren'? |
| `findings.groups.recipient` | For you to fix | Bei Ihnen | Same heading for the reader's own part. Natural? |
| `findings.groups.unassigned` | Not assigned yet | Noch nicht zugeordnet | For errors where NoCap cannot say who has to fix them. |
| `result.verdict.notAsked` | Not sent to the official check | Nicht an die offizielle Prüfung übergeben | Shown when the official validator never saw the file. |
| `notes.tolerated` | tolerated | toleriert | KoSIT lowers some errors; is this the word a user understands? |
| `evidence.exportPdf` | Summary for your accountant (PDF) | Zusammenfassung für die Buchhaltung (PDF) | 'Buchhaltung', or would users say 'Steuerberatung'? |
| `imprint.heading` | Information under § 5 DDG | Angaben gemäß § 5 DDG | Legal wording: please check the paragraph and law. |
| `imprint.address` | Postal address where you can be served | Ladungsfähige Anschrift | Legal wording. |
| `privacy.logsText` | The server logs technical data such as time, the function called, the answer status and the file size, but no file names and nothing from the invoice. Your IP address is kept in memory for a short time to limit the number of uploads. | Der Server protokolliert technische Angaben wie Zeit, aufgerufene Funktion, Antwortstatus und Dateigröße, aber keine Dateinamen und keine Inhalte der Rechnung. Ihre IP-Adresse wird nur kurz im Arbeitsspeicher gehalten, um die Zahl der Uploads zu begrenzen. | Privacy text: legal wording and meaning. |
| `privacy.aiText` | If AI explanations are switched on, NoCap sends Anthropic, for each error: the rule's identifier, its classification, the field numbers concerned and the official rule text, and for format errors the validator's message without the values from your file. Your file and the values on your invoice are not sent. | Wenn KI-Erklärungen eingeschaltet sind, sendet NoCap für jeden Fehler an Anthropic: die Kennung der Regel, ihre Einordnung, die betroffenen Feldnummern und den offiziellen Regeltext, bei Formatfehlern die Meldung des Validators ohne die Werte aus Ihrer Datei. Ihre Datei und die Werte Ihrer Rechnung werden nicht gesendet. | Privacy text: it must not promise more than the code does. |
