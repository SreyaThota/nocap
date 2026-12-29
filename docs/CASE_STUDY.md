# Case study: NoCap, an e-invoice checker for small German businesses

Draft structure, 29 Dec 2026. Every fact below comes from a file in this repo, named after it.
Everything marked **NEEDS SREYA** needs Sreya's own words or real users; nothing there may be
filled in by anyone else.

## 1. The user and the problem

- **Who:** small German businesses and freelancers who receive e-invoices (README.md).
- **Why now:** every business in Germany has had to be able to receive e-invoices since
  1 January 2025, with no transition period for receiving, Kleinunternehmer included
  (docs/PROBLEM.md, L-02, L-03).
- **The gap:** the official KoSIT validator can tell whether a file passes, but its report is a
  technical XML/HTML document full of rule ids like `BR-DE-15` (docs/PROBLEM.md).
- **What users said:** NEEDS SREYA. docs/USER_RESEARCH.md has no interview notes yet; this
  section needs real interviews, in the users' own words, and what they changed in NoCap.
- **Why I took this on:** NEEDS SREYA.

## 2. From the law to executable rules and constraints

Each legal fact in docs/PROBLEM.md became a product rule, and each rule is held by code or a test:

| Requirement (source) | Turned into | Where |
|---|---|---|
| A file with format errors is not an e-invoice; only VAT-relevant business-rule errors make it non-compliant (L-12, L-13, L-18) | three kinds of red result: not an e-invoice / missing something the law requires / technically invalid but not VAT-relevant | docs/PROBLEM.md "What this means", `backend/nocap/result.py` |
| MINIMUM and BASIC-WL are not valid e-invoices (L-09) | flagged before KoSIT, with their own result | `backend/nocap/formats.py` (`profile_allowed`), tests/test_formats.py |
| In a ZUGFeRD file the XML is the invoice (L-11) | only the embedded XML is read, never the PDF picture | `backend/nocap/formats.py` |
| Validation does not replace the recipient's own check (L-14) | "Checks against official rules. Not tax advice." on every page; KoSIT report in the export | README.md, web app footer |
| Users must keep invoices for eight years (L-15) | NoCap is not an archive: uploads deleted after 24 hours, said before upload | docs/STATUS.md, tests/test_worker.py |
| Rule results change between KoSIT releases (L-16) | validator and configuration pinned, versions printed on every result | validator/README.md, tests/test_validator_pins.py |
| Uploads are untrusted and contain personal data | XML parsed only through `backend/nocap/safexml.py`; no invoice content in logs; the planned server is in Frankfurt | `backend/nocap/formats.py`, tests/test_worker.py, docs/DEPLOY.md |

## 3. Edge cases that shaped the design

All from the repo's own records:

- 56 frozen broken cases, almost all an official sample with one deliberate mistake, pin the exact KoSIT
  rules each one must trigger (data/broken/README.md, tests/test_broken.py).
- KoSIT has no scenario for ZUGFeRD BASIC and EXTENDED, so such files get "not covered", neither
  red nor green (`backend/nocap/formats.py` docstring, `profile_covered`).
- A not well-formed file still goes to KoSIT, so the user sees the official parser error
  (`backend/nocap/formats.py`).
- Files that declare XML entities are refused before KoSIT (`unsafe_xml`).
- The things that went wrong while building it, with dates: docs/FAILURES.md.
- NEEDS SREYA: which edge case surprised you most, and why.

## 4. Design

- **Architecture:** web app (Next.js), API (FastAPI), worker, Postgres, KoSIT validator in Docker;
  Caddy in front in production (docker-compose.yml, infra/production.compose.yml). The path of one
  check: docs/walkthroughs/C.md.
- **KoSIT decides, the model only explains.** The verdict and its colour come from KoSIT before any
  model is asked (docs/AI.md, diagram and table).
- **The AI is optional and fenced in:** invoice values masked, a strict output schema, four checks
  on every answer, a cache, a cost log, a monthly cap reserved before every request, and a fallback
  to KoSIT's own message (docs/AI.md, `backend/nocap/spend.py`).
- **The correction email** is a draft the user edits and sends; four read-only tools, placeholders
  instead of invoice values, and a template when no model is used (docs/CORRECTION_AGENT.md).
- **Own model, measured honestly:** an upload classifier was trained and kept out of production
  because it does not beat the rules where they decide (docs/EVAL.md section 4).
- NEEDS SREYA: the one design decision you would defend first in an interview, in your words.

## 5. Known limitations

From docs/STATUS.md, docs/BACKLOG.md and the walkthroughs:

- Nothing is deployed; the privacy and imprint pages still have TODOs.
- No real Claude API call has been made: explanations, the model comparison and the AI email
  draft are tested with a fake model only (docs/STATUS.md, docs/EVAL.md sections 1–3).
- The 49 reference explanations are not reviewed by a person yet (docs/STATUS.md).
- The upload-classifier data is too small to trust (ml/DATASHEET.md).
- Not tax advice, and a green result does not mean the invoice is correct (docs/PROBLEM.md, L-14).

## 6. Result

| What | Date | Result | Source |
|---|---|---|---|
| Reference explanations through the production checks (self-check, not a model) | 2026-12-08 | 49/49 | docs/EVAL.md section 1 |
| Claude models compared | — | not measured | docs/EVAL.md section 2 |
| Correction drafts scored | — | not scored | docs/EVAL.md section 3 |
| Upload classifier, macro-F1, 106 held-out files | 2026-12-29 | rules 0.801, logistic regression 0.915, MiniLM 0.879 / 0.879 / 0.800 | docs/EVAL.md section 4, ml/results.json |
| Real users, real invoices checked | — | NEEDS SREYA (none recorded in the repo) | — |

- NEEDS SREYA: what the result means to you, and one number you are proudest of.

## 7. Next steps

- Deploy, after the privacy and imprint pages are done (docs/DEPLOY.md, docs/BACKLOG.md).
- Run the model comparison once, under the cap (docs/COMPARE_RUN.md).
- Score the 20 drafts in docs/AGENT_REVIEW.md, then decide whether a model writes them.
- Talk to users and write docs/USER_RESEARCH.md. NEEDS SREYA.
- The full list: docs/BACKLOG.md.
