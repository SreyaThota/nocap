"use client";

import { useTranslations } from "next-intl";

import type { CheckResult } from "@/api/client";

export function Evidence({ links }: { links: CheckResult["links"] }) {
  const t = useTranslations("evidence");
  return (
    <section aria-labelledby="evidence-title" className="card flex flex-col gap-3">
      <h2 id="evidence-title" className="text-lg font-semibold">
        {t("title")}
      </h2>
      {!links.report_html && <p className="text-muted">{t("noReport")}</p>}
      <ul className="grid gap-2 sm:grid-cols-2">
        {links.report_html && (
          <li>
            <a href={links.report_html} target="_blank" rel="noopener" className="button-secondary h-full w-full">
              {t("reportHtml")}
              <span className="sr-only"> {t("newTab")}</span>
            </a>
          </li>
        )}
        {links.report_xml && (
          <li>
            <a href={links.report_xml} download className="button-secondary h-full w-full">
              {t("reportXml")}
            </a>
          </li>
        )}
        <li>
          <a href={links.export_pdf} download className="button-secondary h-full w-full">
            {t("exportPdf")}
          </a>
        </li>
        <li>
          <a href={links.export_csv} download className="button-secondary h-full w-full">
            {t("exportCsv")}
          </a>
        </li>
      </ul>
    </section>
  );
}
