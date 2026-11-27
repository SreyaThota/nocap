# Devlog

One entry per work session: date, what changed, one number if there is one, one screenshot path, one open question.
Written in my voice. Entries are curated from the team log and checked by me; nothing here is invented.

<!-- Newest entries at the bottom. Format:
## YYYY-MM-DD
- Changed:
- Number:
- Screenshot:
- Open question:
-->

## 2026-11-27
- Changed: wrote docs/PROBLEM.md with 17 legal facts on the e-invoicing mandate, each tied to an
  official source (UStG, BMF FAQ, BMF letters of 15 Oct 2024/2025/2026, EU 2017/1870, KoSIT), plus
  a test that fails if a fact has no official source. Packaged the official KoSIT validator 1.6.3
  with the XRechnung 3.0.2 configuration (release 2026-08-31) in Docker, pinned by version and
  SHA-256. One command validates a file: `validator/validate.ps1` on Windows, `make validate` on Linux.
  Later the same day: added the full official KoSIT XRechnung test suite (86 files, Apache-2.0,
  checksummed), 18 deliberately broken invoices generated from a spec (`data/broken/cases.json`),
  the first draft of the v0.1 API as example responses, and two more facts from the BMF letter of
  15 Oct 2026 (Rn. 8–9, 22–23).
  In the evening: a script that downloads 57 ZUGFeRD sample PDFs pinned by SHA-256 (53 from FeRD's
  2.5.2 package, plus 2 MINIMUM and 2 BASIC-WL from a public corpus, because FeRD's package has
  none of those two profiles), and the first CI pipeline on GitHub Actions, which runs every test
  against the real validator container and fails if any test is skipped.
- Number: all 86 official samples are ACCEPTABLE, all 18 broken files are rejected with exactly the
  expected rules, and every ZUGFeRD PDF embeds the profile its folder promises. 35 tests pass on
  main (2 skipped on Windows because `make` is missing; CI runs them). First green CI run: 52.5 s.
- Surprise: 4 official samples are ACCEPTABLE although their reports contain error-level rules
  ("Fehler derzeit toleriert"). "The report has errors" is not the same as "KoSIT rejects it".
- Screenshot: TODO
- Open question: KoSIT rejects a file without BT-10, but the BMF letter of 15 Oct 2025 (Rn. 35a)
  says that exact error does not matter for VAT. How do I show "technically invalid, but not
  relevant for VAT" without the result card sounding like tax advice?
