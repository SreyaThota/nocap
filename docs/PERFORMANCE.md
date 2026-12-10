# How long a check takes

One laptop run, not a server benchmark. The numbers say where the time goes, not how fast NoCap
will be in production.

## How it is measured

`python -m nocap.timing PATH [PATH ...]` (from `backend/`, Docker running) checks every `.xml` and
`.pdf` file under the given paths with the API off, one after the other, the way the app checks an
upload: one file, one KoSIT container (`nocap.kosit.run_kosit`). The tests start one container for
many files (`run_kosit_many`); the app does not, so neither does this script. With
`--runner URL` each file is posted to the KoSIT runner instead (`validator/README.md`), the way the
API worker asks KoSIT.

Each check is split into three steps by timing the validator call inside `check_file`, without
changing it:

- **pre-KoSIT**: reading the file, finding the format, taking the XML out of a PDF;
- **KoSIT**: the validator call (container start, Java, the XRechnung configuration, the check, the report);
- **after**: invoice summary, headline, explanations (API off), sanity hints.

A file decided before KoSIT (no invoice XML in the PDF, a ZUGFeRD profile that is not allowed or
that the rules do not cover) has no KoSIT step. The script counts those files by why, in a
"before KoSIT" line, so an "invalid" that KoSIT never saw is visible. Percentiles are nearest-rank
(`nocap.cost_report.percentile`).

## Run of 2026-12-06

- Machine: Sreya's Windows 11 laptop, Intel Core i7-13700H (14 cores, 20 threads), 16 GB RAM;
  Docker Desktop 29.8.0 (20 CPUs, 7.6 GB for Docker).
- Code: commit `c6326b0` (main) plus the script; validator image `nocap-validator:1.6.3-xr3.0.2-2026-08-31`.

**The committed files**: `data/broken` (29) and the official KoSIT XRechnung test suite (86).
`python -m nocap.timing ../data/broken ../data/samples/xrechnung`, 13 min 21 s for all of them.

```
files checked       115 (API off, one KoSIT container per file, as the app does)
outcomes            invalid 29, valid 75, valid_with_notes 11
KoSIT asked         115 of 115 (the others were decided before KoSIT)

seconds per file   files   median      p95      max
pre-KoSIT            115     0.03     0.05     0.07
KoSIT                115     6.82     7.83     8.66
after                115     0.00     0.01     0.21
total                115     6.85     7.83     8.71
```

**The ZUGFeRD PDFs** (116, fetched by `data/samples/zugferd/fetch.py`, not in the repo): every
`.pdf` under `data/samples/zugferd/files`, passed as file arguments.

```
files checked       116 (API off, one KoSIT container per file, as the app does)
outcomes            invalid 63, not_covered 28, valid 25
KoSIT asked         25 of 116 (the others were decided before KoSIT)
before KoSIT        91: no_embedded_xml 59, not_covered EXTENDED 25, not_covered BASIC 3, profile_not_allowed BASIC-WL 2, profile_not_allowed MINIMUM 2

seconds per file   files   median      p95      max
pre-KoSIT            116     0.01     0.03     0.06
KoSIT                 25     6.85     7.00     7.43
after                116     0.00     0.00     0.03
total                116     0.02     6.95     7.47
```

The "before KoSIT" line was added to the script after this run; the timing run printed only "the
others were decided before KoSIT". The line above comes from the new script on the same 116 files
(these 91 never reach KoSIT, so no timing rerun was needed). What the 91 are:

- **invalid 63 = no_embedded_xml 59 + profile_not_allowed 4.** The 59 are not broken invoices: they
  are ordinary PDFs that FeRD ships next to its invoices (53 `*_validation_report.pdf` files and 6
  PDFs in `attachments` folders), so "no invoice XML inside" is the right answer for them. The 4 are
  real ZUGFeRD files with the profiles MINIMUM (2) and BASIC-WL (2), which are not allowed as
  e-invoices.
- **not_covered 28**: EXTENDED (25) and BASIC (3), profiles the XRechnung rules do not check.
- So every one of the 63 "invalid" was decided before KoSIT; the 25 KoSIT checked were all valid.

## What it means

- KoSIT is almost the whole check: about 6.8 s of 6.85 s. Everything NoCap does itself, including
  taking the XML out of a PDF, stays under 0.1 s per file (one outlier of 0.21 s in "after").
- Most of those 6.8 s is starting a container and Java and loading the XRechnung configuration, not
  the check. Measured the same day: the same 115 committed files in ONE container
  (`run_kosit_many`, as the tests do) took 23.8 s in total, against 13 min 21 s one container each,
  so about 0.2 s per file once the validator is up. A validator that stays running between uploads
  is where a faster check would come from. That was measured on 2026-12-07 and not chosen for now
  (next section).
- A file decided before KoSIT is answered in about 0.02 s.
- With the API on, the explanations add the model's latency on top (logged per request by
  `nocap.costs`, summed by `nocap.cost_report`). Not measured here: no real API call yet.

## Considered: keeping the validator running as a server

The pinned KoSIT validator has a server mode (`-D`): one Java process starts once and checks each
file sent to it over HTTP. Measured on 2026-12-07 on the same laptop and Docker Desktop, with the
same validator image, not on AWS. A throwaway script (not in the repo) checked every file twice:
once the way the app does today (`run_kosit`, one container per file) and once by sending it to
one server container, then compared the two reports' verdict and findings (rule, severity,
message, location).

The files: the 38 XML files in `data/broken` at the time, and the 66 official XRechnung
`standard` files (33 UBL + 33 CII).

```
seconds per file                    files   median      p95      max
one container per file, broken         38     6.14     6.81     7.13
server, broken                         38     0.04     0.10     0.35
one container per file, standard       66     6.43     6.71     6.85
server, standard                       66     0.04     0.07     0.31
```

- Starting the server until it answers its health check: 6.10 s and 6.23 s (the two runs). So the
  server only pays off after the first file, and then it is about 150 times faster.
- Memory of the server container after the run: 788 MiB (after the 38 files), 934 MiB (after the 66).
- **Same verdict and findings: 66 of 66 official files, but only 33 of 38 broken files.** The 5
  differences are all errors outside the business rules:
  1. Schema errors (4 files) point to the wrong line: line 5 where the file and the
     one-container path say 8, and 89 where they say 92. The 3 lines are the root element's
     multi-line start tag, so the server seems to rewrite the file before the schema check. The
     line is shown to users.
  2. The not-well-formed file (`ubl-truncated`) gets a message naming `supplied_instance_2`, a
     counter that changes with every request, instead of the file. The message is part of what the
     explanation is built from, so the same file would give a different input each time.

Why not now: the line numbers would be wrong output; the server needs a network, while today's
container runs with `--network none`; one long-lived process would see every user's invoice
instead of one throwaway container per upload; and about 1 GB of memory held all the time costs
money on AWS. About 6.4 s per file fits a background job behind a progress screen. The decision and
when to revisit it are in [DECISIONS.md](DECISIONS.md) (2026-12-07, "The validator keeps running one
container per file, not as a server").

## The API's way: the KoSIT runner (2026-12-10)

The API worker runs in a container and cannot start one per upload without the Docker socket. So
it posts each file to the KoSIT runner: a small service in the same validator image that starts
the same KoSIT command line for every file, one at a time (`validator/README.md`). Measured on
2026-12-10 on the same laptop, Docker Desktop 29.8.0, commit `4b7add8`, both runs one after the
other on the same 150 files (`data/broken` with 64, the KoSIT XRechnung test suite with 86):

- runner: `python -m nocap.timing --runner http://127.0.0.1:8081 ../data/broken ../data/samples/xrechnung`
  (runner started as in `validator/README.md`), 15 min 16 s;
- one container per file: `python -m nocap.timing ../data/broken ../data/samples/xrechnung`, 17 min 15 s.

```
KoSIT step, seconds per file        files   median      p95      max
runner                                150     6.14     6.43     6.58
one container per file                150     6.81     7.26     7.58
```

Both runs: invalid 64, valid 75, valid_with_notes 11; every file reached KoSIT. pre-KoSIT and
after stay at 0.09 s or less per file in both.

- **The runner saves only the container start, about 0.7 s per file.** Most of the 6 s is
  KoSIT's own start (Java, loading the XRechnung configuration), which the runner repeats for every
  file on purpose. Only KoSIT's server mode skips it (0.04 s per file, above).
- **Start of the runner** until its health check answers: 1.7 s, 1.2 s and 1.4 s (three starts).
- **Memory of the runner container** (`docker stats`, 321 samples during the runner run): 28.6 MiB
  idle before, 170.8 MiB idle after, at most 869.8 MiB while a check runs (the runner plus one
  KoSIT process). The sampling ran only during the runner run, so if anything it slowed the runner.
- **Same results:** a throwaway script (not in the repo) sent every XML file of the two folders
  (142) to the runner and compared with KoSIT's command line, all files in one container
  (`run_kosit_many`). 141 identical apart from the time of the check and the file name the batch
  gave each file. The other one, `ubl-truncated.xml` (not well-formed), has that file name inside
  its error message; checked against `run_kosit`, which uses the runner's file name: identical,
  XML and HTML. `tests/test_kosit_runner.py` repeats this on 5 files, byte for byte.

The choice and what it costs: [DECISIONS.md](DECISIONS.md) (2026-12-09, "The API's worker asks
KoSIT through a runner").
