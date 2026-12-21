"use client";

import { useLocale, useTranslations } from "next-intl";

import type { Finding } from "@/api/client";
import type { Locale } from "@/i18n/locales";

const GROUPS = ["sender", "recipient", "both", "unassigned"] as const;

/** What makes KoSIT reject, grouped by who has to fix it; everything else folded away below. */
export function Findings({ findings }: { findings: Finding[] }) {
  const t = useTranslations("findings");
  const notes = useTranslations("notes");
  const locale = useLocale() as Locale;
  const toFix = findings.filter((finding) => finding.severity === "error" && !finding.tolerated);
  const rest = findings.filter((finding) => !toFix.includes(finding));
  return (
    <>
      {toFix.length > 0 && (
        <section aria-labelledby="to-fix" className="flex flex-col gap-4">
          <h2 id="to-fix" className="text-lg font-semibold">
            {t("title")}
          </h2>
          {GROUPS.map((group) => {
            const items = toFix.filter((f) => (f.explanation?.who_should_fix_it ?? "unassigned") === group);
            if (items.length === 0) return null;
            return (
              <div key={group} data-group={group} className="flex flex-col gap-3">
                <h3 className="font-semibold text-muted">{t(`groups.${group}`)}</h3>
                <ul className="flex flex-col gap-3">
                  {items.map((finding) => (
                    <FindingCard key={finding.id} finding={finding} />
                  ))}
                </ul>
              </div>
            );
          })}
        </section>
      )}
      {rest.length > 0 && (
        <details data-testid="notes" className="card">
          <summary className="min-h-11 cursor-pointer content-center font-semibold">
            {notes("title", { count: rest.length })}
          </summary>
          <p className="mt-2 text-sm text-muted">{notes("intro")}</p>
          <ul className="mt-3 flex flex-col gap-3">
            {rest.map((finding) => (
              <li key={finding.id} className="border-t border-line pt-3">
                <p className="text-sm font-semibold text-muted">
                  {t(`severity.${finding.severity}`)}
                  {finding.tolerated && ` (${notes("tolerated")})`}
                </p>
                <p>{finding.kosit_message}</p>
                {finding.explanation?.[locale] && <p className="mt-1">{finding.explanation[locale].what_to_do}</p>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function FindingCard({ finding }: { finding: Finding }) {
  const t = useTranslations("findings");
  const locale = useLocale() as Locale;
  const explanation = finding.explanation;
  const text = explanation?.[locale];
  const { xpath, line } = finding.location;
  return (
    <li className="card flex flex-col gap-3">
      {text ? (
        <>
          <dl className="flex flex-col gap-3">
            {(
              [
                ["whatIsWrong", text.what_is_wrong],
                ["whyItMatters", text.why_it_matters],
                ["whatToDo", text.what_to_do],
              ] as const
            ).map(([label, value]) => (
              <div key={label}>
                <dt className="text-sm font-semibold text-muted">{t(label)}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <p className="text-sm text-muted">{t(explanation?.source === "reference" ? "sourceReference" : "sourceModel")}</p>
        </>
      ) : (
        <div>
          <p className="text-sm text-muted">{t(explanation?.status === "pending" ? "pending" : "unavailable")}</p>
          <p className="mt-1 font-medium">{finding.kosit_message}</p>
        </div>
      )}
      <details>
        <summary className="min-h-11 cursor-pointer content-center text-accent">
          {t("details")}: <span className="font-mono">{finding.rule_id}</span>
        </summary>
        <dl className="mt-2 flex flex-col gap-2 text-sm">
          <div>
            <dt className="font-semibold text-muted">{t("rule")}</dt>
            <dd className="font-mono">{finding.rule_id}</dd>
          </div>
          <div>
            <dt className="font-semibold text-muted">{t("message")}</dt>
            <dd>{finding.kosit_message}</dd>
          </div>
          {(xpath || line) && (
            <div>
              <dt className="font-semibold text-muted">{t("location")}</dt>
              <dd className="font-mono break-all">
                {xpath} {line ? t("line", { line }) : ""}
              </dd>
            </div>
          )}
          {finding.business_terms.length > 0 && (
            <div>
              <dt className="font-semibold text-muted">{t("terms")}</dt>
              <dd className="font-mono">{finding.business_terms.join(", ")}</dd>
            </div>
          )}
        </dl>
      </details>
    </li>
  );
}
