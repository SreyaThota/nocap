import Link from "next/link";
import { useTranslations } from "next-intl";

export default function NotFound() {
  const t = useTranslations("notFound");
  return (
    <div className="flex flex-col items-start gap-4">
      <h1 className="text-2xl font-semibold">{t("title")}</h1>
      <Link href="/" className="button-primary">
        {t("back")}
      </Link>
    </div>
  );
}
