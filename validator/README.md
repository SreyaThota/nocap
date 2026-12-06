# Validator

NoCap's only source of truth for "is this e-invoice valid?" is the official KoSIT validator with
the official XRechnung configuration. This folder packages both into one Docker image with
pinned versions, so every result can be reproduced and every report says exactly which rules
were used.

## Pinned versions

| Component | Version | SHA-256 | Source | Licence |
|---|---|---|---|---|
| KoSIT validator (standalone jar) | 1.6.3 | `799e64befca97d4080e03608c80b85dd5a5ecc5f4ae4f35d1116ec2855b9a7c9` | [github.com/itplr-kosit/validator v1.6.3](https://github.com/itplr-kosit/validator/releases/tag/v1.6.3) | Apache-2.0 |
| XRechnung validator configuration | 2026-08-31 (XRechnung 3.0.2, CEN Schematron 1.3.16) | `2530cd107c414511c5d0462ec10f886910395abfca820db82e83d70bf01221a8` | [github.com/itplr-kosit/validator-configuration-xrechnung v2026-08-31](https://github.com/itplr-kosit/validator-configuration-xrechnung/releases/tag/v2026-08-31) | Apache-2.0 |
| Build stage base | alpine:3.24 | `sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf` (index digest) | Docker Hub | — |
| Runtime base | eclipse-temurin:17-jre | `sha256:d5ba8a33c5ed157816c148ec3010926438430d197cd435324c9ef17fd86df75f` (index digest) | Docker Hub | — |

The configuration release notes name validator 1.6.3, which is why that jar is used. The
SHA-256 values match the digests GitHub publishes for the release assets, and `ADD --checksum`
makes the build fail if the downloaded bytes ever differ.

**Why pin?** Results change between configuration releases (KoSIT FAQ: an invoice accepted by
one configuration can be rejected by the next, because the EN 16931 rules change too). Pinning
means a test that passes today still means the same thing next month. Upgrading (for example
to XRechnung 4.0, expected spring 2027) is a deliberate change: new version, new checksum, run
all tests.

## Usage

Windows (PowerShell, from the repo root):

```powershell
powershell -ExecutionPolicy Bypass -File .\validator\validate.ps1 -File .\validator\fixtures\01.01a-INVOICE_ubl.xml
```

Windows refuses to run scripts by default ("running scripts is disabled on this system").
`-ExecutionPolicy Bypass` applies only to this one PowerShell process and changes no setting on
your machine.

Linux / CI:

```bash
make -C validator validate FILE=$(pwd)/validator/fixtures/01.01a-INVOICE_ubl.xml
```

Reports are written to `validator/out/<name>-report.xml` (machine-readable, VARL format) and
`<name>-report.html` (the official "Prüfbericht"). Exit code `0` = acceptable, non-zero =
rejected or error.

## How the container is locked down

- `--network none`: the validator never talks to the internet while checking an invoice.
- `--read-only` root filesystem; the invoice folder is mounted read-only at `/in`.
- Runs as a non-root user (uid 10001); only `/out` is writable.
- `/tmp` is `noexec`. The validator's console-colour library (jansi) needs to execute a small
  native file, so it gets its own 4 MB exec tmpfs at `/jansi` instead of making `/tmp` executable.

## Fixtures

See [fixtures/SOURCES.md](fixtures/SOURCES.md). These are smoke-test files for this image only;
the full official test suite is collected under `data/samples` (task P0-06) and the broken set
under `data/broken` (P0-08).
