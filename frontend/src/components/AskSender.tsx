"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { api, type CorrectionDraft } from "@/api/client";

/** "Ask the sender to fix it": an editable email draft the user copies or opens in their own mail
 * program. NoCap sends nothing; the server only writes the draft. */
export function AskSender({ id }: { id: string }) {
  const t = useTranslations("askSender");
  const locale = useLocale();
  const [draft, setDraft] = useState<CorrectionDraft | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [state, setState] = useState<"idle" | "loading" | "failed" | "copied">("idle");
  const subjectField = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (draft) subjectField.current?.focus(); // the button is gone: keep the keyboard's place
  }, [draft]);

  async function ask() {
    setState("loading");
    try {
      const { data } = await api.POST("/v1/checks/{check_id}/correction-request", {
        params: { path: { check_id: id } },
        body: { language: locale === "en" ? "en" : "de" },
      });
      if (data) {
        setDraft(data);
        setSubject(data.subject);
        setBody(data.body);
        setState("idle");
        return;
      }
    } catch {
      // said below
    }
    setState("failed");
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(`${subject}\n\n${body}`);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  const mailto = `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;

  return (
    <section aria-labelledby="ask-title" className="card flex flex-col gap-3">
      <h2 id="ask-title" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <p className="text-sm text-muted">{t("intro")}</p>
      {draft === null ? (
        <button type="button" onClick={ask} disabled={state === "loading"} className="button-primary self-start">
          {state === "loading" ? t("loading") : t("button")}
        </button>
      ) : (
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1">
            <span className="font-semibold">{t("subject")}</span>
            <input
              ref={subjectField}
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
              className="rounded-md border border-edge p-2"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="font-semibold">{t("body")}</span>
            <textarea
              value={body}
              onChange={(event) => setBody(event.target.value)}
              rows={14}
              className="rounded-md border border-edge p-2 font-mono text-sm"
            />
          </label>
          <p data-testid="draft-source" className="text-sm text-muted">
            {t(`source.${draft.source}`)}
          </p>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={copy} className="button-secondary">
              {t("copy")}
            </button>
            <a href={mailto} className="button-secondary">
              {t("open")}
            </a>
          </div>
          <p className="text-sm">{t("nothingSent")}</p>
        </div>
      )}
      <p role="status" className="text-sm">
        {state === "copied" ? t("copied") : ""}
      </p>
      {state === "failed" && (
        <p role="alert" className="text-bad">
          {t("failed")}
        </p>
      )}
    </section>
  );
}
