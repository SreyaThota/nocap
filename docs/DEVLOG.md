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
  SHA-256. One command validates a file: `validator/validate.ps1` on Windows, `make -C validator validate` on Linux.
- Number: the official sample 01.01a (UBL and CII) is ACCEPTABLE; my copy without the buyer
  reference (BT-10) is rejected with exactly one error, BR-DE-15. 8 tests pass on main.
- Screenshot: TODO
- Open question: KoSIT rejects a file without BT-10, but the BMF letter of 15 Oct 2025 (Rn. 35a)
  says that exact error does not matter for VAT. How do I show "technically invalid, but not
  relevant for VAT" without the result card sounding like tax advice?
