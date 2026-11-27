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

