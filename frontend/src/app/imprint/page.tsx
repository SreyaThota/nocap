import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";

import { Todo } from "@/components/Todo";

const FIELDS = ["name", "address", "email", "phone", "vat"] as const;

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("imprint");
  return { title: `${t("title")} – NoCap` };
}

export default function ImprintPage() {
  const t = useTranslations("imprint");
  return (
    <article className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold">{t("title")}</h1>
      <p role="alert" className="card bg-todo-bg font-semibold">
        {t("launchBlocker")}
      </p>
      <h2 className="text-lg font-semibold">{t("heading")}</h2>
      <dl className="flex flex-col gap-3">
        {FIELDS.map((field) => (
          <div key={field}>
            <dt className="text-sm text-muted">{t(field)}</dt>
            <dd>
              <Todo />
            </dd>
          </div>
        ))}
      </dl>
    </article>
  );
}
