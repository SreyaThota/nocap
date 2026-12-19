"use client";

import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type DragEvent as ReactDragEvent } from "react";

import { api } from "@/api/client";

const MAX_BYTES = 10 * 1024 * 1024; // the API's limit; checked here so a large file is not sent first
const ACCEPT = ".xml,.pdf,application/xml,text/xml,application/pdf";

type Refusal =
  | { code: "file_too_large" | "unsupported_type" | "oneAtATime" | "generic" }
  | { code: "rate_limited"; seconds: number };

function refusal(status: number, problem: unknown): Refusal {
  if (status === 413) return { code: "file_too_large" };
  if (status === 415) return { code: "unsupported_type" };
  if (status === 429) {
    const body = problem as { retry_after_seconds?: number } | undefined;
    return { code: "rate_limited", seconds: body?.retry_after_seconds ?? 60 };
  }
  return { code: "generic" };
}

export function UploadForm() {
  const t = useTranslations("upload");
  const errors = useTranslations("errors");
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refusal | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  // The input is switched off while a file is sent, which drops the keyboard's place: give it back.
  useEffect(() => {
    if (refused && !busy && document.activeElement === document.body) input.current?.focus();
  }, [refused, busy]);

  // A file dropped beside the box would otherwise replace the page with the file itself.
  useEffect(() => {
    const stay = (event: DragEvent) => event.preventDefault();
    window.addEventListener("dragover", stay);
    window.addEventListener("drop", stay);
    return () => {
      window.removeEventListener("dragover", stay);
      window.removeEventListener("drop", stay);
    };
  }, []);

  async function upload(files: File[]) {
    const [file] = files;
    if (!file || busy) return;
    if (files.length > 1) return setRefused({ code: "oneAtATime" });
    if (file.size > MAX_BYTES) return setRefused({ code: "file_too_large" });
    setRefused(null);
    setBusy(true);
    try {
      const { data, error, response } = await api.POST("/v1/checks", {
        body: { file: file.name },
        bodySerializer: () => {
          const form = new FormData();
          form.append("file", file);
          return form;
        },
      });
      if (data) return router.push(`/check/${data.id}`);
      setRefused(refusal(response.status, error));
    } catch {
      setRefused({ code: "generic" });
    }
    setBusy(false);
  }

  function drop(event: ReactDragEvent) {
    event.preventDefault();
    setOver(false);
    void upload(Array.from(event.dataTransfer.files));
  }

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={drop}
        data-testid="drop-zone"
        className={`flex flex-col items-center gap-3 rounded-xl border-2 border-dashed px-4 py-10 text-center ${
          over ? "border-accent bg-plain-bg" : "border-edge bg-surface"
        }`}
      >
        <p>{t("drop")}</p>
        {/* The real file input stays in the page for keyboards and screen readers; the label is its face. */}
        <input
          ref={input}
          id="file"
          type="file"
          accept={ACCEPT}
          disabled={busy}
          aria-describedby={refused ? "file-refused file-types" : "file-types"}
          className="peer sr-only"
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            event.target.value = ""; // so choosing the same file again counts
            void upload(files);
          }}
        />
        <label
          htmlFor="file"
          className="button-primary peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent peer-disabled:opacity-60"
        >
          {t("choose")}
        </label>
        <p id="file-types" className="text-sm text-muted">
          {t("types")}
        </p>
      </div>
      <p role="status" className="min-h-6 text-muted">
        {busy ? t("uploading") : ""}
      </p>
      {refused && (
        <p id="file-refused" role="alert" className="card border-bad bg-bad-bg text-bad">
          {refused.code === "oneAtATime"
            ? t("oneAtATime")
            : errors(refused.code, { seconds: refused.code === "rate_limited" ? refused.seconds : 0 })}
        </p>
      )}
    </div>
  );
}
