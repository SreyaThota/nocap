# Decisions

Dated entries: "We chose X over Y because ...". Short and honest. I make the final call on every decision recorded here.

<!-- ## YYYY-MM-DD — Title
Chose: X over Y
Because:
Revisit when: -->

## 2026-11-27 — The official KoSIT validator is the only judge of validity
Chose: running the official KoSIT validator (pinned version, in Docker) over writing my own rules or asking an LLM
Because: the BMF letter of 15 Oct 2025 (Rn. 35a) says a business may rely on the technical result of a
suitable validation tool. My own rules could drift from the official ones, and an LLM can be confidently wrong.
The LLM will only explain errors the validator already found.
Revisit when: XRechnung 4.0 ships (expected spring 2027). The version bump is a planned, tested change.

## 2026-11-27 — Three kinds of result, not just green/red
Chose: format error / business-rule error on VAT-relevant details / other business-rule error, over a single valid/invalid verdict
Because: the BMF letters treat these differently. A format error means the file is not an e-invoice at all
(15 Oct 2025, Rn. 6a). A business-rule error only makes the invoice non-compliant if it concerns a mandatory
VAT detail (Rn. 35a; 15 Oct 2026, Rn. 22–23). A missing buyer reference (BT-10) is rejected by KoSIT but is
not relevant for VAT. Until a rule is mapped with a source, NoCap shows it as unclassified instead of guessing.
Revisit when: the rule-to-VAT-detail mapping is sourced from the official Zuordnungstabelle.

## 2026-11-27 — Pin every validator artifact by checksum, run it locked down
Chose: version + SHA-256 for the validator jar and configuration, base images pinned by digest, container
with no network, read-only filesystem and a non-root user, over "latest" tags
Because: rule results change between configuration releases, so a report is only meaningful if I know
exactly which rules produced it. Invoices are untrusted input, so the validator gets no network and no write access outside its output folder.
Revisit when: a new KoSIT release comes out.

## 2026-11-27 — The export will include the KoSIT report
Chose: including the official validation report in the accountant export
Because: the BMF letter of 15 Oct 2025 (Rn. 35a) recommends keeping the validation report as evidence.
Revisit when: the export format is designed (Phase 4).

## 2026-11-27 — Read KoSIT's verdict, never count errors
Chose: taking accept/reject from the report's assessment (`rep:accept` / `rep:reject`) over "any error means invalid"
Because: four official KoSIT samples are accepted even though their reports list error-level rules that KoSIT
currently tolerates. Counting errors would have marked official examples as invalid. Those files show as
"valid with notes" (yellow), not green, so the tolerated errors stay visible.
Revisit when: KoSIT stops tolerating these rules in a new configuration release.

## 2026-11-27 — Broken test files are generated from a spec, not edited by hand
Chose: one `cases.json` (source sample, exact edit, why, expected rules) plus a generator, over hand-edited XML files
Because: every broken file stays traceable to an official sample and a reason, an edit that matches twice is
refused, and a test fails if a file drifts from its spec. It also showed that one mistake can break several
rules (a wrong currency code also breaks BR-CO-15), which matters for how errors are explained.
Revisit when: I need broken files that cannot be made with a single text edit (e.g. ZUGFeRD PDFs).

## 2026-11-27 — ZUGFeRD samples are downloaded by a pinned script, not committed
Chose: a fetch script with pinned URLs and SHA-256 checksums into a git-ignored folder, over committing the PDFs
Because: the official FeRD sample package has no licence or terms of use, and my repo is public. Downloading
by checksum gives the same reproducibility without redistributing files I have no clear right to share.
Revisit when: FeRD publishes a licence for its samples.

## 2026-11-27 — The result colour is derived, never decided
Chose: deriving red/yellow/green from KoSIT's assessment plus the findings, over letting any component pick a colour
Because: reject → red; accept with errors, warnings or hints → yellow; otherwise green. The explanation layer
can only explain findings, it cannot change the colour, so the validator stays the only source of truth.
Revisit when: the API is implemented in Phase 4.

## 2026-11-27 — CI fails if any test is skipped
Locally, tests that need Docker or `make` skip when the tool is missing, which is convenient on a
laptop. In CI a skip would hide a broken setup: the validator tests would simply not run and the
pipeline would still be green. So CI uses a small runner that turns every skip into a failure,
and the ZUGFeRD sample tests fail instead of skipping when the download is missing.

## 2026-11-27 — Uploaded XML is parsed with defusedxml
Every upload is untrusted input. Python's standard XML parser is open to entity-expansion attacks
("billion laughs"), so uploaded files go through defusedxml, which refuses DTDs and entities.
Further libraries for the parser: pydantic for the internal invoice model and pypdf to pull the
embedded XML out of a ZUGFeRD PDF (never reading the PDF picture). All versions are pinned in a
hashed lock file so CI installs exactly what I tested.

## 2026-11-28 — A file that never reached the validator gets no validator verdict
Some uploads are stopped before the KoSIT validator runs: a PDF with no invoice XML inside, a
ZUGFeRD MINIMUM or BASIC-WL file (not a valid e-invoice format), an unreadable PDF, or XML with
entity declarations that I refuse for security. For these the result says `assessment: null`
("the validator was not asked") and names the reason, instead of pretending KoSIT rejected them.
MINIMUM and BASIC-WL are not sent to KoSIT at all: the XRechnung configuration has no scenario for
them, so the report would only say "no scenario matched" and tell the user nothing new.
Revisit when: the validator configuration covers ZUGFeRD profiles directly.

## 2026-11-28 — Lock files are built inside the same Python as CI
My laptop runs Python 3.14 on Windows, CI runs 3.12 on Linux. A lock file compiled on the laptop
could pin different versions than CI needs, so `make lock` runs pip-compile inside a pinned
python:3.12-slim image. `pyproject.toml` says what the backend needs (lower bounds), the lock says
exactly what runs (versions plus SHA-256 hashes).

## 2026-11-28 — "VAT-relevant" only when the official table says so
The BMF letter of 15 Oct 2025 says only errors on mandatory VAT details make an invoice
non-compliant. To sort validator errors, I use the KoSIT/FeRD table of mandatory details
(Stand 25 Jul 2025, recorded with its SHA-256) and the rule texts read from the pinned validator.
A rule is "VAT-relevant" only if its failure necessarily breaks an unconditional mandatory detail
from that table. German CIUS rules (BR-DE-*) whose fields are not in the table stay
"unclassified", because the BMF letter of 15 Oct 2026 speaks of core-model rules only. The
currency code (BR-CL-04) also stays "unclassified": every amount on the invoice is stated in it, so
"not in the table" does not clearly mean "harmless". When in doubt: unclassified, never harmless.
Revisit when: the validator configuration changes (a test fails then) or the table gets a new version.

## 2026-11-28 — An unreadable value is recorded, never guessed
The parsers are lenient: a missing field is empty, and a field that is there but unreadable (a
German date "04.04.2016", an amount "336,90") is empty too, but its business term goes into an
`unreadable` list. Money is Decimal, never float. Validity stays the validator's job; the parsed
model only feeds the summary, the export and later hints, and it must never invent a value.

## 2026-11-28 — A PDF may unpack to at most 10 MB
A ZUGFeRD PDF is compressed, so a small upload can unpack to something huge. NoCap lists the
attachments by name, unpacks only the invoice XML, and stops at 10 MB per stream, the same as the
upload limit. Past that the result is "could not check this file". There is no in-process time
limit yet: Python can't safely stop a running thread, so that belongs to the job runner later.


## 2026-11-29 — Hints never change the colour
Chose: the green/yellow/red colour comes only from the validator's verdict, with hints in their own
"Notes" section, over letting a hint turn green into yellow (my first contract draft)
Because: an invoice that is past due on the day you check it is not a less valid e-invoice. If my
own observation changed the colour, it would look like an official verdict. The validator is the
only judge of validity, so hints may inform but not judge. I also left out a "VAT rate looks
unusual" hint: the validator already checks rate/category consistency, and a home-made rule about
which rates are normal would be a legal claim I can't source, with foreign rates as false alarms.
Revisit when: real users tell me the hints are missed or misread.

## 2026-11-29 — A missing amount is shown as missing, never as 0.00 or rounded
Chose: the summary's money fields may be empty ("not in the file"), over always sending a number
Because: an official sample the validator accepts has no VAT total at all. Inventing 0.00 would be
wrong, and rounding an amount like 10.005 would be guessing someone's total. Amounts with two
decimals or fewer are padded ("336.9" → "336.90"), which loses nothing.
Revisit when: never, unless the contract changes how money is sent.

## 2026-11-29 — The AI explains only from the official rule text
Chose: extracting every rule text from the pinned validator configuration into a generated data
file, over letting the model explain a rule id from what it remembers
Because: a model's memory of "BR-S-02" may be outdated or invented; the pinned text is exactly what
the validator checked. A test regenerates the file from the validator image and fails if it
differs, so the text can't drift from the rules. Schema errors have no rule text, so for those the
validator's own message is all the model gets.
Revisit when: the validator configuration is upgraded (the test forces it).

## 2026-11-29 — The model gets the rule, not the invoice, and never words the legal part
Chose: sending only the rule id, the official rule text, the field names and the category (plus the
validator's message with every value masked when there is no rule text), and a fixed sentence per
category for "why it matters", over sending the filled-in validator message and letting the model
write freely
Because: a business-rule message is the rule text with values from the invoice filled in, so the
rule text explains the same thing without names or amounts leaving NoCap. And the legal meaning of
an error is a claim I can only make with a source; the fixed sentences are the ones in my problem
write-up, and a test checks they still match it.
Revisit when: I decide whether invoice values may be sent at all; explanations may get more
specific then.

## 2026-11-29 — Which Claude model: measured, not assumed
Chose: the model id as a setting, starting with the cheapest model, and picking the final one by
running the same evaluation set on a cheap and a large model, over choosing the large model on an
estimate
Because: each rule is explained once and then cached, the text is short and grounded in a fixed
rule text, and bad answers are rejected by checks in code. If the cheap model scores about the same,
the larger one is cost without benefit. Both numbers go into the evaluation notes either way.
Revisit when: the first real evaluation run exists.

## 2026-11-29 — Hints are sent as codes and values, not as text
Chose: each hint is a fixed code plus fixed value keys per code (due date, day of the check,
amount), with the schema rejecting any other key, over the server sending a finished sentence
Because: the sentence must exist in German and English and is UI copy, so it belongs to the
frontend; the server only states facts read from the file. Fixed keys mean the frontend can't
depend on a value the server never sends, and a test fails if the hint engine adds one. Hints are
computed for the day of the check in Berlin, because "overdue" depends on that day.
Revisit when: a hint needs a value that isn't in its fixed list (then it's a contract change).

## 2026-11-30 — Model answers are checked by plain rules in code, and rejected when in doubt
Chose: word lists and patterns that reject an explanation if it misses the fixed legal sentence,
names a rule or business term that wasn't in the input, says anything about the invoice being
valid, accepted or deductible, or is in the wrong language, over trusting the prompt or asking a
second model to judge the first
Because: a prompt is a request, not a guarantee. A wrongly rejected answer costs one explanation
(the validator's own message is shown instead); a wrongly accepted one could tell someone their
invoice is fine. Plain rules mean every rejection can be read and explained, and they cost nothing.
Revisit when: real answers exist and the evaluation shows how often good answers are rejected.

## 2026-11-30 — Failures cost the explanation, never the result
Chose: retries for rate limits, server errors and timeouts inside the official SDK, one extra try
for a cut-off or badly shaped answer, and then "unavailable", over failing the whole check
Because: the validator's verdict is already there before the model is asked, and its own message is
a usable fallback. A slow or failing AI service must not stop anyone from seeing their result. Each
call is recorded with tokens, cache use and time, but only the class of an error, never its text,
because an error message can repeat parts of the request.
Revisit when: real latency numbers exist.

## 2026-11-30 — Cache explanations per rule, keyed on everything the model sees
Chose: one cached explanation per (prompt version, model, full model input), stored only after it
passed the answer checks, in a plain SQLite file, over asking the model for every upload or keying
the cache on the rule id alone
Because: the same few rules fail again and again, and an answer we already have and already checked
doesn't need to be paid for twice. Keying on the full input means a changed rule text, prompt or
model can never get an old answer. The input holds no invoice values, so neither does the cache, and
one person's upload can't show up in someone else's result. Failures are never cached, so a timeout
doesn't mean "no explanation" for that rule forever.
Revisit when: the database arrives (the cache moves into Postgres), or when the answer checks change
(answers already in the cache were checked by the old rules).

## 2026-12-01 — Costs are logged in US dollars, not euros
Chose: every model request is logged with its cost in USD from a price table copied from
Anthropic's pricing page (with the date it was read), over converting to euros
Because: Anthropic prices and bills in USD. A euro figure would need an exchange rate I'd have to
source and pin, and would still not match the card statement. The log says what the bill says; the
spending cap is set in USD too.
Revisit when: the app has other costs in euros (AWS) and one combined monthly number is needed.

## 2026-12-01 — Only names from the official schemas survive masking
Chose: before a validator message is sent to the model, every quoted word is masked unless it is a
type, element or attribute name read out of the XML schemas of the pinned validator configuration
(1,419 types, 2,217 elements, 41 attributes), over a pattern such as "words ending in Type"
Because: a pattern can't tell a schema name from an invoice value that happens to look like one;
"AcmeType" would have been sent unmasked. A list generated from the official schemas can be
checked, and a test regenerates it from the validator image and compares byte for byte. Bare
element names are still masked, because some are also plausible values ("G" is a VAT category
code, "City" could be a name). Known limit: a value exactly equal to a schema type or attribute
name is kept; that is a public schema word, not personal data.
Revisit when: the validator configuration is updated (the list is regenerated and the test fails
until it is).

## 2026-12-01 — A cached explanation is only as good as the checks it passed
Chose: putting a version of the answer checks into the explanation cache key, over keying only on
the prompt, the model and the rule
Because: every explanation passes plain code checks before anyone sees it (both languages present,
no verdict on the invoice, no rule id that wasn't in the input). If I make a check stricter, an
answer cached under the old checks would still be served without ever meeting the new one. A test
pins a fingerprint of the check code per version, so changing a check without a new version fails.
Revisit when: the cache moves to Postgres (Phase 4); the key stays the same.

## 2026-12-01 — The result headline is a fixed sentence from the backend, not from the model or the UI
Chose: one fixed German/English sentence per result type, picked by the validator's verdict and sent
by the backend in the result, over letting the model write it or having the frontend write its own
Because: the headline is the one sentence that sounds like a verdict, so a model never writes it.
The three sentences for rule errors are the same ones the explanations must start with, taken
word for word from docs/PROBLEM.md, and the accountant PDF (Phase 4) will print the same sentence.
One tested source means the result card and the PDF can't say different things. Hints ("payment
overdue") stay codes that the frontend turns into a sentence, because they are observations built
from values, not legal wording.
Revisit when: a native German speaker reviews the strings (all German text is still marked for review).

## 2026-12-01 — 22 reference explanations, not 30, and no similarity score
Chose: one reference explanation per distinct model input that the test files really produce (22),
scored on four plain checks (answered, passes the answer checks, right "who should fix it", names
the rule's subject in both languages), over padding the set to ~30 or scoring with BLEU/embeddings
Because: an invented input would test a prompt the product never sends, and a test pins the set to
what the validator really reports. A word list and the real answer checks say *what* failed; a
similarity score only says "less similar". The first answer is recorded raw, without the product's
one retry, so the eval measures the model and not the retry.
Revisit when: new broken files add new rules, or the first real model run shows the checks miss
something a person reading the answers would catch.

## 2026-12-01 — ZUGFeRD BASIC and EXTENDED: say "not checked", not red
Chose: telling the user plainly that NoCap can't check these two profiles yet, over showing them
red as "no official rule set matches", or adding a second validator configuration now
Because: these are allowed formats (docs/PROBLEM.md, L-09), but the XRechnung configuration only has
EN 16931 / XRechnung scenarios. Red would suggest the invoice is wrong when the truth is that our
rule set doesn't cover it. Adding another validator means a new dependency with its own source and
pin, which is a bigger step than v0.1 needs.
Revisit when: a validator for Factur-X/ZUGFeRD BASIC and EXTENDED has been evaluated (source, licence,
pinned version).

## 2026-12-01 — "Not checked" is its own result state
Chose: a fourth outcome, `not_covered` (shown in a neutral colour), for ZUGFeRD BASIC and EXTENDED,
over calling them invalid with a new reason, or leaving the outcome empty
Because: the colour of a result comes from its outcome. "Invalid" would be red, which is exactly
what I decided not to say. An empty outcome already means "not finished yet" in the list of
checks, so it would mean two things. The same profile is read from a bare XML file too, so the same
invoice never gets grey as a PDF and red as XML.
Revisit when: a validator for these profiles is added; then they get a real verdict.

## 2026-12-01 — No error count when nothing was counted
Chose: the list of past checks shows no error number (`error_count: null`) for every file the
validator was never asked about (PDF without invoice XML, ZUGFeRD MINIMUM/BASIC-WL, refused XML, an
unreadable PDF, and the "not checked" BASIC/EXTENDED files), over showing "0 errors" for them
Because: the number means "errors the validator counted". For these files it counted nothing, and a
red row with "0 errors" looks like red for no reason. One rule (no verdict, no count) is also
simpler to explain than a special case for one state. Not built yet.
Revisit when: the history screen is tested with real users and the empty count confuses them.

## 2026-12-02 — A missing buyer address counts as VAT-relevant, because the official table says so
Chose: the validator rules for the buyer's city (BR-DE-8) and post code (BR-DE-9) are marked
`vat_relevant`, over leaving them `unclassified`
Because: I re-read the pinned KoSIT/FeRD mapping table (same SHA-256 as the pinned copy). Page 2
lists the buyer's full address (§ 14 Abs. 4 Nr. 1 UStG, BT-50 to BT-55) on its own row, always
required, the twin of the seller's address row that was already used. A category has to come from
that table, never from a guess. Two new broken invoices (one UBL, one CII) prove the validator
rejects each with exactly that one rule, and the eval grows to 32 cases.
Revisit when: the pinned validator configuration or the table changes.

## 2026-12-02 — A rule the model keeps failing on is asked again on every upload, for now
Chose: failed explanations stay uncached; the limit on repeated requests is decided in Phase 4
together with upload rate limits, over caching "unavailable" for an hour now
Because: nothing calls the API today, and one failed answer already costs at most 6 requests (2
attempts × 3 tries), a ceiling a test enforces. The real limit on cost is how many uploads one
person can make, which is a Phase 4 feature. Caching failures now would add a second cache rule
to explain for a problem that cannot happen yet. docs/SECURITY.md lists it under "not stopped yet".
Revisit when: Phase 4 adds rate limits, or the cost log shows the same rule failing repeatedly.

## 2026-12-02 — The first model run records all 32 eval cases, not a subset
Chose: record every eval case (32) for each model, over keeping the older plan of 22 calls and
picking a subset
Because: the eval grew from 22 to 32 cases as new broken invoices were added. A subset would need
an extra option and its score couldn't be compared with the 32/32 self-check. The cost is known in
advance as an upper bound (at most 0.29 USD on Haiku 5.5, 11.30 USD on Opus 5.5), small next to a
monthly spending cap.
Status 2026-12-06: the eval has 38 cases now (six more rules that broken files hit); the bound is
0.34 USD on Haiku 5.5 and 13.41 USD on Opus 5.5.
Revisit when: the eval grows a lot more, or the spending cap is set lower than the bound.

## 2026-12-02 — The day of a check comes from the EU summer-time rule, not a time zone package
Chose: compute the Berlin date in a few lines from the EU rule (summer time from 01:00 UTC on the
last Sunday of March to the last Sunday of October), over adding the tzdata package
Because: Windows Python has no time zone database, so `zoneinfo("Europe/Berlin")` fails on my
laptop, and a new dependency for one date is more to maintain than the rule itself. A CI test on
Linux compares it with the real time zone database every half hour from 2024 to 2030.
Revisit when: the EU changes the summer-time rule (the test will fail), or the backend needs time
zones for anything more than the date.

## 2026-12-02 — An unfinished model recording lives in a separate .partial file
Chose: write answers to `OUT.json.partial` and rename it to `OUT.json` only when all 32 are in,
over writing `OUT.json` directly with a "complete" flag
Because: the scorer reads every `*.json` in the recordings folder, so a half recording can never
be scored by accident, and the recording format stays the same. A finished recording is never
overwritten.
Revisit when: recordings are stored somewhere other than files.

## 2026-12-02 — Prompt caching is documented as "expected", not "on"
Chose: keep the cache marker on the system prompt and write "expected to cache, not yet seen" in
docs/AI.md, over claiming caching works or padding the prompt to be sure
Because: Anthropic caches only prefixes of at least 512 tokens (Haiku 5.5 and Opus 5.5, prompt
caching docs read on 2026-12-02). Our system prompt is 3,587 bytes, so it is very likely above
that, but tokens can't be counted without an API key. The marker costs little: one cache hit
within 5 minutes pays for 3.6 misses on Haiku 5.5. Padding would cost tokens on every call.
Revisit when: the first real recording shows cache write and read tokens (or shows both at 0).

## 2026-12-02 — The model run has a hard spend stop in the code, and a failed call counts at its worst case
Chose: `record --max-usd N` is required whenever a key is set; before each request it adds that
request's upper bound to what the recording has cost so far and stops if the sum could pass N.
A call that came back without a price (an API error) counts at its full upper bound, over counting
it as free
Because: a spending limit in the Anthropic console only acts after the money is spent; this one
stops before the request is sent. The recording can't see what the SDK's automatic retries cost,
so assuming the worst is the only answer that can't go over. With N at the computed bound
(0.30 USD for Haiku 5.5), the full run always fits, so a stop means something is wrong.
Status 2026-12-06: with 38 eval cases the stop is 0.35 USD; a test checks that it still covers the
whole Haiku 5.5 recording (it caught the old 0.30 no longer did).
Revisit when: production calls (not just the eval) can spend real money, in Phase 4 with rate limits.

## 2026-12-02 — The first real run records Haiku 5.5 only
Chose: docs/FIRST_RUN.md records the cheaper model first; Opus 5.5 waits for its own yes, over
recording both models in one sitting
Because: the Haiku 5.5 run is bounded at 0.29 USD, the Opus 5.5 run at 11.30 USD, which is above
the €10 monthly cap I'm considering. One cheap run answers the open questions first (real cost,
whether caching happens, how the answers score).
Status 2026-12-06: with 38 eval cases the bounds are 0.34 USD (Haiku 5.5) and 13.41 USD (Opus 5.5);
same reasoning.
Revisit when: the Haiku recording is scored and the cap is set.

## 2026-12-03 — Locally, a short named list of tests may skip; in CI none may
Chose: the test runner allows exactly 7 known skips outside CI (by test id and exact reason) and
fails on any other skip, failure or unexpected success; in CI every skip fails, over either
"skips are always fine" or "skips always fail everywhere"
Because: a CI skip would hide a broken setup (the official validator tests would just not run).
But on a laptop without `make`, "always fail" made every run red, so the exit code meant nothing.
Matching the reason text too means a test can't start skipping for a new reason unnoticed.
Revisit when: the laptop gets `make` or a time zone database, or a new platform-only test appears.

## 2026-12-03 — The local test environment uses Python 3.12, the same as CI
Chose: rebuild the laptop's environment on Python 3.12 from the hashed lock, over accepting
"local 3.13, CI 3.12"
Because: the lock file is compiled for 3.12, and a test result is only worth something if it ran
on the version that ships. It is a local change only: no new dependency, about 3 minutes.
Revisit when: the project moves to a newer Python in pyproject, the lock and CI together.

## 2026-12-03 — "Works with the API off" is proved by the real command, not by an in-process fake
Chose: run `python -m nocap.result` as its own process with no key and the real validator in
Docker, and compare its output with the in-process result built from the stored validator report,
over another in-process test with injected fakes
Because: the in-process tests already showed the logic; what they couldn't show is that the
command a user types starts, finds no key, says so once and still prints a complete result. Comparing
with the stored report also catches stored reports drifting from what the live validator says.
It costs about 15 s per CI run.
Revisit when: there is an HTTP API (Phase 4); then the same proof runs through the endpoint.

## 2026-12-03 — A known vulnerability in a locked package fails CI, even on a commit that changed nothing
Chose: a CI `audit` job that runs pip-audit on both lock files with `--require-hashes --disable-pip`
and fails on any published advisory; pip-audit itself is a hashed dev dependency in the existing dev
lock. Ignoring an advisory needs its id and a written reason in the workflow, and a test enforces
that; over a separate lock just for the audit tool, or a job that only warns
Because: a warning nobody has to act on gets ignored. One lock means pip-audit's own 26 packages are
audited too, at the cost of a bigger dev environment (30 to 56 packages; the runtime lock is unchanged).
First run: 0 known vulnerabilities. To be sure the job can actually go red, it was run once against
an old `requests` (2.25.0): 4 advisories, exit 1. It does not check our own code, the
validator's Java/Docker image or the frontend's npm packages.
Revisit when: the frontend has a lock file (then `npm audit` or similar joins), or a scheduled run
is added so a new advisory shows without a push.

## 2026-12-03 — Test coverage is a floor, not a target
Chose: coverage.py around the CI test run with branch coverage, only `backend/nocap` counted, and
`fail_under` set to the measured total rounded down (95.8 % measured, floor 95); over no number, or
a target like 100 % that people write tests just to reach
Because: the number should only stop coverage from quietly falling. Nobody writes a test to raise it.
The number has a known blind spot, written next to the setting: code that tests start as a separate
`python -m nocap...` process runs but is not counted, so `demo.py` (73 %) and `cost_report.py` (86 %)
read lower than they are tested. `fields.py` (93 %) is a real gap.
Revisit when: real tests raise the total by a whole percent (then raise the floor by hand).

## 2026-12-03 — Dependabot updates the GitHub Actions only, not the Python packages
Chose: one grouped Dependabot pull request a week for the SHA-pinned GitHub Actions; Python packages
stay updated by hand with `make lock`
Because: Dependabot's pip updater only re-runs pip-compile for a `requirements.in` -> `.txt` layout.
Ours compiles `pyproject.toml` into hashed `*.lock` files, so it would bump `pyproject.toml` and leave
the locks stale. Vulnerable packages are still caught by the `audit` job. Dependabot's commits are
written by its bot account, so its pull requests get squash-merged to keep one author.
Revisit when: Dependabot supports our lock layout, or we move to `requirements.in`.

## 2026-12-03 — Secret scan with the pinned gitleaks binary over the whole history
Chose: a CI `secrets` job that downloads gitleaks 8.30.1 from its release page, checks its SHA-256
before unpacking, and scans every commit (`fetch-depth: 0`) with redacted output; over the
gitleaks GitHub Action, or scanning only the newest commit
Because: a key that was committed and deleted later is still in the history and still public. The
action wraps the same binary but needs a licence key for organisation-owned repositories; a pinned
binary with a checksum can't change under us. First scan: 0 findings in 107 commits (the other 85
are merges, which carry no diff of their own; written in SECURITY.md).
Revisit when: a finding shows up (then the key gets revoked first; rewriting history is a separate
decision).

## 2026-12-03 — The dependency audit also runs weekly on main without a push
Chose: a Monday cron plus a manual "Run workflow" button; on the schedule only the `audit` job runs
Because: the code doesn't change but the advisory database does, so a new vulnerability in an
unchanged lock should show within a week, not on the next push. While adding it I found that the
concurrency group (one per branch, cancel in progress) would have let a push to main cancel the
weekly run, so the group now includes the event type. GitHub pauses schedules in public repos after
60 days without activity; SECURITY.md says so.
Revisit when: the project deploys (then the same schedule can check the running image).

## 2026-12-03 — Strict type checks on every Python file except the tests
Chose: mypy `strict` over the app, the validator helper scripts and the data scripts, with a test
that fails if strict is turned off, a committed `.py` file is left out, or a `type: ignore` has no
error code and reason; over strict on the app only, or including `tests/` now
Because: strict was already on for the app, but two data scripts had slipped past it (13 errors,
all from JSON read as plain dicts). Including `tests/` would be about 190 fixes, which is its own
piece of work, not a side effect. The three remaining ignores are on `sys.stdout.reconfigure`,
which the type stubs don't know about.
Revisit when: `tests/` is typed step by step (planned).

## 2026-12-03 — Coverage floor raised to 96 %, and 8 known local skips
Chose: raise the floor from 95 to 96 after a real test (unreadable yes/no fields) moved the total
to 96.2 %; allow one more named local skip (a Makefile test needs `make`, which Windows lacks)
Because: the rule from the coverage decision holds: the floor follows the measured total rounded
down, raised by hand when real tests move it, never chased. The skip list is still exact (test id
plus reason) and CI still allows none.
Revisit when: the next real tests cross 97 %.

## 2026-12-03 — Lock files are updated only when you name what to update
Chose: `make lock UPGRADE=all` or `make lock UPGRADE="pkg ..."`, with plain `make lock` keeping
every pin, and version moves committed separately as `build(deps): ...`
Because: that's how pip-compile already behaves; the fix was making it explicit instead of
pretending `make lock` updates. Naming the packages keeps each diff small enough to read: every
moved version should be one you meant to move.
Revisit when: we change the lock tool.

## 2026-12-03 — Scan the validator image in CI, report only, with a slightly older Trivy
Chose: a CI job that runs Trivy 0.76.2 (pinned by version and SHA-256) on the validator image for
every pull request and prints the findings, without failing; over running it on my laptop, or a gate
from day one
Because: in CI anyone can see and re-run the scan, and nothing gets downloaded and run on my
machine. A gate without numbers would be a guess: the first scan found 212 findings, almost all
medium and in the base image's OS packages, so a "fail on anything" gate would just be red. 0.76.2
instead of the two-day-old 0.77.0, because Trivy's own release pipeline was compromised once; a
release that has been out a few weeks has had time to be looked at.
Revisit when: the gate is decided from these numbers (planned next), or Trivy is updated.

## 2026-12-03 — The image scan fails CI only on critical or high findings that have a fix
Chose: CI fails on a CRITICAL or HIGH vulnerability in the validator image for which a fixed version
exists; everything else is printed but doesn't fail; over "fail on anything" or "critical only"
Because: a red CI that nobody can turn green teaches everyone to ignore it. A finding without a fix can
only be solved by changing the base image, so it's listed, not blocking. HIGH is included because it is
0 today, so it costs nothing, and a HIGH with a ready fix is something I can act on (move the base image).
Ignoring one needs its id, a reason and an expiry date, the same rule as for Python packages. The scan
also runs every Monday, because new advisories appear for an image that hasn't changed, and Dependabot
proposes newer base image digests weekly (same tag, same Java 17).
Revisit when: the gate has run for a month, or the base image moves to another Java version.

## 2026-12-03 — Check many files in one validator start, but only in the tests
Chose: a second function that validates a list of files in one container, used by the three slowest
tests; over keeping one container per file everywhere
Because: the slowest test started the validator 26 times, once per broken invoice, and spent 169 s
locally and 206 s in CI, about 40 % of all test time. One container with all 26 files took 7 s; the
time is Java starting and loading the rules, not checking. The app still checks one upload with one
start. Both functions build the same docker command from one place, and a test checks they give the
same result for every broken file.
Revisit when: the app ever checks several files at once (then it could use the same function).

## 2026-12-03 — The batch-vs-single comparison ignores only the container file name
Chose: when comparing the batched validator run with the one-file run, replace the container input path
(`/in/<name>.xml`) with a placeholder in XML parse error messages only, and assert how many messages that
touched; over changing the validator call so the names match, or dropping the batching
Because: the only difference across 26 broken invoices is the file name the validator prints about its own
container folder; verdicts, rule ids and every other message are identical. Making the names match isn't
possible with one output folder. The count makes sure the placeholder can't hide any new difference, and
the app keeps checking each upload alone, so users never see the batched message.
Revisit when: a validator update changes its messages, or the count stops matching.

## 2026-12-03 — One docker command for the validator, with one deliberate exception
Chose: every test that runs the validator goes through the app's own function (`nocap/kosit.py`), and a
test fails if any other Python file builds a `docker run` command; the one exception is the command-line
check from the first week, which keeps its own raw command and checks the process exit code; over moving
everything, or leaving the four copies as they were
Because: four copies of the same docker flags can drift apart without anyone noticing. The command-line
check is the proof that "one official file validates from the command line", so it should stay exactly
that. The test for the 86 official samples only needs "every report says accept", which the report says
more precisely than one exit code for the whole batch (a failure can name the file). Status: done on
3 Dec. Three copies are moved, the command-line check is the only exception left, and a separate test
checks that the command-line scripts (Makefile, validate.ps1) carry the same hardening flags as the
app's command.
Revisit when: the command-line check is no longer needed, or the validator gets a different entry point.

## 2026-12-03 — With the API off, show a written explanation only if I have checked it
Chose: when there is no API key (or the model fails), NoCap may show one of the eval's written reference
explanations, but only for an input that matches the reference exactly (rule, rule text, category,
message), only after the same safety checks a model answer gets, and only if I have ticked that reference
in the review sheet; the result says where the text came from (`source: model` or `reference`), and with a
key the model still answers first; over a new "written" status, using the references before the model
to save cost, or leaving the validator's raw message as the only API-off answer
Because: the app has to be useful without the API, and 28 of the 32 references are rule explanations that
would fit any invoice with that error. But none of them is checked yet, so the gate is in the code, not a
promise: until I tick one, nothing changes for a user. Using references first would mean the eval measures
answers users never get. And the 28 must not become a "28 of 32" score, because they are the answer key.
Status: decided, not built. Today 0 of 32 are ticked.
Revisit when: the references are checked, or real usage shows which errors people actually hit.

## 2026-12-03 — On Windows, run the validator script with a per-process execution policy
Chose: the docs show `powershell -ExecutionPolicy Bypass -File .\validator\validate.ps1 -File <invoice>`;
over telling people to change their execution policy permanently, or printing the raw docker commands
again
Because: Windows blocks every script by default, so the documented command failed for a stranger. The
flag only applies to that one PowerShell process and changes no setting on the machine. A permanent
policy change is too much to ask for one command, and a second copy of the docker flags is what the
flag check from today exists to prevent. Checked: with the default policy the script is refused, with
the flag it runs.
Status: decided, docs change next.
Revisit when: the validator runs behind the web app and nobody needs the script.

## 2026-12-04 — Broken ZUGFeRD test files are PDFs I build myself, not edited official samples
Chose: a one-page PDF generated by the repo's own script (pypdf), with a broken copy of the KoSIT test
invoice 01.01a (Apache-2.0) attached as `factur-x.xml`, committed with its provenance; over editing an
official FeRD sample, generating from the downloaded FeRD sample at test time, or adding the ZUGFeRD
community corpus as a new download
Because: the FeRD samples are published without a licence, so this public repo only fetches them by hash
and never commits them. A FeRD PDF with its XML swapped is still FeRD's file. NoCap never reads the
picture or checks PDF/A; it takes the embedded XML and hands it to the validator, so a simple PDF tests
exactly the path NoCap owns. Honest limit, written next to the files: it is not PDF/A-3 and shows no
invoice.
Status: built 2026-12-06, with one change: the PDF is written by hand with the standard library instead
of pypdf, so its bytes cannot drift when pypdf is updated, and NoCap's pypdf reader is tested on a file
pypdf did not write.
Revisit when: a ZUGFeRD sample with a clear open licence exists, or NoCap starts checking PDF/A itself.

## 2026-12-06 — Schema errors get a fixed written text with only the element name filled in
Chose: for the four schema and XML error codes the test files produce (an unexpected or missing element,
a value of the wrong type, XML that is not well-formed), one hand-written German and English text per
code. The only thing filled in is an element or type name taken from the validator's message after
masking, and only if it is a name from the pinned XRechnung schemas. "Not well-formed" gets a text only
for the XML parser's own error code. Each text needs my tick in the review sheet, like the other written
explanations, and passes the same guard on every use. Over: showing the raw parser message, or
translating element names into business terms.
Because: with the API off, these errors today show nothing but a raw parser message, the worst screen in
the app. A text that copies a name from the validator cannot be wrong about the invoice; a German label
for each element would need a new hand-checked mapping that doesn't exist. Shown as a written
explanation (`source: reference`): the words are written and checked by a person, only the name comes
from the validator.
Status 2026-12-06: built. The four texts are unticked boxes at the end of the review sheet, so until I
tick them users still see the validator's message. Two more schema codes now have test files (next
entry) and no text yet.
Revisit when: real files show schema codes the four texts don't cover, or a checked element-to-term
mapping exists.

## 2026-12-06 — New schema test files target codes the pinned schemas can actually produce
Chose: broken files for a required element missing at the end of a group (`cvc-complex-type.2.4.b`) and
a required attribute missing (`cvc-complex-type.4`), over the codes I had planned, a value outside a
list (`cvc-enumeration-valid`) or a pattern (`cvc-pattern-valid`)
Because: the UBL 2.1 and CII D16B schemas in the pinned XRechnung configuration contain no
`xsd:enumeration` and no `xsd:pattern` at all, so those two codes can't happen with this validator. A
wrong code passes the schema and is caught by a business rule (BR-CL-…) instead. Checked on the same
configuration zip the validator uses, then confirmed by running the real validator on each file.
Revisit when: the pinned configuration or its schemas change.

## 2026-12-07 — The reverse-charge test file may fail two rules
Chose: a broken file made from the official reverse-charge (AE) sample with one edit, the buyer's VAT id
removed, and both rules the validator reports (BR-AE-02 and BR-AE-04) pinned, over building a
reverse-charge invoice from the standard sample, or having no such file
Because: both rules fail for the same missing value; the second one only appears because the sample also
has a charge at document level. Turning the standard sample into reverse charge needs about ten edits of
tax data I would have to defend, and leaving reverse charge untested skips a case freelancers with EU
clients meet. "Exactly one rule per file" was a stand-in for "one known cause"; one edit with every rule
taken from a real validator run keeps that.
Revisit when: an official sample with reverse charge and no document-level charge appears.

## 2026-12-07 — Written explanations still need the exact same input, even if only letter case differs
Chose: leaving the CII VAT-exempt file without a written explanation, because the validator words the
rule "VAT Breakdown" in CII and "VAT breakdown" in UBL, over adding a second case for the CII wording or
matching rule texts without letter case
Because: "a hand-checked text is shown only for exactly the input it was checked for" is a rule I can
state and defend in one sentence. Loosening it for every rule to fix one would make it weaker
everywhere; a second case needs a new naming scheme and one more text to check by hand. With the
model on, the file is explained like any other; with it off, the user sees the validator's message.
A test pins that only the letter case differs, so a real change in the wording would show up.
Revisit when: more UBL/CII rule pairs turn out worded differently, or real users upload this case.

## 2026-12-07 — The validator keeps running one container per file, not as a server
Chose: keeping one short-lived validator container per upload (about 6.4 s per file), over the
validator's built-in server mode (0.04 s per file once started)
Because: the server mode gave different results on 5 of 38 broken files: schema errors pointed 3 lines
too early, and XML errors named a counter that changes with every request instead of the file. The line
number is shown to users, so that would be wrong output. The server also needs a network, sees every
user's invoice in one long-lived process instead of a throwaway container, and holds about 1 GB of
memory all the time, which costs money once it runs on AWS. Six seconds fits a background job behind
a progress screen.
Revisit when: real queue times on the live system say the wait is a problem. Then it needs the line
numbers fixed or left out for schema errors, the file name masked, and the same equality test run
against the server.

## 2026-12-07 — A test file for intra-community supply (K), even though it is 6 edits from the sample
Chose: building the K test file from the standard official sample with 6 edits (customer country and
VAT id, a delivery address, VAT category K at rate 0 with its exemption code, totals), then leaving out
the customer's VAT id, over having no K file at all
Because: selling goods to a business in another EU country is everyday for German small businesses,
and a forgotten customer VAT id is the mistake the rule BR-IC-02 catches; no test file covered any K
rule. Every other test file is one edit away from an official sample, but no official XRechnung sample
uses K. Each of the 6 edits is needed: leaving one out made the validator reject the "valid" copy for a
different reason. The valid copy is to be built and checked by a test instead of being committed, so
the folder keeps holding only broken files and the claim "valid until the VAT id is removed" runs in CI.
Revisit when: an official XRechnung sample with VAT category K appears; then rebuild from it with one edit.

## 2026-12-07 — The zero-rated (Z) test file has a wrong line rate, not a wrong exemption reason
Chose: giving the zero-rated line of the official Z sample the 19 % rate of its other lines (BR-Z-05),
over adding an exemption reason to the Z part of the VAT breakdown (BR-Z-10)
Because: both edits break exactly one rule, but an exemption reason where none belongs is already
covered by the standard-rate test file, so it would test the same kind of mistake twice. A rate typed
into the wrong line is a different, believable slip (a copied line or a template default). Only the
line rate changes, so the breakdown and totals still add up and the validator reports BR-Z-05 alone.
Revisit when: real uploads show which Z mistakes actually happen.

## 2026-12-07 — The decimals test file rounds a calculated line amount, not a copied price
Chose: a line net amount that is quantity x price without rounding (328 kWh x 0.0405 EUR = 13.284 on
the gas line of an official electricity and gas invoice), over a price with 3 decimals copied into a quantity-1 line
Because: a calculated amount is where a real tool forgets to round; a copied price is not a
calculation. The file fails two rules for one mistake (BR-DEC-23 and the UBL syntax rule UBL-DT-01),
and I kept both instead of hunting for an edit with one rule, because that is what the validator says
about this mistake. The CII version fails BR-DEC-23 only, since CII has no syntax rule about
decimals; its README row says why.
Revisit when: real uploads show which amounts arrive unrounded.

## 2026-12-07 — No test file for the IGIC and IPSI rules (BR-AF, BR-AG)
Chose: leaving the two families without a test file and saying so in EVAL.md, over building a
synthetic file for them
Because: their rule texts are only about the VAT categories IGIC and IPSI (codes L and M), no
official sample in the repo uses either code, so no file can be one edit away from an official one.
A file built from several edits, like the K file, is only worth it for a mistake a German receiver
can plausibly get. A test checks every XML file in the repo for L and M.
Revisit when: an official sample with L or M appears, or a real upload hits one of these rules.

## 2026-12-07 — No test file for export outside the EU (BR-G)
Chose: a line in EVAL.md saying why BR-G has no test file, over a synthetic export invoice
Because: a measured four-edit copy of an official sample would work technically (the validator
accepts it, then one mistake gives exactly one BR-G error). But the file would need a sentence on
why a German small business receives an export invoice, and neither my sources in PROBLEM.md nor the
rule texts say that. Writing it myself would be tax wording I can't source. The mistake it would
test, a VAT category without its required data, is already covered by five other categories.
Revisit when: I have a sourced fact that German receivers get such invoices, or a real upload hits BR-G.

## 2026-12-08 — The full batch check stays in CI, only my local run is trimmed
Chose: CI compares every broken file on every push; a local run compares a named set of 7 files,
over comparing every file only in the weekly scheduled run
Because: CI is the gate every merge passes. The weekly run is not a gate, and GitHub has started it
hours late once and skipped it once, so a new broken file could go a week unchecked. The cost that
hurt was the ~10 minutes on my laptop, not the ~5 minutes in CI.
Revisit when: CI time becomes the bottleneck.

## 2026-12-08 — A test file for the XRechnung Extension rules, none for CVD
Chose: one broken file for BR-DEX (official extension sample 04.02a, one sub invoice line without
its VAT category, the validator rejects it with BR-DEX-03 only), and a written "no file" line for
BR-DE-CVD
Because: BR-DEX only applies to XRechnung Extension invoices, which are already in the repo as
official samples, and one deletion gives one rule. For CVD, every correct invoice already breaks
the general rule BR-CL-13 (the code list it checks has no "CVD"), and the validator's CVD scenario
accepts it anyway. So every broken CVD copy also reports BR-CL-13, a rule the sender can't fix, and
the eval would have to explain it.
Revisit when: the way tolerated rules are shown in a rejected result changes.

## 2026-12-08 — "Tolerated" is decided per rule, from the validator's own configuration
Chose: an error is marked tolerated when the matched validator scenario lowers its rule
(`customLevel` in the pinned scenarios.xml), over "every error in an accepted report" (before) and
over a list of rules taken from the official samples
Because: the validator's report says "error" even for a rule it tolerates, so the old rule lost the
mark as soon as anything else in the same invoice was wrong. The sample list would not know the
kind of invoice: it would also have tolerated BR-CO-16 on a normal XRechnung, where only the
Extension scenario lowers it. Reading the validator's own config keeps it the only source of truth,
and it never changes accept or reject.
Revisit when: the pinned validator configuration is updated (the test that compares the list to the
image fails first).

## 2026-12-09 — The API's worker asks KoSIT through a runner that starts the command line per file
Chose: a small service in the validator image, the KoSIT runner, that starts the same KoSIT command
line for every file it receives over HTTP (6.14 s per file, median), over KoSIT's own server mode
(0.04 s per file) and over giving the worker the Docker socket to keep one container per file
(6.81 s)
Because: the worker runs in a container, and the Docker socket would give it root on the host.
KoSIT's server mode was measured on 2026-12-07 and not chosen: schema errors pointed to the wrong
line, which users see, and the not-well-formed file's error named a request counter
(PERFORMANCE.md). The runner runs the exact command of the one-off container on the same paths, so
its reports are the same apart from the time of the check: byte for byte on 5 files in
tests/test_kosit_runner.py, and the same on all 142 XML files of data/broken and
data/samples/xrechnung (measured 2026-12-10, PERFORMANCE.md, "The API's way").
What we lose or risk: the speed of the server mode: a check still takes about 6 s, and the runner
saves only the container start (0.7 s). It needs a network to be asked at all, where the one-off
container runs with `--network none`: it must only sit on an internal network without internet
access. One long-lived process, our own small Java service, receives every user's invoice; KoSIT
itself still starts fresh for every file, and the file lies only on a tmpfs that only the runner's
user can read, emptied before and after every check. One check at a time per runner, so uploads
that arrive together wait for each other; more speed needs more runners, each up to 870 MiB while
checking (29 MiB to 171 MiB idle). And one more build-only base image to keep pinned
(eclipse-temurin:17-jdk), plus the only Java code in the repo.
Revisit when: real queue times on the live system say about 6 s per check is a problem. Then
KoSIT's server mode, with the schema-error lines fixed or left out and the file name masked, has to
pass the same comparison (tests/test_kosit_runner.py). Also when the worker runs where it can start
one container per check itself (for example one AWS task per check).

## 2026-12-10 — The checks table in PostgreSQL is the job queue
Chose: an upload writes a row with status "queued"; one worker process takes the oldest such row,
over FastAPI's BackgroundTasks and over a Redis-based queue
Because: the status the user polls has to be in the database anyway, so a second system would only
copy it. BackgroundTasks lives in the API process: a restart or crash loses the work. Redis is one
more service to run, secure and pay for, to move a few checks a minute. The worker claims a row by
changing its status only if it is still "queued", which behaves the same on PostgreSQL and on the
SQLite the quick tests use; a claim older than ten minutes is queued again once, then marked failed.
Revisit when: one worker cannot keep up (queue times on the live system), or work appears that is
not a check.

## 2026-12-10 — Quick tests use SQLite, one slow test uses a real PostgreSQL
Chose: the API and worker tests run on SQLite through the same models and migrations, and one slow
test runs the same flow against the pinned PostgreSQL image, over PostgreSQL for every test
Because: the quick run has to stay under 3 minutes and must work without Docker. The queries are
simple enough to behave the same; the slow test is there to catch where they do not.
Revisit when: a query needs something only PostgreSQL has.

## 2026-12-10 — The upload rate limit lives in the API's memory
Chose: 10 uploads per minute per client address and per session, configurable, counted in memory,
over a shared store
Because: there is one API process; a store for counters would be a new service for no effect yet.
What we lose: a restart forgets the counts, and a second API process would each allow the full limit.
Revisit when: more than one API process runs (Phase E).

## 2026-12-10 — The PDF export is a summary with KoSIT's reports attached
Chose: a text summary written with pypdf, which NoCap already uses, with KoSIT's XML and HTML reports
attached inside the PDF, over adding a PDF layout library that would draw the whole HTML report
Because: the evidence is KoSIT's own files, byte for byte; the summary only says what they say. No
new dependency.
What we lose: the page uses only the standard fonts, so letters outside Western European alphabets
are shown without their accent or as "?" (the attached reports keep them).
Revisit when: accountants ask for the report to be readable without opening attachments.

## 2026-12-10 — The CSV has one row per finding, and one row for a check without findings
Chose: the contract's columns; a check with no findings still gets one row with the check's data and
empty finding columns, over a header-only file. Semicolon-separated UTF-8 with a byte order mark, so
German Excel opens it in columns and shows umlauts, over comma-separated.
Because: the accountant should see that the file was checked, not an empty sheet. Text cells that
start like a spreadsheet formula get a leading apostrophe, so a file or seller name cannot run one.
What we lose: tools that expect commas need to be told the separator is ";".
Revisit when: an accountant's software needs another layout.

## 2026-12-10 — The explanation cache stays a SQLite file, in a volume of the worker
Chose: keep the cache as it is and give the worker a volume for it, over a Postgres table
Because: there is one worker, the file already works and is tested, and the cache holds nothing
about a user or an invoice, so it needs no part in the 24-hour deletion.
What we lose: a second worker on another machine would pay for explanations the first already has.
Revisit when: more than one worker runs, or in Phase E if the host has no lasting disk.

## 2026-12-10 — Upgrade glibc inside the validator image while the base image lags
Chose: one `apt-get install --only-upgrade` step for the four glibc packages in the runtime stage,
over ignoring CVE-2026-136270 until a date, or waiting with a red CI
Because: the scan on pull request #125 found a HIGH finding with a fix (glibc 2.43-2ubuntu2.8), and
the newest `eclipse-temurin:17-jre` published that day still had 2.43-2ubuntu2.7, so moving the base
image could not fix it. Upgrading removes the finding instead of hiding it. The cost: this step takes
whatever Ubuntu serves on the day of the build, so the image is no longer fixed by its digests alone.
KoSIT, its rules and Java stay pinned as before.
Revisit when: Dependabot brings a base image with glibc 2.43-2ubuntu2.8 or later. Then remove the step.

## 2026-12-10 — The web app asks the API through its own address
Chose: the web server passes `/v1/*` on to the API, over the browser calling the API on a second port
Because: one address for the browser means no cross-origin setup, the session cookie stays first-party,
and a phone on the Wi-Fi needs one port opened. The API address is fixed when the web image is built.
What we lose: every upload passes through the web server, and the API sees the web server as the
sender (see the next entry).
Revisit when: Phase E puts a load balancer in front; it can send `/v1` straight to the API.

## 2026-12-10 — Behind the web server all visitors share one upload limit, for now
Chose: leave the limit as it is, over making the API trust the `X-Forwarded-For` header
Because: tested with a stand-in server in the API's place: without such a header from the browser the
web server adds none, and a header the browser sends passes through unchanged. Trusting it would let
anyone pick a new "address" for every upload. The limit per browser session still applies.
What we lose: one busy visitor can use up the per-address limit (10 a minute) for everyone who uses
the same web server.
Revisit when: Phase E. A load balancer that sends `/v1` to the API writes the true address, and
`FORWARDED_ALLOW_IPS` tells the API's server to believe that balancer only.

## 2026-12-10 — The language is a cookie, not part of the address
Chose: `nocap_lang`, set only when someone switches, over `/de/...` and `/en/...` addresses
Because: German is the default, a check page's address stays the same in both languages, and a result
is private, so there is nothing for a search engine to index twice.
What we lose: a link cannot say which language it is in.
Revisit when: public pages should be found by search in both languages.

## 2026-12-10 — An accepted invoice with notes is shown green
Chose: green for `valid` and `valid_with_notes`, with the notes listed below, over the yellow that
the API contract's description of `valid_with_notes` mentions
Because: the colour of the headline says what KoSIT decided, and KoSIT accepted the file. The Phase D
brief names three colours: green, red, neutral.
What we lose: a tolerated error does not catch the eye before the list.
Revisit when: users miss notes they should have acted on.

## 2026-12-10 — The result page, as agreed before building it
Chose: light background and one deep blue (`#1E4E8C`) instead of the earlier indigo; the device's own
font instead of a downloaded one; the plain explanation first with rule ID, KoSIT message and location
folded under "Details"; errors with no known owner in a group of their own, over guessing an owner.
Because: calm and readable; nothing is loaded from a third party; a business owner reads the sentence,
an accountant opens the details.
What we lose: without a model key and without checked reference texts, most errors show KoSIT's
message under "Not assigned yet".
Revisit when: the reference texts are checked (docs/EVAL_REVIEW.md) or a model is switched on.

## 2026-12-10 — After a failed explanation, wait 24 hours before asking again
Chose: when the model fails to explain a rule, do not ask about that rule again for 24 hours, over
asking on every upload. The 10 EUR monthly cap stays the outer limit.
Because: a rule the model cannot explain would otherwise be paid for on every file that breaks it.
What we lose: after a short outage of the service, a rule stays unexplained for up to a day.
Revisit when: a real month of explanations shows how often a rule fails. Built 29 Dec (Phase F):
the pause is keyed like the explanation cache, so a new prompt or model version asks again.

## 2026-12-27 — The live site stays behind a login until the legal pages are done
Chose: a Caddy preview login on every page and every `/v1` call (`NOCAP_SITE_MODE=preview`), with the
secret check refusing `public` while the privacy or imprint page still has a TODO, over an unlisted
but open address
Because: Sreya asked that the site stay non-public until those pages are done, and an unlisted address
can still be found and used. A check in code cannot be forgotten on launch day.
What we lose: the phone test needs the login once; the smoke test needs it too (`NOCAP_SMOKE_AUTH`).
Revisit when: the pages are done and reviewed.

## 2026-12-27 — Backups are signed with curl, not the AWS command-line tool
Chose: `curl --aws-sigv4` for the four S3 calls the backup needs, over installing the AWS CLI on the
server or an S3 container image
Because: Ubuntu 24.04's curl already signs AWS requests, so the server gets no new dependency; a fake
bucket in the tests checks the real signature, so the scripts are tested without a real bucket.
What we lose: the scripts speak only the four calls they use; anything else needs the console.
Revisit when: backups need more than put, list, get and delete.

## 2026-12-27 — One backup at a time, kept 23 hours, and a 1-day lifecycle rule
Chose: delete backups older than 23 hours after each daily upload, plus a bucket rule that expires
them after 1 day, over keeping a week of backups
Because: decision 3 of the Phase E brief: deleted invoices must be gone from backups within 48 hours.
The lifecycle rule still deletes them if the server stops.
What we lose: a mistake noticed after a day cannot be undone from a backup.
Revisit when: the privacy promise changes.

## 2026-12-27 — Rollback by commit, on the same server
Chose: images tagged with the commit in GHCR; `deploy.sh` keeps the live commit in `.deployed` and starts
it again if the new one fails any health check or the smoke test, over a second server or blue/green
Because: one 4 GB server has room for one copy of the stack; a failed deploy costs a minute or two of
downtime, and a person uploading then sees an error and tries again.
What we lose: no deploy without a short gap; a migration that is not backward compatible can make the
old commit fail too (then restore the backup).
Revisit when: real users arrive, or a deploy gap is noticed.

## 2026-12-29 — The monthly Claude cap counts the worst case before each request
Chose: before each request the worker books that request's upper bound (all tokens at the dearest
price, full output, every retry) in one database row per month, and replaces it with the real cost
when the answer arrives; no room means nothing is sent. Over counting only what has been spent.
Because: several workers share one cap, and a cap that only counts after the fact can be passed by
every request in flight at once. Booking the bound first makes 10 EUR a hard limit.
What we lose: near the end of the budget a request is refused that would have fitted, because its
bound is far above its real cost (Haiku 5.5: 0.87 USD of bounds for 98 requests, computed offline
by `nocap.spend.request_cost_bound`; the real cost is not known yet).
Revisit when: real costs are logged and the bound turns out to waste much of the month's room.

## 2026-12-29 — The cap is in EUR, with an exchange rate set by hand
Chose: `NOCAP_CLAUDE_CAP_EUR` (default 10) times `NOCAP_USD_PER_EUR`, which has no default; a key
without it stops the worker from starting. Over a rate fetched online or one written into the code.
Because: Anthropic bills in USD, the budget was decided in EUR, and an invented or stale rate would
make the cap a guess. Fetching a rate adds a network dependency to a safety limit.
What we lose: the rate must be updated by hand.
Revisit when: the rate moves by more than a few percent.

## 2026-12-29 — The open-weight model in the comparison runs on the laptop
Chose: the third model is any open-weight model behind an OpenAI-compatible endpoint, run locally
(e.g. Ollama), reached with the standard library. Over a hosted open-weight API.
Because: a hosted one needs a sign-up and sends the rule texts to another company; locally it costs
nothing and nothing leaves the machine.
What we lose: laptop speed says nothing about server latency; its p50/p95 are not comparable with
Claude's.
Revisit when: an open-weight model scores close enough to be a production option.

## 29 Dec 2026: Phase H decisions made while Sreya was away (to confirm or undo)

- **Labels from the source, not the rules.** A file's class comes from where it was published
  (folder, file name, broken-file recipe), so the rules are measured, not used as the answer key.
- **Split by template.** Whole origin groups go to test (hash of the group name), so a UBL/CII twin
  or a broken copy of a test file is never in training. Not stratified: three tiny classes got no
  test file.
- **"PDF invoice without XML" is made by stripping the XML from FeRD PDFs.** No public example of
  the class exists. Documented as a weakness in ml/DATASHEET.md.
- **ML runs in its own environment** (`ml/.venv`, `ml/requirements.txt`): torch is not added to the
  backend or its images. Packages: torch (CPU), transformers (to load MiniLM), scikit-learn,
  mlflow-skinny, numpy. You named PyTorch, MiniLM, scikit-learn and MLflow; transformers and numpy
  are what those need.
- **Not served in the worker.** The brief says to switch the model on only if it beats the rules on
  held-out files. It does not (docs/EVAL.md section 4), so no flag and no torch in the worker.

