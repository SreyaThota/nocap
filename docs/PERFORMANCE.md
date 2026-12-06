# How long a check takes

One laptop run, not a server benchmark. The numbers say where the time goes, not how fast NoCap
will be in production.

## How it is measured

`python -m nocap.timing PATH [PATH ...]` (from `backend/`, Docker running) checks every `.xml` and
`.pdf` file under the given paths with the API off, one after the other, the way the app checks an
upload: one file, one KoSIT container (`nocap.kosit.run_kosit`). The tests start one container for
many files (`run_kosit_many`); the app does not, so neither does this script.

Each check is split into three steps by timing the validator call inside `check_file`, without
changing it:

- **pre-KoSIT**: reading the file, finding the format, taking the XML out of a PDF;
- **KoSIT**: the validator call (container start, Java, the XRechnung configuration, the check, the report);
- **after**: invoice summary, headline, explanations (API off), sanity hints.

A file decided before KoSIT (no invoice XML in the PDF, a ZUGFeRD profile the rules do not cover)
has no KoSIT step. Percentiles are nearest-rank (`nocap.cost_report.percentile`).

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

seconds per file   files   median      p95      max
pre-KoSIT            116     0.01     0.03     0.06
KoSIT                 25     6.85     7.00     7.43
after                116     0.00     0.00     0.03
total                116     0.02     6.95     7.47
```

## What it means

- KoSIT is almost the whole check: about 6.8 s of 6.85 s. Everything NoCap does itself, including
  taking the XML out of a PDF, stays under 0.1 s per file (one outlier of 0.21 s in "after").
- Most of those 6.8 s is starting a container and Java and loading the XRechnung configuration, not
  the check. Measured the same day: the same 115 committed files in ONE container
  (`run_kosit_many`, as the tests do) took 23.8 s in total, against 13 min 21 s one container each,
  so about 0.2 s per file once the validator is up. A validator that stays running between uploads
  is where a faster check would come from; that is a Phase 4/6 decision, not made here.
- A file decided before KoSIT is answered in about 0.02 s.
- With the API on, the explanations add the model's latency on top (logged per request by
  `nocap.costs`, summed by `nocap.cost_report`). Not measured here: no real API call yet.
