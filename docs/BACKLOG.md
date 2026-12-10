# Backlog

Work that is not part of the current phase. On 8 Dec 2026 the plan changed: the test set in
data/broken/ and data/eval/ is frozen, and the work moved from "more test files" to building
the product (phases A to I). Every task that was still open on the old task board is listed
here once, with its old id, so nothing is lost.

- **frozen**: not planned. It can come back if a later phase needs it.
- **moved to Phase X**: that phase's brief covers it.

## Test set and evaluation

- P2-132: frozen. Proposal: which calculation rules (BR-CO: totals, sums, rounding) are one
  value edit away from a broken file that fails that single rule.
- P2-133: done, PR #121 merged on 10 Dec. EVAL.md gives one table for why each rule family
  without a test file has none (EVAL.md and its test only).
- P2-135: frozen. PR #122: two broken files made from official sample 01.01a, without the
  seller name (BR-06) and without the buyer's legal entity (BR-07). Not merged because the
  test set is frozen; the closed pull request keeps the work.
- P2-136: frozen. The same for BR-09 and BR-11 (seller and buyer country).
- P2-137: frozen. The same for BR-25 (item name on line 2).
- P2-138: frozen. Measurement: which BR-DE-CVD rule one schema-legal deletion in official
  sample 02.01a-cvd breaks on its own.
- P2-58 follow-up: frozen. Check on Monday 14 Dec that the weekly scheduled CI run still runs
  only the dependency audit and the image scan (seen working on 7 Dec, about 12 hours late).
- P2-10: frozen. The old "Phase 2 is done" check; the phases A to I replace the old phases.

## Moved to a later phase

- P2-26: moved to Phase F. Record the eval against the real model (cost cap set before the run).
- P4-01: open, not done in Phase C. A ceiling for explanations that keep failing. It needs a
  decision before an API key is used on a public server (Phase E).
- Found in Phase A, done in Phase C: four validator containers at once made Docker lose one on
  this laptop ("unexpected EOF", exit 125; docs/FAILURES.md, 8 Dec). The server starts no container
  per upload: the worker asks a KoSIT service that checks one file at a time, and asks once more
  when it gets no answer.

- Found in Phase C: CI scans only the validator image. The server image (`backend/Dockerfile`,
  Python on Debian) is not scanned. Add it to the `image-scan` job before it runs on a public server
  (Phase E).

## Frontend (moved to Phase D)

- P0-11 and P1-21: review the API contract and the result examples from the screens' side.
- P0-12 and P0-16: docs/UI.md: main flow, wireframes, design direction B, the three result
  types plus "unclassified" and the MINIMUM / BASIC-WL state. The unfinished version is saved
  as commit cdff49f on the local branch fe/p0-12.
- P1-08: Next.js + TypeScript skeleton, German by default, English toggle (never started).
- P1-09: upload and result screens.
- P1-10: Playwright tests at phone and desktop width.
- P1-15: the result card: three result types, "unclassified", "not an e-invoice".
- P1-16: frontend checks (eslint, tsc --noEmit, vitest) behind one `check` script, run in CI.
- P1-17: footer on every page: "Checks against official rules. Not tax advice." (the German
  text needs a native speaker's review).
- P2-11: explanation panel: pending, ready (German / English), unavailable (shows the
  validator's own message, no error tone).
- P2-12: summary block on the result card, using the sentence exactly as the backend sends it.
- P2-14: "Hinweise / Notes" section, separate from the findings, never changes the colour.
- P2-84: a small "Written explanation, not AI" label when `explanation.source` is `reference`.

## Sreya's own (Phase B)

- P0-02: docs/STORY.md in her own words.
- P0-03 and P1-11: 3 to 5 interviews, written up in docs/USER_RESEARCH.md.
- P0-04: a native German speaker to review the UI strings, before Phase D ends.

## Found in Phase A

- done in Phase C: on Windows, `write_json` in `backend/nocap/evaluation.py` failed now and then
  with `PermissionError: [WinError 5]` on `os.replace`: another process held the file for a moment.
  The replacement is now retried (`backend/nocap/atomic.py`).
