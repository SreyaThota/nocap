"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

export default function ErrorPage() {
  const t = useTranslations("errors");
  return (
    <div className="flex flex-col items-start gap-4">
      <p role="alert" className="card border-bad bg-bad-bg text-bad">
        {t("generic")}
      </p>
      <Link href="/" className="button-primary">
        {t("newCheck")}
      </Link>
    </div>
  );
}
