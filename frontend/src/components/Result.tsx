"use client";

import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef } from "react";

import type { CheckResult, Outcome } from "@/api/client";
import type { Locale } from "@/i18n/locales";

import { AskSender } from "./AskSender";
import { DeleteCheck } from "./DeleteCheck";
import { Evidence } from "./Evidence";
import { Findings } from "./Findings";
import { Hints } from "./Hints";
import { CheckIcon, CrossIcon, DashIcon } from "./Icons";
import { InvoiceFacts } from "./InvoiceFacts";

// The colour comes from validation.outcome and from nothing else (the contract: KoSIT's verdict).
const TONE: Record<Outcome, { box: string; Icon: typeof CheckIcon }> = {
  valid: { box: "border-good bg-good-bg text-good", Icon: CheckIcon },
  valid_with_notes: { box: "border-good bg-good-bg text-good", Icon: CheckIcon },
  invalid: { box: "border-bad bg-bad-bg text-bad", Icon: CrossIcon },
  not_covered: { box: "border-edge bg-plain-bg text-plain", Icon: DashIcon },
};

export function Result({ result }: { result: CheckResult }) {
  const t = useTranslations("result");
  const locale = useLocale() as Locale;
  const heading = useRef<HTMLHeadingElement>(null);
  const { validation, summary } = result;
  const { box, Icon } = TONE[validation.outcome];

  // The progress list is replaced by the result: take keyboard and screen reader to the verdict.
  useEffect(() => {
    heading.current?.focus();
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <section data-testid="verdict" data-outcome={validation.outcome} className={`rounded-xl border-2 p-5 ${box}`}>
        <p className="flex items-center gap-2 font-semibold">
          <Icon />
          {t(`verdict.${validation.assessment ?? "notAsked"}`)}
        </p>
        {/* Focused for screen readers only: it is not a control, so it gets no focus ring. */}
        <h1 ref={heading} tabIndex={-1} className="mt-3 text-xl font-semibold outline-none sm:text-2xl">
          {summary[locale].headline}
        </h1>
        <p className="mt-2">{summary[locale].detail}</p>
      </section>
      <div className="text-sm text-muted">
        <p>{t("file", { name: result.file.name })}</p>
        {validation.engine && (
          <p>{t("engine", { engine: validation.engine, configuration: validation.configuration ?? "" })}</p>
        )}
      </div>
      <Findings findings={result.findings} />
      {/* Only when KoSIT reported an error it does not tolerate: the same rule as the API's. */}
      {result.findings.some((f) => f.severity === "error" && !f.tolerated) && <AskSender id={result.id} />}
      <Hints hints={result.hints} />
      <InvoiceFacts invoice={result.invoice} format={result.format} />
      <Evidence links={result.links} />
      <DeleteCheck id={result.id} deleteAfter={result.delete_after} />
      <p>
        <Link href="/" className="button-primary">
          {t("newCheck")}
        </Link>
      </p>
    </div>
  );
}
