"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { api, type CheckResult, type CheckStatus } from "@/api/client";

import { Progress } from "./Progress";
import { Result } from "./Result";

const POLL_MS = 1000; // the contract: "poll about once per second"
const RETRY_MS = 3000;

type View =
  | { kind: "running"; status: CheckStatus | null; offline: boolean }
  | { kind: "done"; result: CheckResult }
  | { kind: "failed"; status: CheckStatus }
  | { kind: "gone" };

export function CheckView({ id }: { id: string }) {
  const errors = useTranslations("errors");
  const [view, setView] = useState<View>({ kind: "running", status: null, offline: false });

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const params = { path: { check_id: id } };

    async function poll() {
      let next: View | null = null;
      try {
        const status = await api.GET("/v1/checks/{check_id}", { params, cache: "no-store" });
        if (status.response.status === 404) next = { kind: "gone" };
        else if (status.data?.status === "failed") next = { kind: "failed", status: status.data };
        else if (status.data?.status === "done") {
          const result = await api.GET("/v1/checks/{check_id}/result", { params, cache: "no-store" });
          if (result.data) next = { kind: "done", result: result.data };
        } else if (status.data) next = { kind: "running", status: status.data, offline: false };
      } catch {
        next = null; // the network or the server: say so and keep trying
      }
      if (stopped) return;
      if (next === null) {
        setView((now) => (now.kind === "running" ? { ...now, offline: true } : now));
        timer = setTimeout(poll, RETRY_MS);
        return;
      }
      setView(next);
      if (next.kind === "running") timer = setTimeout(poll, POLL_MS);
    }

    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id]);

  if (view.kind === "done") return <Result result={view.result} />;
  if (view.kind === "running") return <Progress status={view.status} offline={view.offline} />;
  return (
    <div className="flex flex-col items-start gap-4">
      <p role="alert" className="card border-bad bg-bad-bg text-bad">
        {view.kind === "gone"
          ? errors("not_found")
          : errors(view.status.error?.code === "validator_unavailable" ? "validator_unavailable" : "failed")}
      </p>
      <Link href="/" className="button-primary">
        {errors("newCheck")}
      </Link>
    </div>
  );
}
