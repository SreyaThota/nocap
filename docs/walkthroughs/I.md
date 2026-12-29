# Phase I: case study and README, drafted from the repo

Drafted on 29 Dec 2026 while Sreya was away, on branch `phase/i-launch` (stacked on
`phase/h-model`, PR #137). **Structure and facts only: every place that needs Sreya's own words,
a live link or real users says "NEEDS SREYA".** docs/STORY.md and docs/USER_RESEARCH.md are
untouched.

## What was built

### 1. README sections
A place for the pitch and the live link (both NEEDS SREYA), three screenshots, an architecture
diagram, how the AI is kept honest, a results table with dates and the file each number comes
from, and what is not done. The existing "What works today" table now has a row for the draft
email, says "written, no server" for deployment, and notes the measured-but-unused model.

### 2. Three screenshots from the real web app
`frontend/e2e/readme-shots.spec.ts` opens the web app with the contract's recorded answers and
saves the upload page, a rejected result and the open draft email to docs/img. It only runs with
`NOCAP_SHOTS=1`, so CI skips it; the README says the explanation shown is a recorded example.

### 3. docs/CASE_STUDY.md
Seven parts: user and problem, law turned into rules (a table from docs/PROBLEM.md to the code),
edge cases, design, limitations, result, next steps. The user part is mostly NEEDS SREYA because
docs/USER_RESEARCH.md has no interview notes yet.

### 4. Tests that keep it honest
`tests/test_case_study.py` fails if the case study or README names a file that does not exist, or
quotes classifier numbers that differ from `ml/results.json`. `tests/test_status_doc.py` keeps the
README table in step with docs/STATUS.md.

## How to run it

```powershell
cd frontend
npx.cmd next dev -p 3100
```

In a second window, from `frontend`:

```powershell
$env:NOCAP_SHOTS="1"; $env:NOCAP_WEB_URL="http://localhost:3100"; npx.cmd playwright test e2e/readme-shots.spec.ts --project desktop
```

Use `localhost`, not `127.0.0.1`: the dev server blocks its own scripts for `127.0.0.1` (seen on
29 Dec), and the page never finishes loading.

## Checks, with the real output

- `npx playwright test e2e/readme-shots.spec.ts --project desktop`: `1 passed (8.5s)`; the three
  PNGs were looked at after the run.
- `python -m unittest test_case_study test_status_doc`: `Ran 6 tests ... OK`.
- `python -m unittest test_agent` and `test_ml` (the commands behind the two new STATUS rows):
  21 and 8 tests OK.
- `python tests/ci.py --fast`: `957 run, OK, 8 known local skips, 32 slow tests left to CI` (294 s).
- mypy strict: `Success: no issues found in 141 source files`; eslint and tsc: no errors.

## Choices I made that you did not decide

- **Usage measurement (step 1 of the brief) is not built.** You asked me for the case study and
  README only; measuring users is a product change with privacy questions, so I left it.
- **No demo script rewrite (step 4).** docs/DEMO.md is the generated terminal demo; a 3-minute
  web demo script needs your voice and the live link.
- Screenshots use recorded contract answers, in German, desktop width.
- The "What works today" rows: "written, no server" for deployment, "no" for the own model.

## Not done

- Every NEEDS SREYA marker: pitch, motivation, user research, the design decision you would
  defend, what the result means to you, the live link.
- The usage measurement and the metrics page; the demo video (yours).
- Not tested: how the README renders on GitHub (the mermaid diagram and the screenshot table).

## Interview questions

1. Your README results table has more "not measured" than numbers. Why show it like that?
2. Which line in "how the AI is kept honest" would you cut if you only had one sentence, and why?
3. Your screenshots use recorded API answers. Is that honest? What would you say if asked?
4. Walk me through one legal fact and the line of code it became.
5. What would you measure first once real users arrive, without collecting personal data?
