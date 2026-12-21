"use client";

import { useLocale, useTranslations } from "next-intl";

import type { CheckResult } from "@/api/client";
import { formatDate, formatMoney } from "@/lib/format";

/** A few facts from the file, so the reader can see this is the invoice they meant. */
export function InvoiceFacts({ invoice, format }: Pick<CheckResult, "invoice" | "format">) {
  const t = useTranslations("invoice");
  const locale = useLocale();
  if (!invoice) return null;
  const date = (value: string | null) => (value ? formatDate(value, locale) : null);
  const money = (value: string | null) => (value ? formatMoney(value, invoice.currency, locale) : null);
  const kind = [
    format.specification,
    format.profile && `ZUGFeRD ${format.profile}`,
    format.syntax?.toUpperCase(),
    format.container.toUpperCase(),
  ];
  const rows = [
    ["number", invoice.number],
    ["issueDate", date(invoice.issue_date)],
    ["dueDate", date(invoice.due_date)],
    ["seller", invoice.seller_name],
    ["buyer", invoice.buyer_name],
    ["total", money(invoice.total_gross)],
    ["amountDue", money(invoice.amount_due)],
    ["format", kind.filter(Boolean).join(" · ")],
  ] as const;
  return (
    <section aria-labelledby="invoice-title" className="card">
      <h2 id="invoice-title" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
        {rows.map(
          ([label, value]) =>
            value && (
              <div key={label}>
                <dt className="text-sm text-muted">{t(label)}</dt>
                <dd>{value}</dd>
              </div>
            ),
        )}
      </dl>
    </section>
  );
}
