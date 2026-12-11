import { getTranslations } from "next-intl/server";

import { UploadForm } from "@/components/UploadForm";

export default async function UploadPage({ searchParams }: { searchParams: Promise<{ deleted?: string }> }) {
  const t = await getTranslations("upload");
  const { deleted } = await searchParams;
  return (
    <div className="flex flex-col gap-5">
      {deleted !== undefined && (
        <p role="status" className="card border-good bg-good-bg text-good">
          {t("deleted")}
        </p>
      )}
      <div>
        <h1 className="text-2xl font-semibold sm:text-3xl">{t("title")}</h1>
        <p className="mt-2 text-muted">{t("lead")}</p>
      </div>
      <UploadForm />
      <p className="text-sm text-muted">{t("retention")}</p>
    </div>
  );
}
