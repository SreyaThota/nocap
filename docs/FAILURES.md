# Failures

What broke, the real error message, what we tried, what finally worked, and the date.

<!-- ## YYYY-MM-DD — What broke
Error:
Tried:
Fixed by: -->

## 2026-11-27 — Windows PowerShell treated Docker's progress output as an error
Error: `docker : #0 building with "desktop-linux" instance using docker driver ... NativeCommandError`
Tried: `$ErrorActionPreference = "Stop"` at the top of the script. Docker writes build progress to stderr, and PowerShell 5.1 turns that into a terminating error.
Fixed by: dropping the global setting and checking `$LASTEXITCODE` after each docker call.

## 2026-11-27 — `$PSScriptRoot` was empty in a parameter default
Error: `Cannot bind argument to parameter 'Path' because it is an empty string.`
Tried: `[string]$Out = (Join-Path $PSScriptRoot "out")` in `param()`.
Fixed by: resolving the default inside the script body; in Windows PowerShell 5.1, `$PSScriptRoot` is not set yet while `param()` defaults are evaluated.

## 2026-11-27 — The non-root container user could not read the validator jar
Error: `Error: Unable to access jarfile /opt/kosit/validator.jar`
Tried: running as a non-root user right after `ADD <url>`.
Fixed by: `chmod -R a+rX` in the fetch stage, because `ADD` from a URL writes files as root with mode 600.

## 2026-11-27 — A console-colour library needs to execute code from /tmp
Error: `java.lang.UnsatisfiedLinkError: /tmp/jansi-2.4.3-...-libjansi.so: failed to map segment from shared object`
Tried: mounting /tmp as noexec for safety; the `jansi.mode` and passthrough flags did not help.
Fixed by: a separate 4 MB exec tmpfs at /jansi with `-Djansi.tmpdir=/jansi`, so /tmp stays noexec.

## 2026-11-27 — A non-invoice and a broken file were not "rejected" in the same way
Error: for a truncated file the only message is `generic-error ... SXXP0003 ... XML document structures must start and end within the same entity.`, and the CLI counts it as a processing error; a well-formed non-invoice XML is rejected with `noScenarioMatched` and zero messages.
Tried: expecting every rejected file to come with at least one rule id.
Fixed by: pinning both cases as test files; the validation service must handle "rejected with no rule" as "not an e-invoice we can read".

## 2026-11-27 — The validator wrote no report on Linux, and said nothing about it
Error: `AssertionError: no report written.` in CI, while KoSIT itself printed `Acceptable: 1 Rejected: 0 ... Validation successful!` with empty stderr.
Tried: the same tests on Windows, where they passed, because Docker Desktop ignores bind-mount permissions.
Fixed by: making the private temp output folder writable for the container's own non-root user (uid 10001). The first CI run caught a bug that my laptop never could, and the same mount pattern in the validation service now has to be fixed before it can be merged.

## 2026-11-27 — Strict type checking rejected code whose tests all passed
Error: `nocap/kosit.py:105: error: Incompatible return value type (got "str", expected "Literal['format_error', …] | None")`, and the same for the severity mapping.
Tried: nothing before; this was the first mypy --strict run on code that had passing tests.
Fixed by: rewriting both mappings as explicit branches that return only the allowed values. The behaviour did not change; the point is that the type checker can now prove the result type is one of the values the API contract allows.

## 2026-11-27 — One unquoted colon broke the whole API spec
Error: `yaml.scanner.ScannerError: mapping values are not allowed here … line 742` in the OpenAPI file.
Tried: reading the file as YAML the way any tool would, in the first test run.
Fixed by: quoting the description that contained "KoSIT step: xml = …". The test that loads the spec and checks every example against it caught it before anything was built on it.

## 2026-11-28 — A new test never ran, and the suite was green
Error: none. The test was appended after `if __name__ == "__main__":` in the test file, so it sat
inside that block and the test runner never collected it.
Tried: nothing; the full suite passed and said nothing.
Fixed by: moving it into the test class (the file now reports 8 tests, not 7). Found by reading the
diff, not by a tool.

## 2026-11-28 — Git changed a test file's bytes, and its checksum no longer matched
Error: git warned "CRLF will be replaced by LF" on a fixture; the committed file had a different
SHA-256 than the example response that was generated from it, so CI would have failed.
Tried: the same rule that already protects data/ was missing in the new fixtures folder.
Fixed by: a `.gitattributes` with `* -text` in tests/fixtures/pre-kosit, so git stores the bytes as they are.

## 2026-11-28 — My laptop's library was older than the lock file
Error: `test_cii` could not even import: `Configuration().with_overwrites(...)` does not exist in
pypdf 6.19, which is installed globally on my laptop; the lock pins 7.2.0.
Tried: running the tests with the global Python, as before.
Fixed by: running the checks in the pinned Python 3.12 image (and a throwaway environment with the
pinned pypdf). CI always installs from the lock, so it was never affected. The global install is
the weak spot, not the code.


## 2026-11-29 — A hand-written example response didn't match the real validator
Error: the example for a German-format date ("04.04.2016") listed one schema error. Running the real
validator on that file gives two: `cvc-datatype-valid.1.2.1: '04.04.2016' is not a valid value for
'date'.` plus a follow-on error. Three other examples had stale file sizes and checksums because the
broken test files had been regenerated after the examples were written.
Tried: nothing; the examples had been written by hand early on, before the parsers existed.
Fixed by: building every example from a real file plus its recorded validator report, with a test
that rebuilds each one and compares (and, with Docker, re-runs the validator on the file).


## 2026-11-29 — The masking rule masked everything, including what was safe
Error: the first version of the rule that decides which quoted parts of a validator message are safe
to keep (element names like `cbc:IssueDate`, XML Schema types) kept nothing. The pattern required a
`<` before every element name, so `'cbc:IssueDate'` didn't match and was masked like an invoice value.
Tried: nothing; it showed up while testing the masking, before the change was finished.
Fixed by: making the `<` optional. Masking stays the default: anything not clearly from the schema
is replaced by "…".

## 2026-11-29 — I changed a function and missed its second caller
What happened: to make sure hints can't change the colour, I removed the hints argument from the
function that derives green/yellow/red in the contract tests. The full test run then failed 8 times
with "unexpected keyword argument 'hints'": a second test file still called it the old way, and a
docstring in the validator module still said hints turn a result yellow.
Tried: nothing else; the full run caught it before the change was finished.
Fixed by: updating the second caller and the docstring. Lesson: search the whole repo for a
function's callers before changing its signature, and run the full suite, not just the file I edited.

## 2026-11-30 — The type checker rejected the real SDK as the client
What happened: I described the client the explainer needs as an interface with one method,
`create(**params) -> Message`. mypy --strict refused the real SDK object: "Argument 1 to
"ClaudeExplainer" has incompatible type "...messages.Messages"; expected "nocap.claude.Messages"".
The SDK's `create` is overloaded (streaming and non-streaming), so it doesn't match a single
signature.
Tried: nothing complicated; the error message pointed at the overload.
Fixed by: passing in the function itself (`client.messages.create`) instead of an object. Tests pass
a fake function with the same shape. It is also simpler to explain.

## 2026-11-30 — A work session ended without saving its work
What happened: the client code was written one night but never committed, tested or noted; the
next morning there were 157 uncommitted lines and no record of what state they were in.
Tried: nothing could be recovered from notes, because there were none.
Fixed by: finishing, testing and committing it in the next session. Lesson: every session ends with
a commit (even a partial one, labelled as such) and a note saying what comes next.

## 2026-11-30 — A database file that Windows wouldn't let go of
What happened: the cache tests failed on cleanup with "PermissionError: [WinError 32] The process
cannot access the file because it is being used by another process". Python's
`with sqlite3.connect(...)` commits the transaction but does not close the connection, and on
Windows an open connection locks the file.
Tried: reading the error; the file was still held by the test process itself.
Fixed by: a small context manager that commits and always closes the connection, used for every
read and write. Linux CI would never have shown this.

## 2026-12-01 — A test suite that passed with most of the list deleted
What happened: after replacing the masking pattern with a list of schema names, I deliberately
broke the code in small ways to see whether the tests notice (mutation testing). Shrinking the list
of XML Schema's built-in types to just "integer" passed every test, so those names were not really
tested.
Tried: looking for a real validator message that depends on a built-in type name.
Fixed by: a test with the validator's actual message shape, "'12,50' is not a valid value for
'decimal'", which needs "decimal" kept and "12,50" masked. Afterwards all 6 mutations were caught.

## 2026-12-01 — A code fingerprint that changed with the Python version
Error: the pinned fingerprint of the answer-check code matched on my laptop (Python 3.13) but not
in a python:3.12 container, the version CI uses.
Tried: hashing the syntax tree (`ast.dump`), whose output differs between Python versions; then
hashing the tokens by number, which also shift between versions.
Fixed by: hashing the tokens by name, without comments, blank lines and docstrings. The same
fingerprint now comes out on 3.12 and 3.13. Lesson: anything pinned in a test has to be checked on
the Python version CI runs, not only the one on my machine.


## 2026-12-01 — Five invoices got no validator report because of their file names
Error: running all 143 official invoices through the validator container in one go, 5 ZUGFeRD files
came back without a report. Their names have spaces and an umlaut (`X16_02_Rechnung_für_Storno…`).
Tried: nothing clever; the missing reports were the clue.
Fixed by: giving the container numbered names (official-000.xml …) and keeping the real name only
on my side. Lesson: never pass a file name I didn't choose into another program.

## 2026-12-01 — A schema test that passed for the wrong reason
Error: a deliberate bug ("the headline is not required") should have made a test fail, but it passed.
Without the field, every "if the headline code is X" rule in the schema matched at once, their
conditions contradicted each other, and the document was rejected by accident.
Fixed by: making each rule apply only when the field is there, and checking that the field is
required on its own. Lesson: a test that fails is only useful if it fails for the reason I think.

## 2026-12-01 — CI went red three times without a real failure
Error: building the validator image in CI stopped with `ERROR: digest mismatch sha256:…` while
downloading the pinned XRechnung configuration zip, three times on 1 Dec, each time with different
wrong bytes. The same commit passed in the other CI run, and passed again when re-run.
Tried: re-running by hand, green every time. My first guess (a base image layer) was wrong: the
logs of all three runs point at the configuration zip, and three different wrong hashes mean a
broken download, not a file that changed upstream.
Fixed by: the CI step now builds the image up to 3 times, 20 s apart. The pinned checksums are
unchanged and every try is checked again, so a file that really changed still fails all three. A
test runs the step's real script with a fake build that fails, so a retry that turns three
failures into green would be caught. Lesson: a red build that isn't a real failure teaches people
to ignore red; and read the log before naming the cause.

## 2026-12-01 — Tools quietly rewrote files I didn't mean to touch
Error: twice, a one-line change showed up as a diff of hundreds of lines. Running the formatter
without the project's config (`--config backend/pyproject.toml`) reflowed a whole test file with
the default line length, and rewriting `data/broken/cases.json` from a script turned its Windows
line endings (the file is stored byte-for-byte, marked `-text`) into Unix ones: 912 changed lines
for 36 real ones.
Fixed by: restoring both files and re-applying only the real edit, with the formatter run exactly
as the Makefile and CI run it, and the JSON written back with its own line endings. Lesson: run
lint the way CI runs it, and check `git diff --stat` before committing: a huge diff for a small
change means a tool changed something I didn't ask for.

## 2026-12-02 — A test that copied the code agreed with its bug
Error: the generated rule texts listed some fields twice (BR-S-08 names BT-119 twice; 8 of 1646
rules), and another test had to compare as sets to get around it. The test that should have caught
it built its expected list with the exact same one-line comprehension as the generator: it checked
each field against the list built so far, but not against fields found earlier in the same text.
Fixed by: adding fields one at a time in the generator, regenerating the file from the pinned
validator image, and writing the test a different way (`dict.fromkeys`) plus a separate "no
repeats" test. Lesson: a test that repeats the code it tests can only prove the code agrees with
itself.

## 2026-12-02 — "Today in Berlin" failed on Windows
Error: the terminal check needed today's date in Berlin, and `ZoneInfo("Europe/Berlin")` fails on
Windows Python, which ships without a time zone database. The same day, running with the system
Python instead of the project's environment failed with `TypeError: Configuration.__init__() got
an unexpected keyword argument 'brotli_maximum_output_length'` (an older pypdf).
Fixed by: computing the date from the EU summer-time rule and checking it against the real
database in CI (and once by hand: 122,736 half-hours, 0 mismatches); always running from the
project's virtual environment. Lesson: code that works in Linux CI can still fail on the laptop
it gets demoed on, so test the demo path where the demo happens.

## 2026-12-02 — `--help` crashed the eval command
Error: `python -m nocap.evaluation --help` treats `--help` as a recording file and ends in a
traceback: `FileNotFoundError: [Errno 2] No such file or directory: '--help'`.
Fixed by: every command now builds its arguments with one shared parser: `--help` prints the
usage and exits 0, a wrong argument is one plain line and exit 2, never a traceback. One test runs
`--help` and a few wrong inputs against every command (PR #40). Lesson: the first thing a
stranger types is `--help`, so it has to work as well as the happy path.

## 2026-12-02 — The `--help` fix went red on its own safety test
Error: the pull request check failed with
`test_every_module_with_a_main_block_is_listed` → `Items in the first set but not the second:
'nocap.de_strings', 'nocap.demo'`. Two new commands had reached main while the fix was being
written, and they still used the old argument handling.
Fixed by: merging main into the fix and moving both commands to the shared parser. The test that
failed lists every module with a `__main__` block and compares it with the commands it checks, so
a new command can't skip the rule. Lesson: a rule like "every command" needs a test that finds the
commands itself; a hand-written list goes stale the day someone adds one.

## 2026-12-02 — Every local test run used the wrong Python
Error: while writing the Windows set-up steps for the first real run, the local environment's
`pyvenv.cfg` said `version = 3.13.1`. The project pins Python 3.12 (`backend/pyproject.toml`,
the lock file, CI), so every local "all tests pass" so far was on a version nothing else uses.
Nothing was broken by it, but nothing would have warned either.
Fixed by: docs/FIRST_RUN.md now sets up a 3.12 environment by hand (Windows has no `make`) and its
last check line must print `Python 3.12.`; the same commands were run for real in a clean folder
with 3.12 (all hashes OK, full test suite green). The laptop's own environment was rebuilt on
3.12.15 on 3 Dec, and the full suite passes there. Lesson: "it works on my machine" means little until you check which machine, down to the
interpreter version.

## 2026-12-02 — The local test run always "failed"
Error: on Windows the test runner exited 1 on every run, because 7 tests skip for platform reasons
(6 need `make`, 1 needs a time zone database) and the runner treats any skip as a failure, which
is right in CI. So the real result had to be read from the log, and a real failure looked the
same as a normal run.
Fixed by: the runner now has a named list of the 7 allowed local skips, each with its exact
reason. Outside CI only those may skip; in CI every skip still fails (PR #44). The local exit code
went from 1 to 0, and on main the last line now says `485 run, OK, 7 known local skips`. Lesson: an exit code
that is always red trains you to ignore it.

## 2026-12-03 — The Python-version check compared versions differently from pip
What happened: the new test that fails on the wrong Python read `requires-python` with a small
parser that cut the running version down to the length of the bound, so 3.12.15 was compared as
"3.12". PEP 440, which pip follows, pads the shorter version with zeros instead: "3.12" means 3.12.0.
For `==3.12`, `!=3.12`, `>3.12` and `<=3.12` that gave the opposite of pip's answer, and the test
pinned those four wrong answers while its docstring said "as pip reads them". The project's own
spec (`>=3.12,<3.13`) was not affected, so nothing would ever have gone red. Found in review.
Fixed by: padding both versions with zeros. The operator test now pins pip's answers, and a one-off
comparison with pip's own `SpecifierSet` over 108 spec/version pairs gave 0 differences.
Lesson: a test that pins its own expectations needs those expectations checked against the real
thing once, or it locks a mistake in.

## 2026-12-03 — My fake key was not found by the secret scanner
What happened: to prove the new gitleaks job can fail, I committed a made-up Anthropic key in a
scratch repository. gitleaks said "no leaks found". The random part I had generated was shorter than
the 93 characters its `anthropic-api-key` rule expects, so it simply didn't look like a key. With a
full-length fake key it was found (`RuleID: anthropic-api-key`, the secret redacted in the output).
Fixed by: testing with a realistic key before writing "an Anthropic key among them" in SECURITY.md.
Nothing in the real repository was involved.
Lesson: a "prove it goes red" test only counts if the bad input looks like the real thing. A
scanner matching formats will miss a key of the wrong shape, real or fake.

## 2026-12-03 — The documented update command updated nothing
What happened: docs/SECURITY.md said the Python packages are "updated by hand with `make lock`".
While writing the step-by-step for it, I ran it: the regenerated lock files were byte for byte the
same as before. pip-compile keeps every version that is already in the output file and only adds
what is missing. That is right after adding a package, but it means the documented update never
moved a single version. With `--upgrade`, 3 pinned versions would have moved that day.
Fixed by: `make lock UPGRADE=all` or `UPGRADE="pkg ..."` (passes `--upgrade` / `--upgrade-package`
to both lock files), a how-to in backend/README.md, and tests that check the page against the
Makefile and the CI commands. No versions changed in that same change; that's a separate commit.
Lesson: a maintenance command that is never run is a claim, not a process. Run it once before
writing it down.

## 2026-12-03 — The update how-to, used for real, was clumsy on Windows
What happened: the first real package update following the page written the same day showed three
gaps. Updating single packages meant editing `--upgrade` by hand in two places inside one very long
line; there was no way described to only look at what would move; and step 3 deletes the Python
environment and then rebuilds it with `py -3.12`, which this laptop doesn't have (its 3.12 comes
from uv), so following it word for word would have left me without a working environment.
Fixed by: one `$up` variable at the top of the command, a "look only" paragraph, and "check for
Python 3.12 before deleting `.venv`". The test that checks the page against the Makefile follows
the new form.
Lesson: same as the entry above, one step further: a how-to is only tested once someone follows it
for a real change, not when a test checks its commands.

## 2026-12-03 — Two green pull requests, merged one after the other, turned main's type check red on the second
Error: `Found 7 errors in 1 file (checked 68 source files)`, all in `tests/test_image_scan_job.py`, on the
pull request that switched the type checker on for `tests/`.
Tried: nothing needed fixing in either change on its own. The image-scan change added a new test file
while the type-check change was waiting; the type check covers every file, so the new, untyped file
failed it as soon as both met.
Fixed by: merging main into the second branch and typing that one file before merging it.
Lesson: a check that covers the whole repository makes any concurrently merged new file a failure on the
other branch. Whoever merges second fixes it; "every new test module is born typed" only holds from now on.

## 2026-12-03 — The batched validator run gave one different error message
Error: for the one broken invoice that isn't well-formed XML, the validator's message named the file
inside the container: `IOException while reading resource /in/invoice-20.xml: SXXP0003 ...` in the batch,
`/in/invoice.xml` when checked alone. The other 25 of 26 reports were identical (verdict, rule ids, messages).
Tried: giving every batched file the same name in its own folder. It doesn't work: the validator writes
all reports into one output folder, named after the input file, so they would overwrite each other.
Fixed by: the comparison ignores exactly that container file name, only in XML parse errors, and
asserts how often it did (today once, for the one file that isn't well-formed XML), so it can't hide
a new difference (docs/DECISIONS.md). Merged on 3 Dec with all 26 files compared in CI.
Lesson: "same result" needs a definition before the test is written. The comparison test was written
first and stopped the change instead of being quietly loosened.

## 2026-12-04 — Running the tests switched on an unchecked explanation
Error: after one test run, `data/eval/references.json` said `"checked": ["BR-DE-3"]`. The review-sheet
test ticks a box and runs the generator, and the generator now also writes the ticked ids into the real
references file. That list is exactly what lets a written explanation reach users, so running the tests
would have switched one on without my review.
Fixed by: the test works on a temporary copy and asserts the real file is byte-identical afterwards.
Caught before it was committed.
Lesson: once a file is a gate, a test that writes to it is a bug, not a side effect. Tests that run a
"real" command get a copy of every file that command writes.

## 2026-12-04 — A docstring was part of the prompt
Error: the first full test run failed with `the prompt changed but PROMPT_VERSION is still explain-v1`.
A comment-style edit to the docstring of the model's answer schema had changed the prompt: in pydantic,
the docstring becomes the schema's `description`, and that schema is sent to the model. The cost upper
bound moved (11.59 -> 11.60 USD) and the demo page changed with it.
Fixed by: the note became a code comment; the prompt is byte-identical to before.
Lesson: anything that ends up in the request is prompt, including docstrings. The prompt-version test
caught it, which is why it exists.

## 2026-12-04 — A Windows test assumed Windows PowerShell's error format
Error: CI went red on the Linux runner: two new tests for the documented Windows command looked for the
error id `ResolvePathCommand` in the output. PowerShell 7 on Linux prints errors in its short view, which
leaves the id out (`Resolve-Path: ... Cannot find path`).
Fixed by: the tests look for the cmdlet name `Resolve-Path`, which both PowerShell versions print and
which is never translated. On Windows, the default-policy run must still be refused, so the check that
the flag makes the difference stays strict.
Lesson: an error message's layout depends on the shell version. Match the most stable part of it, and
let CI run the line on a second shell.

## 2026-12-06 — A broken file that the validator accepts
Error: a planned broken file with the unit code `Stk` made four tests fail, e.g.
`AssertionError: 'valid_with_notes' != 'invalid'`. A manual run had printed `error BR-CL-23`, so the file
looked right.
Cause: the XRechnung configuration lowers BR-CL-23 (unit code) to a warning, like BR-CL-21. The validator
reports the rule but accepts the invoice, so NoCap shows a tolerated error, not a red result. The manual
check printed the findings but not the verdict. (`STK` in capitals was not reported at all: it is a
valid code.)
Fixed by: dropping the file and writing the lesson into the broken-files README.
Lesson: for a new broken file, check the validator's verdict, not just the rule ids it prints.

## 2026-12-06 — An unmeasured sentence in the performance doc
Error: the first draft of docs/PERFORMANCE.md said a batched validator run takes "about the time of a
few single runs", copied from a code comment that nobody had measured.
Fixed by: measuring it before committing: 23.8 s for 115 files in one container, against 13 min 21 s with
one container each. The doc has the number now.
Lesson: a number in a doc needs a run behind it, even when it comes from my own code comments.

## 2026-12-06 — "63 invalid" that were mostly not invoices
Error: the performance doc's ZUGFeRD run said "invalid 63" with no breakdown, which reads as 63 broken
e-invoices. Breaking it down showed 59 of them are not invoices at all: 53 validation-report PDFs and 6
attachment PDFs that FeRD ships next to its sample invoices. "No invoice XML inside" is the right answer
for them. The other 4 are the MINIMUM and BASIC-WL profiles. None of the 63 ever reached the validator.
Fixed by: the timing script now prints a "before the validator" line that counts those files by reason,
and the doc explains the 63.
Lesson: a count of outcomes needs the reason next to it, or it says something the data doesn't.

## 2026-12-06 — A guessed list of likely schema errors
Error: my plan for the schema-error texts named "a value outside a list" and "a value that doesn't match
a pattern" as errors real senders would likely produce next.
Cause: a guess from how XML schemas usually look. The pinned UBL and CII schemas contain neither kind of
check, so the validator can never report them; a wrong code is caught by a business rule instead.
Fixed by: checking the schemas before building the test files, and building them for two codes that can
happen (a required element or attribute missing).
Lesson: check what the pinned files can actually produce before planning around it.

## 2026-12-06 — The word "false" counted as a leaked invoice value
Error: after adding the VAT-exempt test file, the test that checks no invoice value is sent to the model
failed with `Lists differ: ['false'] != []`.
Cause: the test searched the whole request as JSON text. The new sample has `false` in its XML (a
charge indicator), and the request has a JSON flag `false`, so the test saw a match that wasn't a leak.
Fixed by: comparing only the text strings in the request, so a JSON flag can't match, but a real `false`
copied from the invoice into a message still fails the test.
Lesson: a leak test should compare the same kind of thing it protects, text against text.

## 2026-12-07 — A 150x faster validator mode that gave different answers
Error: running the official validator as a server checked a file in 0.04 s instead of about 6.4 s, but
on 5 of 38 broken files the findings were not the same: a missing element was reported on line 5
where the file has it on line 8, and an XML error named `supplied_instance_2` instead of the file.
Cause: the server seems to rewrite the file before the schema check (the 3 lines are the root
element's start tag, which spans several lines in the file), and it names each upload with a counter.
All 66 official sample files gave identical results, so a speed test on good files alone would have
missed it.
Fixed by: not switching. The measurement compared every finding on every file, not just the timing.
Lesson: before swapping in a faster path, compare its full output with the old one on the bad inputs,
not only the good ones.

## 2026-12-07 — "Rechnung" counted as a leaked invoice value
Error: after adding the CII reverse-charge test file, 39 checks failed with
`AssertionError: Lists differ: ['Rechnung'] != []`, the test that no reference explanation contains a
value from a test invoice.
Cause: the official CII sample has the payment means text "Rechnung" ("invoice"). The test collects
every text value from the broken files, so the ordinary German word for invoice became an "invoice
value", and every German explanation uses that word.
Fixed by: naming "Rechnung" as the one exception in the test, with the reason, and asserting that it
really is in a test file. I didn't change the file (its edit must stay the same as the UBL twin's) and
didn't loosen the check for all values.
Lesson: a value that is also an everyday word is not a leak; make the exception one named word, not a
weaker rule.

## 2026-12-07 — A German explanation that said more than the rule
Error: the first German reference text for BR-Z-05 said the zero-rated line's VAT rate was "über 0"
(above 0). Caught by reading the saved reference back, before it was committed.
Cause: the rule says the rate must be 0; it does not say the wrong rate is above 0. A negative rate
breaks the same rule, so the sentence would have been wrong for that file.
Fixed by: "ein anderer Steuersatz als 0" (a rate other than 0), which is exactly what the rule says.
Lesson: an explanation may only restate the rule; a paraphrase that narrows it is an invented fact.

## 2026-12-07 — A shell heredoc broke a JSON file
Error: `json.decoder.JSONDecodeError: Invalid control character at: line 824 column 58` after adding a
test case to data/broken/cases.json.
Cause: I wrote the insert through a bash heredoc, and the JSON escape `\n` inside the search text
became a real newline, which JSON strings may not contain.
Fixed by: making the edit with an editor instead, and for the next file writing the edit script to a
file first and running it from there.
Lesson: text full of backslashes doesn't belong in a shell heredoc; the shell is not a text editor.

## 2026-12-07 — Place names in a table that claimed to quote the rules
Error: the VAT category table in data/broken/README.md said "IGIC (Canary Islands)" and "IPSI (Ceuta
and Melilla)", right above the sentence "The category names are the ones in the official rule texts".
Cause: the places were added without checking the rule texts. None of them names a place; they only say
"IGIC" and "IPSI".
Fixed by: removing the place names, and a test that every category name in that table appears in
the official rule texts, so an added name fails CI.
Lesson: a sentence that says where its words come from has to be checked against that source.

## 2026-12-07 — A count in a heading that the next change left behind
Error: data/broken/README.md had the heading "The six ZUGFeRD PDFs" while the text under it said
seven, after one more PDF was added.
Cause: the number was written in two places and only one was updated.
Fixed by: no number in the heading, and a test that the number in the text equals the real count
of PDF cases.
Lesson: write a count once, next to a test that recomputes it.

## 2026-12-08 — The test that proved a speed-up became the slowest test
Error: a local test run grew from ~9 minutes (3 Dec) to ~22 minutes (7 Dec).
Cause: the batch validator check from 3 Dec runs one container per broken file next to the batch,
so it grew with every broken file I added: 595 s locally, and in CI 316 s, more than the 206 s
of the test the batching had sped up.
Fixed by: locally it compares 7 named files, one per kind of difference; CI still compares all.
Lesson: a test whose cost grows with the test data needs its time watched like any other cost.

## 2026-12-08 — Four validator containers at once, and Docker lost one
Error: `validator wrote no report (exit 125): ... msg="error waiting for container: unexpected EOF"`
in the test that compares the batch run with one run per file. That test starts four validator
containers at a time. It failed three times on 8 Dec (22:29, 22:41 and 23:00), once with only
that test running; it had passed at 20:42 the same day. Two validator containers from earlier runs
(28 Nov and 8 Dec) were still in the state "Created", so it has happened before without being seen.
Cause: not found yet. Docker Desktop's VM has 8 GB, and each container is a Java process with no
memory limit, so four at once is the first suspect. One container at a time has not failed.
Fixed by: nothing yet. The test now runs in CI (Linux), where it passes, and in the full local run,
not in test-fast. The API worker in Phase C runs validators for real uploads, so it gets a limit on
parallel containers and one retry on exit 125 (docs/BACKLOG.md).
Phase C, 10 Dec: the server starts no container per upload. The worker asks a KoSIT service that
checks one file at a time, and asks once more when it gets no answer. The test itself is unchanged.
Lesson: a flaky container is a production bug that showed up in a test first. Write it down the
first time, not the third.

## 2026-12-11 — A file just under 10 MB failed in the web app
Error: HTTP 500 from the web app after 30 s; in its log `Error: socket hang up` (`ECONNRESET`). The same
file sent straight to the API was accepted.
Cause: Next.js cuts a request body off at 10 MiB. The API's limit is on the file, and the upload's
wrapping makes the request a few hundred bytes larger, so the API waited for bytes that never came.
Tried before: a 12 MB file got the right "too large" answer, because the API refuses that from the
header alone, without reading the body. That test could not find this.
Fixed by: `experimental.proxyClientMaxBodySize` in `frontend/next.config.ts`, above the API's own limit,
and a browser test that uploads a file one byte under 10 MB.
Lesson: test the largest allowed file, not only a much too large one, and through every server on the way.

## 2026-12-27 — Rollback drill (Phase E), run on the laptop before any server exists
What: `scripts/deploy.sh` in a throwaway clone, against the production compose stack with Caddy on
`https://localhost`. First a good commit, then a commit whose api image exits at once
(`CMD ["sh", "-c", "echo drill: this api never starts; exit 1"]`). Images were built locally and
tagged with each commit, so `NOCAP_DEPLOY_PULL=0` skipped the registry; GitHub Actions and SSH were
not part of the drill.
Result of the last run (log lines as printed):
```
23:42:55 deploy: checking out aa0ede98d9fa20cec818cc5f6f416dba037c5ef2
23:43:04 deploy: starting all services
dependency failed to start: container zznocapprod-api-1 is unhealthy
23:43:10 deploy: FAILED: aa0ede98d9fa20cec818cc5f6f416dba037c5ef2 did not come up healthy
23:43:10 deploy: rolling back to 3f0bd3903cd676f6ae6e638e7178ce38cbb5c60d
23:43:39 deploy: smoke test through Caddy
smoke test passed: one real accept, one real reject
23:45:02 deploy: rolled back: 3f0bd3903cd676f6ae6e638e7178ce38cbb5c60d is live again
```
The script exited 1 (so the deploy job fails), and all six services were healthy on the old commit.
The drill found the three failures below. Still to do: the same drill on the server, through GitHub
Actions (docs/DEPLOY.md, "Roll back").

## 2026-12-27 — The deploy script ran the smoke test after the start had failed
Error: `dependency failed to start: container zznocapprod-api-1 is unhealthy`, followed by
`deploy: smoke test through Caddy` instead of an immediate rollback.
Cause: `set -e` does not apply inside a function that is called as an `if` condition (`if start "$target"`).
Fixed by: `|| return 1` after every step of `start`.
Lesson: in sh, a function used as a condition needs its own error handling.

## 2026-12-27 — The explicit migration step never ran
Error: `unknown flag: --no-build` (from `docker compose run --rm --no-deps --no-build api ...`).
Cause: `run` has no `--no-build` flag. Before the fix above, the error was ignored and the api's own
start command migrated instead, so nothing looked wrong.
Fixed by: dropping the flag. The fix for the previous failure is what made this one visible.

## 2026-12-27 — A one-off api container could not join the network
Error: `Error response from daemon: failed to set up container networking: Address already in use`
Cause: the production overlay gives `api` a fixed address (172.31.0.3) on the proxy network, so the
API can trust only the web container's forwarded headers. A second api container for the migration
asks for the same address while the live api holds it.
Fixed by: running the migration in a `worker` container: same image and database, no fixed address.

## 2026-12-27 — Caddy refused an empty email setting, and a shell ate the bcrypt hash
Error: `parsing caddyfile tokens for 'email': wrong argument count or unexpected line ending after 'email'`;
and the secret check's `NOCAP_PREVIEW_HASH must be a bcrypt hash from caddy hash-password`.
Cause: `email {$NOCAP_ACME_EMAIL:}` became a bare `email` when the variable was empty. The hash
(`$2a$14$...`) was written into an env file without quotes, and the shell read `$2a`, `$14` as variables.
Fixed by: removing the email line (Let's Encrypt does not need one); single quotes around the hash in
`.env`, said in `.env.example`, and the check rejects a hash that is not exactly 60 characters of bcrypt.
