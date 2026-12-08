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
  Late evening: the validator's XML report is now turned into structured findings (rule id,
  severity, step, location, the official message unchanged); the backend has a pinned, hashed
  dependency lock and CI checks lint (ruff) and types (mypy strict); the API contract is written
  down as OpenAPI 3.1 and every example response is tested against it; and uploads are detected
  from their bytes (UBL, CII or ZUGFeRD PDF), with the embedded XML pulled out of the PDF and the
  ZUGFeRD profile read from it.
- Number: all 86 official samples are ACCEPTABLE, all 18 broken files are rejected with exactly the
  expected rules, and every ZUGFeRD PDF embeds the profile its folder promises. 71 tests pass on
  main (3 skipped on Windows because `make` is missing; CI runs them). First green CI run: 52.5 s.
  For all 57 ZUGFeRD invoice PDFs the extracted XML is byte for byte the XML FeRD publishes next to it.
- Surprise: 4 official samples are ACCEPTABLE although their reports contain error-level rules
  ("Fehler derzeit toleriert"). "The report has errors" is not the same as "KoSIT rejects it".
- Screenshot: TODO
- Open question: KoSIT rejects a file without BT-10, but the BMF letter of 15 Oct 2025 (Rn. 35a)
  says that exact error does not matter for VAT. How do I show "technically invalid, but not
  relevant for VAT" without the result card sounding like tax advice?

## 2026-11-28
- Changed: the core engine is complete. One internal invoice model (Pydantic, every field labelled
  with its EN 16931 business term) and two parsers into it, UBL and CII; the CII parser also reads
  the XML inside ZUGFeRD PDFs. The element paths come from the pinned KoSIT schematron, not from
  memory: the obvious path for the total VAT amount (BT-110) is wrong when an invoice also states
  VAT in a second currency. Files that never reach the validator (a PDF with no invoice inside,
  ZUGFeRD MINIMUM/BASIC-WL, unsafe XML, an unreadable PDF) now get their own honest result in the
  API contract. Late in the day: validator errors are sorted into "VAT-relevant", "other" or
  "unclassified" using the official KoSIT/FeRD table of mandatory VAT details, and a PDF upload
  can no longer unpack to more than 10 MB.
- Number: all 45 official UBL and 41 CII samples and all 57 ZUGFeRD XMLs parse, and the EN 16931
  sum rules hold on the parsed values. Of the 18 broken files, 8 now come out VAT-relevant, 2 other,
  5 unclassified and 3 format/unknown (before, every rule error was unclassified). A 61 KB PDF that
  used to unpack to 60 MB is now refused, peak memory 132 MB → 20 MB. CI on main: 145 tests,
  0 skipped. Phase 1 ("every official file parses, every broken file fails with the right rule id,
  CI green") is done.
- Surprise: a deliberately wrong parser ("take the first VAT total") still passed every test,
  because in the official sample both totals happen to be equal. A new test moves the foreign-
  currency total first.
- Screenshot: TODO
- Open question: the next phase explains each error with the Claude API. How much of the invoice,
  if anything, should leave the EU for that?

## 2026-11-29
- Changed: three pieces between Phase 1 and the AI layer. (1) Sanity hints: NoCap's own
  observations about the dates and the history (payment overdue, due date before issue date, issue
  date in the future, possible duplicate), kept apart from the validator's findings and carrying
  business terms, never rule ids, so a hint can't pass for an official rule. (2) Every example
  response in the API contract that involves the validator is now built from one real file and its
  real validator report, with a test that rebuilds it. (3) The official text of every rule in the
  pinned validator configuration is extracted into a data file. That text is the only thing the
  AI layer will be allowed to explain an error from.
- Number: of 143 official sample invoices, checked on their own issue date, exactly 2 have a due date
  before the issue date, and the official tools accept both: a hint is the only thing that catches
  it. The rule-text file has 1646 rules; 30 of them are worded differently for UBL and CII, and one
  (BR-51) is an error in one syntax and a warning in the other. 192 tests pass on main.
- Surprise: one of my hand-written example responses had a single schema error; the real validator
  reports two for that file. And one official sample (01.05) has no VAT total at all, which the API
  contract couldn't express yet.
- Later the same day: the first two pieces of the AI layer, still without a single API call. (1) The
  shape of an explanation and a versioned prompt. The model gets the rule id, its official text,
  the field names and the category, never the invoice; for schema errors, which have no rule text,
  every value in the validator's message is masked first. The one sentence about legal meaning
  ("The invoice is missing something the law requires.") is fixed per category and copied from my
  problem write-up; the model may not word it. (2) A result builder that runs the whole check
  (detect, validate, read the summary, explain) and still returns a complete result when the AI is
  off or fails: the error then shows the validator's own message.
- Number: across all 18 broken test files run through the real validator, 0 invoice values of four
  characters or more end up in what would be sent to the model. 226 tests pass on main.
- Screenshot: TODO
- Open question: hints are observations, not verdicts. Can the result card show "payment is
  overdue" next to a green "valid" without confusing anyone?
- Late that night: the hints and the "missing amount" are now part of the API contract (version
  0.1.2), and a real check fills them. A hint is a code, the business terms it is about and a few
  fixed values (for example the due date and the day of the check); the server sends no sentence,
  the frontend words it in German and English. A new example response comes from an official
  sample that the validator accepts with no findings, checked years after its due date: green, with
  one "payment overdue" note. The four totals in the summary may now be empty instead of a number.
- Number: 234 tests pass on main, including a test that the same file checked one day before and
  one day after its due date gets the same validation result and only differs in the note.
- Surprise: the result builder merged earlier the same evening still returned an empty hint list
  and rebuilt every example, so wiring the hints in became part of the contract change.

## 2026-11-30
- Changed: the client that asks Claude to explain one validator error, and the checks its answer
  must pass before anyone sees it. The client sends the fixed system prompt (marked for prompt
  caching) and one small message about the finding, asks for structured output in the exact shape
  of an explanation, and checks the answer again in code. Timeouts, rate limits and server errors
  are retried by the official SDK with backoff; a cut-off or off-shape answer gets one more try;
  after that the explanation is "unavailable" and the user sees the validator's own message. The
  result itself never depends on the model. Without an API key the SDK isn't even loaded.
- The checks on the answer: the legal sentence for the category must be there word for word; no
  rule id or business term may appear that wasn't in the input; no statement that the invoice is
  valid, invalid, accepted or deductible, in either language; and the German text must actually be
  German and the English text English. Any failed check means the answer is not used.
- Number: 262 tests pass on main. Still no real API call: everything runs against a fake API and a
  mocked HTTP transport.
- Surprise: an end-to-end test failed after the checks were added, and the checks were right. The
  fake API returned the same answer for two different rules, and that answer named business terms
  the second rule doesn't have. In real use that is exactly a made-up reference.
- Later: an explanation cache, so each rule is explained once instead of once per upload. The key
  is a hash of the prompt version, the model and the whole input the model sees (rule id, official
  rule text, category, business terms, masked message), so a new prompt, model or validator version
  is simply a miss. Only answers that passed the checks are stored; a timeout is asked again next
  time. It is one SQLite file outside the repository; any problem with it counts as a miss.
- Number: an official broken file with three errors (two of them the same rule) now needs two
  model calls instead of three. 280 tests pass on main.
- Screenshot: TODO

## 2026-12-01
- Changed: every request to the model now writes one log line: model, prompt version, rule, attempt,
  outcome, time in ms, tokens in and out, prompt-cache use and the cost in US dollars from a price
  table copied from Anthropic's pricing page with the date it was read. Answers served from the
  explanation cache are logged too, at zero cost. `make cost-report LOG=<file>` sums a log per
  model: requests, cache hits, outcomes, tokens, dollars and median / 95th-percentile time. The
  log holds no invoice text and only the class of an error, never its message.
- Also: tighter masking before anything is sent to the model. A quoted word in a validator message
  is kept only if it is a name from the official XML schemas of the pinned validator configuration;
  that list (1,419 types, 2,217 elements, 41 attributes) is read out of the validator image by a
  script, and a test checks it is unchanged. Everything else is masked.
- Later: a cached explanation now also remembers which version of the answer checks passed it.
  Change a check and the version must change (a test pins a fingerprint of the check code), so a
  stricter check is never handed an old answer it never saw. And the headline of a result is now a
  fixed sentence per result type in German and English, with a count line ("2 errors, 1 warning"),
  written from the validator's verdict only; no model writes it.
- Afternoon: the headline is now part of every result (API 0.1.3, field `summary`), and the schema
  ties its code to the verdict so the two can't disagree. The privacy test now covers all 143
  official invoices (86 XRechnung + 57 ZUGFeRD): 11,215 values collected, every one of the 53
  validator messages turned into a model input, and no invoice value was in any of them. An offline
  eval for explanations: 22 reference explanations, one per distinct input our test files produce,
  scored on four plain checks and run in CI. And docs/AI.md, one page on how an explanation is made.
- Found: the official XRechnung rule set has no scenario for ZUGFeRD BASIC and EXTENDED, so 28
  official samples of allowed formats would come back as "no rule set matches". Decided to say
  "not checked" for these instead of showing red; not built yet.
- Number: 365 tests pass on main. The eval's only number is 22/22 on its self-check, which tests
  the eval, not a model. Still no real API call.
- Evening: a test now runs every file I have (86 XRechnung, 116 ZUGFeRD PDFs, 18 broken files)
  through the whole check with no API key: all 220 results are complete and match the API schema,
  and all 32 errors fall back to the validator's own message. That is the "works with the API off"
  half of Phase 2, with a number. Also: code comments now give the reason for a decision (or point
  to its entry in DECISIONS.md) instead of a date, and a test keeps it that way. 372 tests pass
  on main.
- Decided how "not checked" looks for ZUGFeRD BASIC/EXTENDED: its own grey result state, not red
  and not green, and the same rule for a bare XML file of those profiles as for the PDF.
- Late evening: ZUGFeRD BASIC and EXTENDED files now get their own grey "not checked" result
  (API 0.1.4), as a PDF and as a bare XML file. 28 official samples that used to come back red now
  say only that my rule set doesn't cover the profile and that this says nothing about validity.
- The explanation eval grew from 22 to 30 cases: six new broken invoices, one edit each, every one
  run through the official validator first, for eight more rules (mostly VAT).
- Found: a VAT breakdown whose taxable amount is 0.10 too high passes the official check. The rule
  only fails at a difference of 1.00 or more. So "the validator found nothing" does not mean every
  amount is right.
- CI: the validator image build now retries a broken download up to 3 times, with the pinned
  checksums unchanged (see FAILURES.md).
- Number: 383 tests pass on main; eval self-check 30/30 (tests the eval, not a model).
- Screenshot: TODO
- Open question: the API key, spending cap and what may be sent to Anthropic are still my decisions
  to make before the first real explanation.

## 2026-12-02
- Changed: docs/SECURITY.md now has a threat model for the AI layer: eight things that could go
  wrong (an invoice trying to steer the model, invoice data reaching Anthropic, the model claiming
  a verdict or talking about tax, a leaked key, runaway cost, an outage, a shared cache, a tampered
  SDK), each with what stops it and the test that proves it. Two claims had no test yet, so those
  came first: the API key appears in no log line, even at debug level, and one error can never
  cost more than 6 requests. A test fails if a test cited in the document is renamed.
- The list of past checks no longer says "0 errors" for files the validator never checked; it
  shows no number at all.
- Re-read the official KoSIT/FeRD mapping table: the buyer's full address is on its own always-
  required row, so a missing buyer city or post code now counts as VAT-relevant. Two new broken
  invoices for it; the eval has 32 cases.
- Later the same day: docs/REQUEST_PREVIEW.md shows, word for word, what one explanation request
  would send to Anthropic (settings, system prompt, three real user messages), generated from the
  code; a command writes all 32 eval requests without a key. A test fails if the file and the code
  drift apart. So the privacy decision can be made on the real bytes, not on a description.
- Worked out the most the first model run can cost before any key exists: recording the 32 eval
  cases costs at most 0.29 USD on Haiku 5.5 and 11.30 USD on Opus 5.5. It's an upper bound, not a
  measurement: every step rounds up (bytes instead of tokens, the dearest input price, full output,
  every retry billed).
- Fixed the official rule texts file listing the same field twice for 8 of 1646 rules.
- Later: `python -m nocap.result FILE` checks one invoice from the terminal and prints the full
  result as JSON, with the AI part off unless a key is set. A rejected invoice exits 0 (it's a
  result, not a crash); only a failed validator exits 1. So the engine can be shown before the
  web app exists.
- Recording the eval against a real model now keeps every paid answer: each answer is saved as it
  arrives, and an interrupted run can resume, sending only the cases still missing.
- Afternoon: docs/EVAL_REVIEW.md puts all 32 reference explanations on one page, each with what
  the model is given, the reference in German and English side by side, and an empty box to tick.
  It's generated from the references; regenerating keeps my ticks and notes, and drops a tick
  only where the reference changed since I checked it. Until I've ticked them, no model score
  means anything.
- Late afternoon: docs/DE_REVIEW.md lists all 22 German texts the backend can show, each next to
  its English twin and a link to its line, so a native speaker can review them on one page. A test
  fails if a German string marked for review is missing from the page.
- docs/DEMO.md takes three files through the terminal check with the AI part off: an official
  sample (green), the same sample without the seller's city (red, VAT-relevant, BR-DE-3) and a
  ZUGFeRD MINIMUM PDF (red, not an e-invoice). The JSON on the page is real output, and a test
  fails if the page drifts from what the command prints.
- docs/AI.md now has a whiteboard diagram of the AI layer in 11 numbered boxes, with a table that
  links each box to its code and to one test that proves it.
- Checked whether prompt caching really happens: Anthropic only caches a prompt prefix of at least
  512 tokens on Haiku 5.5 and Opus 5.5. Our system prompt is 3,587 bytes and 604 words, so it is
  expected to be long enough, but tokens can't be counted without a key. The doc says "expected,
  not yet seen" until the first real run shows cache tokens.
- Evening: every command (`nocap.evaluation`, `nocap.result`, the review pages, the cost report,
  the demo) now answers `--help` and turns a wrong argument into one plain line instead of a
  traceback. A test finds every command by itself, and it caught two new ones the first version
  of the fix had missed.
- Recording the eval now has a hard spend stop: `record --max-usd N` is required with a key, and it
  refuses to send a request that could take the run past N. After it ends, it prints one screen:
  outcomes, cost in USD from the logged calls, cache tokens, and "prompt cache: seen / not seen".
- docs/FIRST_RUN.md walks through the day the API key arrives, step by step (load the key without
  typing it, record Haiku 5.5 with a 0.30 USD stop, resume, score, write it down, unload the key).
  A test runs every command on the page through its real parser. Writing it found three gaps:
  nothing in the code reads `.env`, the recordings folder didn't exist yet, and the cost report
  can't read a recording.
- Late: the local test run no longer "fails" on Windows just because 7 tests need tools the
  laptop doesn't have. Those 7 are now a named list with their exact reasons; any other skip still
  fails, and in CI every skip fails as before. The local exit code went from 1 to 0.
- docs/FIRST_RUN.md now starts with setting up the Python environment by hand (no `make` on
  Windows), and the line that loads the key from `.env` accepts quotes and spaces. A test runs
  that line in a real PowerShell on tricky `.env` files.
- Found on the way: the laptop's test environment was Python 3.13, while the project, the lock
  file and CI use 3.12. The set-up steps were run for real with 3.12 in a clean folder, and the
  full suite passed there too.
- Number: 465 tests pass on main after the evening merges (446 after the afternoon, 393 after the
  morning), 485 after the late merges; eval self-check 32/32 (tests the eval, not a model).
- Screenshot: TODO
- Open question: still the API key, spending cap and what may be sent to Anthropic, my decisions
  before the first real explanation.

## 2026-12-03
- The second half of the AI goal, "the app works with the API off", now has a test that runs
  the check exactly as a user would: `python -m nocap.result` as its own process, no API key in
  its environment, the real validator in Docker, on one invoice with VAT-relevant errors and one
  valid one. It must exit 0, print the full result with every error shown in the validator's own
  words, and print exactly one "API off" line and nothing else on stderr. Its output must also
  equal what the code produces from the stored validator reports the other tests use, so the
  same test notices when those stored reports go stale. Number: 15 s for both files.
- docs/AI.md now takes the AI goal clause by clause (German, English, clear, works with the API
  off) and names the test that proves each one today, and what only the first real model run can
  show: the model's score, real cost, whether prompt caching happens. A test keeps that table in
  step with the code and with docs/EVAL.md.
- The laptop's test environment is rebuilt on Python 3.12.15 from the hashed lock file, the same
  version as CI. The full suite passes on it.
- README: replaced the "Phase 0" line with what works today and what doesn't (no website yet, no
  real model call yet).
- Number: 489 tests pass on main after the merges (485 before), on Python 3.12, exit code 0.
- Later: the tests now fail when they run on a Python the project doesn't support, with a message
  pointing to the setup steps. The first version compared versions differently from pip; fixed
  before merging (docs/FAILURES.md).
- CI has a new `audit` job: pip-audit checks every package in both lock files against the published
  vulnerability database and fails on any finding. First result: 0 known vulnerabilities. Ignoring
  an advisory needs a written reason, enforced by a test.
- Number: 502 tests pass on main, on Python 3.12, exit code 0.
- CI now measures test coverage: 95.8 % of `backend/nocap` with branch coverage, the same number
  in CI and on the laptop. The floor is 95 %, so it can't quietly drop; nobody writes tests just to
  raise it. The three least-covered files and why are written next to the setting.
- Dependabot opens one pull request a week that moves the pinned GitHub Actions to their newest
  release. Python packages stay manual: it can't regenerate our hashed lock files.
- A new `secrets` CI job scans the whole git history with gitleaks (pinned version, checksum checked
  before it runs). First scan: 0 findings. My first fake key didn't trigger it at all
  (docs/FAILURES.md).
- The dependency audit also runs every Monday on main without a push, so a new advisory on an
  unchanged lock shows within a week.
- Number: 525 tests pass on main, on Python 3.12, exit code 0; coverage 95.8 %.
- The type checker (mypy, strict) already covered the app code; it now checks every Python file
  outside `tests/` (25 -> 29 files, 13 small fixes in two data scripts, no new ignores). A test
  keeps it that way: strict stays on, a new script can't be left out, and every `type: ignore`
  names its error and says why. `tests/` itself isn't checked yet (about 190 errors, mostly JSON
  fixtures read as plain dicts).
- The one real gap the coverage report showed: no test fed the parser an unreadable yes/no field
  (the charge-or-allowance indicator). Tested now on the official sample in both formats: the
  parser never guesses, names the field as unreadable and still reads the amount. No code change
  was needed. Coverage 95.8 % -> 96.2 %, floor raised to 96.
- Wrote down how to update the locked Python packages by hand, and found that the command I had
  documented, `make lock`, updates nothing (docs/FAILURES.md). It now takes `UPGRADE=all` or a list
  of packages; with it, 3 versions would move today.
- Number: 544 tests pass on main, on Python 3.12, exit code 0; coverage 96.2 %.
- The validator's Docker image is now scanned for known vulnerabilities on every pull request: a
  new `image-scan` CI job runs Trivy (pinned version, checksum checked before it runs) on the image
  built from `validator/Dockerfile` and prints the findings by severity. It reports only, it never
  fails CI yet. First scan: 212 known vulnerabilities, 0 critical, 0 high, 200 medium, 12 low; 117
  have a fixed version. 211 are in the operating-system packages of the Java base image, 1 in a Go
  tool inside it, 0 in the KoSIT validator itself. So most fixes will come from a newer base image.
- First real package update with the new how-to: httpx2 and httpcore2 2.16.2 -> 2.17.0,
  opentelemetry-api 1.45.2 -> 1.45.3 (all pulled in by the Anthropic SDK), both lock files, every
  pin hashed, audit still clean. Following the page on Windows showed three clumsy spots, fixed in
  the same change: one variable now says what to update, how to only look at what would move, and
  check for Python 3.12 before deleting the environment.
- The type checker (mypy, strict) now checks `tests/` too. 13 test modules that aren't clean yet sit
  on an exclude list that may only shrink, and a test enforces it: a new test module is checked from
  its first line. Strict errors in `tests/`: 212 -> 124.
- Moved the validator's Java base image to its newest build (same `eclipse-temurin:17-jre` tag, same
  Java 17, newer Ubuntu packages). Image scan: 212 -> 112 known vulnerabilities, 117 -> 17 with a
  fixed version, still 0 critical and 0 high. Re-ran the validator on every stored report: verdicts,
  rule ids and messages identical, only the check timestamps differ.
- The test runner now lists the 10 slowest tests and how much time is spent outside them (setup).
  One test takes about 40 % of all test time: it starts the validator 26 times, once per broken
  invoice. One start with all 26 files took 7 s. Decided to batch it in the tests (docs/DECISIONS.md).
- Decided the image-scan gate: CI will fail on critical or high findings that have a fix (docs/DECISIONS.md).
- Number: 561 tests pass on main, on Python 3.12, exit code 0 (530 s; slowest test 159 s).
- Built the batched validator call for the tests: 26 broken invoices in one container take 8.4 s
  instead of 148 s one by one. The test that compares it with the one-file call found 25 of 26 reports
  identical and one message different (docs/FAILURES.md), so it is not used by the slow tests yet.
- The type checker now uses the published type hints for PyYAML and jsonschema (dev-only packages,
  pinned with hashes). 11 "no type hints here" exceptions in the tests are gone.
- Merged the batched validator call for the three slowest tests. Locally: the broken-invoice rule
  text test 148 s -> 14 s, the example-source check 45 s -> 12 s, the evaluation inputs 38 s -> 18 s.
  The new test that compares batched and single runs for all 26 broken invoices takes about 2 minutes
  itself, so the CI tests job went from 7:10 to 5:21, not more. The app still checks one upload per
  validator start.
- The image scan is now a gate: CI fails on a critical or high finding that has a fixed version.
  To be sure it works, I lowered it to medium on a throwaway commit, watched it fail, and reverted.
  It also runs in the weekly Monday job, and Dependabot now proposes new builds of the validator's
  base images (same tag, never a new Java major version). Surprise: the same image showed 112 known
  vulnerabilities one run and 115 ten minutes later. Trivy downloads its database on every run, so
  the count can change without our code changing.
- Six more test modules are type-checked (strict errors in the remaining excluded tests: 123 -> 84),
  and the type checker uses the published hints for defusedxml too.
- Number: 578 tests pass on main, exit code 0 (627 s locally).
- Two more test helpers now start the validator through the app's own function instead of their own
  copy of the docker command. A new test fails if any Python file builds its own `docker run`. It
  found 4 copies, not 2: two of them check the process exit code, so I kept them as written exceptions
  for now (docs/DECISIONS.md).
- The image scan now says what it measured against: "Measured with Trivy 0.76.2, vulnerability DB v2
  updated 2026-12-03T13:06:23Z", above the table. Same image, newer database: 115 known
  vulnerabilities, 44 with a fix (17 with a fix this morning), still 0 critical and 0 high.
- Did not merge Dependabot's first base-image update (alpine 3.22 -> 3.24 in the build stage): CI was
  green, but validator/README.md still listed the old version, so the docs would have been wrong. It
  comes back together with the README change and a test that keeps the two in sync.
- Number: 584 tests pass on main, exit code 0 (618 s locally).
- Every test module is now type-checked strictly: the list of excluded test files is empty (it started
  at 212 errors two days ago). The empty list and its test stay, so excluding a file again is a
  visible change.
- The test for the 86 official samples now runs through the app's own validator command and checks
  that every single report says "accept", so a failure names the file instead of one exit code for
  the whole batch. The command-line check from the first week is the only test with its own docker
  command left, on purpose: it is the proof that a file validates from the command line.
- A new test checks that the command-line scripts (Makefile, validate.ps1) use the same hardening flags
  as the app (no network, read-only file system, the two temp folders). It reads the flags from the
  app's code, so the test has no copy of its own that could drift. No difference found.
- Number: 586 tests pass on main, exit code 0 (644 s locally).
- docs/EVAL.md now says what the eval does not cover. The configuration has 463 rules that can report
  an error; the 32 eval cases exercise 27 of them (6 %). The biggest family with no case at all is the
  core EN 16931 rules (58). A test recomputes every number from the data, and it caught my own first
  draft, which said 7 families had a case instead of 6.
- I followed my own setup docs on Windows in a fresh copy of the repo, command by command, like a
  stranger would. Four places failed: Windows blocks the validator script by default, `py -3.12` had
  no 3.12 installed, PowerShell 5.1 has no `&&`, and the demo never said to build the validator image
  first. Three are fixed in the docs; for the first I chose a flag that applies to one process only
  (tested: the default setting reproduces the error, the flag gets past it).
- The validator's build image moved to alpine 3.24, and a new test checks that the version table in the
  validator README names exactly the images the Dockerfile uses. The automatic update PR had changed only
  the Dockerfile, so CI was green while the README was wrong.
- Decided how NoCap can explain errors with the API off: with the written reference explanations from
  the eval, but only the ones I have checked by hand. Not built yet.
- Number: 596 tests pass on main, exit code 0 (499 s locally).

## 2026-12-04
- Written explanations are built, behind my own tick. Every explanation now says who wrote it
  (`source: model` or `reference`). With the API off, an error gets a written reference explanation only
  if its whole input matches exactly, it passes the same checks a model answer gets, and I have ticked
  it in the review sheet. Today 0 are ticked, so nothing changes for a user yet; at most 27 of the 463
  error-level rules can ever get one this way. API contract 0.1.4 -> 0.1.5.
- Three new broken test invoices for the core EN 16931 rules, which had none: a negative item price
  (BR-27), a line period that ends before it starts (BR-30) and a seller e-address without its scheme
  (BR-62). Each keeps every element and changes one value, so the XML schema passes and the business
  rule is what fails. The validator reports exactly one error for each. The test files now hit 27 of
  the 463 error-level rules (24 before).
- Surprise from the validator: with a negative price but the line amount unchanged, the sign is the
  error, and "quantity x price is not the line amount" is only a warning.
- Decided how to test broken ZUGFeRD PDFs without redistributing the official samples, which have no
  licence: a small PDF I build myself around a broken copy of an Apache-2.0 test invoice. Not built yet.
- The Windows execution-policy docs change is waiting: two of its new tests assume Windows PowerShell
  and failed on the Linux CI runner.

## 2026-12-06
- The Windows validator command is on main: the README shows `powershell -ExecutionPolicy Bypass -File`
  with one sentence on why (Windows blocks scripts by default; the flag applies to that one process and
  changes no setting). A test checks that every documented run carries the flag, that no file suggests a
  permanent policy change, and that the README line really loads the script, while the same line with
  the default policy is refused on Windows.
- Proof for both API-off texts on a real validator run, on the red demo file (BR-DE-3): as shipped the
  error shows the validator's own message; with that one case ticked in a copy of the review sheet, the
  same command gives the written explanation word for word, marked `source: reference`, and nothing else
  in the result changes. The AI docs now say plainly that today nothing is ticked, so users with the API
  off see the validator's message.
- Number: 626 tests pass on main (8 known local skips), lint, format and type checks clean.
- Two broken ZUGFeRD PDFs, the format small businesses mostly receive: a one-page PDF written by the
  repo's own generator (standard library only), with a broken copy of an Apache-2.0 test invoice
  attached as `factur-x.xml`. A test checks that NoCap pulls out exactly the committed XML and that the
  real validator run on the PDF reports the expected rule (an unknown payment means code, BR-CL-16, and
  a line period that ends before it starts, BR-30). Written next to the files: not PDF/A-3, no visible
  invoice, built by me.
- Two more broken files for core rules: an invoicing period that ends before it starts (BR-29) and a
  three-letter buyer country code, `DEU` instead of `DE` (BR-CL-14). The test files now hit 30 of the
  463 error-level rules.
- Measured how long a check takes, on my laptop with the API off, one validator container per file as
  the app does it: median 6.85 s per file over the 115 committed files, of which 6.82 s is the
  validator. Everything NoCap does itself, including taking the XML out of a PDF, stays under 0.1 s.
  The same 115 files in one container took 23.8 s instead of 13 min 21 s, so most of the time is
  starting Java and loading the rules, not the check. One laptop run, not a server benchmark
  (docs/PERFORMANCE.md).
- Decided: with the API off, the four schema and XML errors the test files produce get a fixed,
  hand-written text that only fills in the element name from the validator's message, behind the same
  review tick as the other written explanations. Not built yet.
- Number: 639 tests pass on main (8 known local skips), lint, format and type checks clean.
- Evening: built the schema-error texts. Four German and English texts, each filled in only with an
  element or type name that the pinned schemas define, so a value from the invoice can never end up in
  them. They sit as four unticked boxes at the end of the review sheet; until I tick them, users still
  see the validator's message.
- Two more broken files for schema errors no file hit before: the amount due removed (a required
  element missing at the end of a group) and the amount due without its currency (a required attribute
  missing). I had planned "a value outside a list" instead; the pinned schemas have no such checks, so
  that error can't happen with this validator.
- The performance doc now says why 91 of the 116 ZUGFeRD PDFs never reached the validator. Most
  surprising: 59 of the 63 "invalid" files are not invoices at all, but validation reports and
  attachments that FeRD ships next to its samples.
- Six new reference explanations, one for each rule that a broken file hits but the eval didn't cover
  (negative item price, period end before start for the invoice and for a line, e-address without
  scheme, unknown country code, unknown payment means). The eval has 38 cases now, all waiting for my
  tick. The most the first model run can cost moved from 0.29 to 0.34 USD on Haiku 5.5 and from 11.30
  to 13.41 USD on Opus 5.5; the spend stop moved from 0.30 to 0.35 USD after a test showed the old one
  no longer covered the whole run.
- Number: 654 tests pass on main (8 known local skips), lint, format and type checks clean.
- Late evening: written texts for the two new schema errors (an element not complete, an attribute
  missing), same rules as the first four: only names the pinned schemas define are filled in, and an
  attribute slot takes only attribute names. Six schema/XML texts now, all unticked.
- A broken file for VAT category E (exempt): one edit of the only official sample that uses only
  category E, with the exemption reason code removed. The real validator rejects it with exactly one
  rule, BR-E-10. A matching file for reverse charge (AE) couldn't be built with one rule: removing the
  buyer's VAT id gives two rules (the sample also has a charge at document level), and removing the
  seller's VAT id is accepted, because the rule also takes the seller's tax number, which the sample
  has. Decided to add the buyer file with both rules pinned (next).
- Number: 654 tests pass on main (8 known local skips), lint, format and type checks clean.

## 2026-12-07
- Changed: a written reference explanation for BR-E-10 (VAT category E, exempt, without an exemption
  reason), so that rule is an eval case too. Unticked, like all the others.
- A broken file for reverse charge (VAT category AE): one edit of the official reverse-charge sample,
  the buyer's VAT id removed. The real validator rejects it with BR-AE-02 (the line) and BR-AE-04 (the
  charge at document level), both asking for the same missing id; both rules got a reference
  explanation. The eval has 41 cases now; the most the first model run can cost moved to 0.37 USD on
  Haiku 5.5 and 14.48 USD on Opus 5.5, and the spend stop to 0.40 USD.
- A CII version of the VAT-exempt file (ZUGFeRD carries CII, which is what small businesses mostly
  receive). Same edit, same rule, but a surprise: the validator's CII rule text says "VAT Breakdown"
  where the UBL text says "VAT breakdown". Written explanations are matched on the exact input, so
  this file gets none, even after I tick BR-E-10. I kept it that way (see DECISIONS).
- Measured running the validator as a long-lived server instead of one container per file: 0.04 s
  instead of about 6.4 s per file, but the results were not identical (wrong line numbers for schema
  errors, a changing file name in XML errors). Not used for now (see DECISIONS and FAILURES). The
  numbers and the reasons are now written up in PERFORMANCE.md too, measured on my laptop, not on AWS.
- A CII version of the reverse-charge file: same edit, same two rules, and this time the same rule text
  as UBL, so it joined the two existing references instead of becoming a new eval case. It tripped the
  leak test on the word "Rechnung" (see FAILURES).
- Number: 41 of 41 reference explanations pass their own checks; lint, format and type checks clean.
- A broken file for VAT category O (not subject to VAT): one edit of the only official O sample, a seller
  VAT id added next to the seller's tax number, like a sender whose invoice template always prints its
  VAT id. The validator rejects it with exactly one rule, BR-O-02, which forbids VAT ids with this
  category. I added a VAT id rather than removing the exemption reason, because that would only repeat
  the VAT-exempt file's mistake. Its CII version gives the same rule with the same text, so the eval
  grew by one case only, to 42; the most the first model run can cost is now 0.38 USD on Haiku 5.5 and
  14.83 USD on Opus 5.5, the spend stop stays at 0.40 USD.
- A third ZUGFeRD PDF test file: the CII reverse-charge file as a ZUGFeRD EN 16931 invoice inside a PDF
  I generate myself. Same two rules, same text, so no new eval case.
- Number: 42 of 42 reference explanations pass their own checks; 655 tests pass on main (8 known local
  skips); lint, format and type checks clean.
- The weekly CI schedule (Mondays 05:17 UTC, dependency audit and image scan) did not start this
  morning: by 07:43 UTC GitHub had never started a scheduled run of this workflow. A manual run of the
  same workflow on main passed all 6 jobs. GitHub says scheduled runs can be delayed or dropped under
  load, so I am not guessing at a cause after one miss: I check again on Monday 14 December, and only
  look for a cause if it misses twice. SECURITY.md gets its "seen working" line only once a scheduled
  run really happened.
- A table in the broken-files README of which VAT categories have a test file: S, E, AE and O do; Z, K,
  G, L and M don't, each with the reason. Z turned out to have none, although I had assumed it did; the
  table follows the files, not my plan. Z has an official sample, so a file is possible; K has no
  official XRechnung sample at all.
- A fourth ZUGFeRD PDF test file: the CII "not subject to VAT" file inside a PDF I generate myself.
  Same rule (BR-O-02), same text, so no new eval case.
- A test that recomputes the counts in EVAL.md's "Test set" line from the data, after that line had
  gone stale once. Changing one number in the sentence now fails the suite.
- Measured whether a VAT category K (intra-community supply) test file is possible without an official
  sample: a copy of the standard sample needs 6 edits before the validator accepts it as a valid K
  invoice, and without the customer's VAT id it fails exactly one rule, BR-IC-02. Building it next.
- Number: 659 tests pass on main (8 known local skips).
- Built the K test file: the 6 edits are listed in the broken-files README together with the validator
  errors each one prevents, and a test builds the valid K copy in a temporary folder and checks that
  the validator accepts it with no message at all, so the broken file is provably one mistake away
  from a valid invoice. The valid copy is not committed; the folder holds broken files only. BR-IC-02
  is the first rule of its family in the eval, which now has 43 cases; the most the first model run
  can cost is 0.38 USD on Haiku 5.5 and 15.19 USD on Opus 5.5, the spend stop stays at 0.40 USD.
- The K test file now also exists as CII and as a ZUGFeRD PDF I generate myself. Both give the same
  verdicts as the UBL file: the valid copy is accepted with no message, and without the customer's VAT
  id only BR-IC-02 fails. One surprise: in CII the validator reports BR-IC-02 once per K line (twice
  here), in UBL once. Same rule text, so no new eval case.
- A broken file for VAT category Z (zero rated), one edit of the only official Z sample: the
  zero-rated line gets the 19 % rate of the other lines, like a copied line. The validator rejects it
  with exactly one rule, BR-Z-05. The eval now has 44 cases; the most the first model run can cost is
  0.39 USD on Haiku 5.5 and 15.54 USD on Opus 5.5, the spend stop stays at 0.40 USD.
- Number: 661 tests pass on main (8 known local skips).
- The zero-rated (Z) test file now also exists as CII and as a ZUGFeRD PDF I generate myself. Both
  are rejected with exactly BR-Z-05, with the same rule text as UBL, so no new eval case. Z now has a
  UBL, a CII and a PDF file, like AE, O and K.
- A first test file for the decimals rules (BR-DEC, 21 rules, none tested before): on an electricity
  and gas invoice with kWh prices to 4 decimals, the gas line's net amount is the exact 328 x 0.0405 = 13.284
  instead of 13.28, the amount a tool that forgets to round would write. The validator rejects it with
  BR-DEC-23 and the UBL syntax rule for amounts, UBL-DT-01. No total fails, because the validator
  rounds the sum of the line amounts before comparing it: 13.285 or more would also break BR-CO-10.
  The eval now has 46 cases; the most the first model run can cost is 0.41 USD on Haiku 5.5 and
  16.24 USD on Opus 5.5, so the spend stop moved from 0.40 to 0.41 USD.
- Decided the CII version of that file keeps one rule: CII has no syntax rule about decimals, so it
  can only fail BR-DEC-23.
- The decimals file now also exists as CII and as a ZUGFeRD PDF I generate myself. Both are rejected
  with BR-DEC-23 only, with the same rule text as UBL, so no new eval case (still 46). Seven of the
  broken files now also exist as a PDF. Building the CII version showed the edited line is gas, not
  electricity; the README, the file's description and this log said electricity, now corrected.
- The weekly security run worked for the first time on main: the Monday run did only the
  dependency audit and the image scan, both passed, and the other four jobs were skipped, as
  SECURITY.md promised. GitHub started it at 17:05 UTC, almost 12 hours after the 05:17 in the
  schedule, so SECURITY.md now says "some time that Monday" instead of a time.
- EVAL.md now says why two rule families will have no test file: BR-AF and BR-AG are only about the
  VAT categories IGIC and IPSI (codes L and M), and no sample in the repo uses either code. A test
  checks that against every XML file, so the sentence breaks if one ever does.
- The first test files for the two syntax rule families (rules about how the XML is written, on top
  of the business rules). CII: the seller has two contacts where the CII syntax rules allow one; the
  XML schema accepts it, the validator rejects it with CII-SR-455 only. The same file also exists as
  a ZUGFeRD PDF I generate myself (eight broken files now have a PDF). UBL: an invoice line note
  that already reads as two sentences, split into two notes; the schema allows several, UBL-SR-34
  only one. The eval has 48 cases now; the first model run costs at most 0.43 USD on Haiku 5.5 and
  16.94 USD on Opus 5.5, so the spend stop moved to 0.43 USD.
- The broken-files README heading said "six" PDFs while the text below it said seven. The heading
  has no number now, and a test checks the number in the text against the real count.
- Decided that export outside the EU (BR-G) gets a "no file" line instead of a test file (below).
- Number: 665 tests pass on main (8 known local skips); the local run took 1330 s.

## 2026-12-08
- Changed: the slowest test, which checks that validating many files in one go says exactly what
  validating each file alone says, had grown to 45 % of a local test run: it starts one validator
  container per broken file, and every new broken file made it ~11 s slower. On my laptop it now
  compares a named set of 7 files, one for each kind of difference the batch could make; GitHub CI
  still compares every file on every push and pull request, so the gate did not get weaker.
- EVAL.md now says why export outside the EU (BR-G) has no test file, and a test checks that no XML
  in the repo uses that VAT category.
- Built: the first test file for the XRechnung Extension rules. It is the official extension sample
  04.02a with one deletion: the first sub invoice line loses its VAT information. The validator
  rejects it for exactly one rule, BR-DEX-03. A test reads the extension id out of the pinned rules
  and checks that every BR-DEX rule only runs when an invoice declares it, so a normal XRechnung
  never gets these errors. The eval has 49 cases now; the full local run after it: 672 tests,
  901 s. With the CVD and split payment notes on top: 680 tests, 625 s.
- EVAL.md now says why the CVD rules (BR-DE-CVD) and split payment (BR-B) have no test file. CVD:
  every correct CVD invoice already breaks BR-CL-13, because the code list that rule checks has no
  "CVD", so any broken copy would also report a rule the sender can't fix. Split payment: both rule
  texts are about VAT category B, which BR-B-01 ties to Italian invoices, and no file in the repo
  uses B. Tests read both facts out of the pinned validator rules.
- Decided: the XRechnung Extension rules (BR-DEX) get a test file from one deletion in an official
  extension sample; the CVD rules (BR-DE-CVD) get a "no file" line instead (both below).
- Number: that one test went from 595 s to 48-72 s locally. The whole local run took 547 s right
  after the change, but 1239 s in a second run on a busier laptop, so the total depends a lot on
  the machine (setup alone went from 254 s to 526 s between the two).
- Open question: should a rule the official samples are accepted with still count as a full error
  when the same invoice is rejected for something else?
- Fixed: an error the official validator tolerates for one kind of invoice is now marked
  "tolerated" per rule, read from the validator's own configuration file (scenarios.xml), not only
  when the whole file is accepted. Before, a rejected CVD invoice showed BR-CL-13 as a full error the
  sender can't fix, and its headline said NoCap had not classified the problem. The validator's
  report says "error" even for such a rule; only its config lists, per kind of invoice, which rules
  are lowered. That list is generated from the pinned image and a test checks it still matches.
- Number: 4 rejected copies of official samples now get the right headline; on all 142 XML files
  in data/ the flags did not change. The full local run after it: 697 tests.
- Decided: the reason for "no CVD test file" is gone with this fix, so a measurement of which CVD
  rule one deletion would break comes next, after the five planned core-rule files.
