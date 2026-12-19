"use client";

import { useTranslations } from "next-intl";

import type { CheckStatus } from "@/api/client";

import { CheckIcon, CircleIcon, CrossIcon, DashIcon, SpinnerIcon } from "./Icons";

const STEPS = ["read", "validate", "explain"] as const;

function StepIcon({ state }: { state: "pending" | "active" | "done" | "skipped" | "failed" }) {
  if (state === "active") return <SpinnerIcon />;
  if (state === "done") return <CheckIcon />;
  if (state === "failed") return <CrossIcon />;
  if (state === "skipped") return <DashIcon />;
  return <CircleIcon />;
}

export function Progress({ status, offline }: { status: CheckStatus | null; offline: boolean }) {
  const t = useTranslations("progress");
  const errors = useTranslations("errors");
  const states = STEPS.map((key, index) => ({ key, state: status?.steps[index]?.state ?? "pending" }));
  const active = states.find((step) => step.state === "active");
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold">{t("title")}</h1>
        {status && <p className="mt-1 text-muted">{status.file.name}</p>}
      </div>
      <ol className="card flex flex-col gap-3">
        {states.map(({ key, state }) => (
          <li
            key={key}
            data-state={state}
            aria-current={state === "active" ? "step" : undefined}
            className={`flex items-center gap-3 ${state === "active" ? "font-semibold text-accent" : "text-ink"}`}
          >
            <StepIcon state={state} />
            <span className="flex-1">{t(`steps.${key}`)}</span>
            <span className="text-sm text-muted">{t(`states.${state}`)}</span>
          </li>
        ))}
      </ol>
      <p role="status" className="min-h-6 text-muted">
        {offline ? errors("offline") : active ? `${t(`steps.${active.key}`)}: ${t("states.active")}` : t("waiting")}
      </p>
    </div>
  );
}
