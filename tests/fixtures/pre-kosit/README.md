# Files that never reach KoSIT (contract Proposal 3)

Synthetic, because no official sample exists for these two cases. The other two cases of Proposal 3
use real files: `no_embedded_xml` = a FeRD validation-report PDF, `profile_not_allowed` = a pinned
ZUGFeRD MINIMUM PDF (both downloaded by data/samples/zugferd/fetch.py, not committed).

| File | Made from | Detection (backend/nocap/formats.py) |
|---|---|---|
| `entity-01.01a_ubl.xml` | Official sample `data/samples/xrechnung/standard/01.01a-INVOICE_ubl.xml` (KoSIT test suite, Apache-2.0) with a DOCTYPE declaring one harmless entity, `<!ENTITY seller "[Seller name]">`, used for the seller name. Otherwise the file is the official, valid invoice. | `unsafe_xml`: refused, even though the entity itself is harmless, because uploads are untrusted |
| `truncated.pdf` | A blank one-page PDF written by pypdf (`PdfWriter().add_blank_page(595, 842)`), cut after the first half of its bytes, like a broken download | `unreadable_pdf` |

tests/test_pre_kosit.py checks the detections and that the contract examples
(`contracts/examples/result-unsafe-xml.json`, `result-unreadable-pdf.json`) describe exactly these files
(name, size, SHA-256).
