"use client";

import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import type { Hint } from "@/api/client";
import { formatDate, formatMoney } from "@/lib/format";

/** NoCap's own observations: dashed box and its own heading, so a hint never looks like a rule. */
export function Hints({ hints }: { hints: Hint[] }) {
  const t = useTranslations("hints");
  const locale = useLocale();
  if (hints.length === 0) return null;
  const date = (value: string | undefined) => (value ? formatDate(value, locale) : "");
  return (
    <aside data-testid="hints" aria-labelledby="hints-title" className="rounded-xl border-2 border-dashed border-edge p-4">
      <h2 id="hints-title" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <p className="text-sm text-muted">{t("intro")}</p>
      <ul className="mt-3 flex list-disc flex-col gap-2 pl-5">
        {hints.map((hint, index) => {
          const values: Record<string, string | undefined> = hint.values;
          return (
            <li key={`${hint.code}-${index}`}>
              {t(hint.code, {
                dueDate: date(values.due_date),
                issueDate: date(values.issue_date),
                checkedOn: date(values.checked_on),
                amount: values.amount_due ? formatMoney(values.amount_due, values.currency, locale) : "",
                number: values.number ?? "",
              })}
              {values.previous_check_id && (
                <>
                  {" "}
                  <Link href={`/check/${values.previous_check_id}`} className="link">
                    {t("previous")}
                  </Link>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
