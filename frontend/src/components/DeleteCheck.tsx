"use client";

import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import { formatDateTime } from "@/lib/format";

export function DeleteCheck({ id, deleteAfter }: { id: string; deleteAfter: string }) {
  const t = useTranslations("delete");
  const locale = useLocale();
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState(false);
  const confirm = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const asked = useRef(false);

  // The buttons replace each other, so the focus is moved along; otherwise the keyboard loses its place.
  useEffect(() => {
    if (asking) confirm.current?.focus();
    else if (asked.current) opener.current?.focus();
    asked.current = asking;
  }, [asking]);

  async function remove() {
    setFailed(false);
    try {
      const { response } = await api.DELETE("/v1/checks/{check_id}", { params: { path: { check_id: id } } });
      if (response.status === 204 || response.status === 404) return router.replace("/?deleted");
    } catch {
      // said below
    }
    setFailed(true);
  }

  return (
    <section aria-labelledby="delete-title" className="card flex flex-col gap-3">
      <h2 id="delete-title" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <p className="font-semibold">{t("keep")}</p>
      <p className="text-sm text-muted">{t("auto", { date: formatDateTime(deleteAfter, locale) })}</p>
      {asking ? (
        <div role="group" aria-labelledby="delete-question" className="flex flex-col gap-2">
          <p id="delete-question">{t("confirm")}</p>
          <div className="flex flex-wrap gap-2">
            <button ref={confirm} type="button" onClick={remove} className="button bg-bad text-white">
              {t("yes")}
            </button>
            <button type="button" onClick={() => setAsking(false)} className="button-secondary">
              {t("no")}
            </button>
          </div>
        </div>
      ) : (
        <button ref={opener} type="button" onClick={() => setAsking(true)} className="button-secondary self-start">
          {t("button")}
        </button>
      )}
      {failed && (
        <p role="alert" className="text-bad">
          {t("failed")}
        </p>
      )}
    </section>
  );
}
