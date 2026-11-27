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
