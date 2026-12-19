import { useTranslations } from "next-intl";

/** A gap only Sreya can fill, impossible to miss before the site goes public. */
export function Todo({ what }: { what?: string }) {
  const t = useTranslations();
  return (
    <>
      <span data-todo className="rounded bg-todo-bg px-2 py-0.5 font-semibold">
        {t("todo")}
      </span>
      {what && <span> ({what})</span>}
    </>
  );
}
