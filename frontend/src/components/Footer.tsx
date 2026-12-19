import Link from "next/link";
import { getTranslations } from "next-intl/server";

export async function Footer() {
  const t = await getTranslations("footer");
  return (
    <footer className="border-t border-line bg-surface">
      <div className="mx-auto flex max-w-2xl flex-col gap-2 px-4 py-4 text-sm text-muted sm:flex-row sm:items-center sm:justify-between">
        <p>{t("disclaimer")}</p>
        <nav aria-label={t("navigation")} className="flex gap-4">
          <Link href="/privacy" className="link inline-flex min-h-11 items-center">
            {t("privacy")}
          </Link>
          <Link href="/imprint" className="link inline-flex min-h-11 items-center">
            {t("imprint")}
          </Link>
        </nav>
      </div>
    </footer>
  );
}
