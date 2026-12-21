import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";

import { Todo } from "@/components/Todo";

const WRITTEN = ["what", "howLong", "cookies", "logs", "ai", "third"] as const;
const OPEN = ["hosting", "rights"] as const;

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("privacy");
  return { title: `${t("title")} – NoCap` };
}

export default function PrivacyPage() {
  const t = useTranslations("privacy");
  return (
    <article className="flex flex-col gap-5">
      <h1 className="text-2xl font-semibold">{t("title")}</h1>
      <p className="card bg-todo-bg font-semibold">{t("draft")}</p>
      <p role="alert" className="card bg-todo-bg font-semibold">
        {t("launchBlocker")}
      </p>
      <section>
        <h2 className="text-lg font-semibold">{t("controller")}</h2>
        <p>
          <Todo what={t("controllerText")} />
        </p>
      </section>
      {WRITTEN.map((key) => (
        <section key={key}>
          <h2 className="text-lg font-semibold">{t(key)}</h2>
          <p>{t(`${key}Text`)}</p>
        </section>
      ))}
      {OPEN.map((key) => (
        <section key={key}>
          <h2 className="text-lg font-semibold">{t(key)}</h2>
          <p>
            <Todo what={t(`${key}Text`)} />
          </p>
        </section>
      ))}
    </article>
  );
}
