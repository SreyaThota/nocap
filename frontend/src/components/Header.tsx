import Link from "next/link";
import { getLocale, getTranslations } from "next-intl/server";

import { setLocale } from "@/app/actions";

export async function Header() {
  const locale = await getLocale();
  const t = await getTranslations("header");
  const other = locale === "de" ? "en" : "de";
  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-2xl items-center justify-between gap-4 px-4 py-2">
        <Link href="/" aria-label={t("home")} className="flex min-h-11 items-center text-lg font-semibold text-accent">
          NoCap
        </Link>
        <form action={setLocale}>
          <input type="hidden" name="locale" value={other} />
          <button type="submit" lang={other} aria-label={t("switchLabel")} className="button-secondary">
            {t("switchTo")}
          </button>
        </form>
      </div>
    </header>
  );
}
