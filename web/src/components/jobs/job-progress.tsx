"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Circle, CircleSlash, Loader2, RotateCw, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, post } from "@/lib/api";
import { fmtDuration } from "@/lib/format";
import { useT, type Text } from "@/lib/i18n";
import type { Job } from "@/lib/types";
import { cn } from "cn";

const ACTIVE = new Set(["queued", "running", "cancelling"]);

const PHASES: { key: string; label: Text }[] = [
  { key: "discovery", label: { pl: "Pobieranie firm", en: "Fetching businesses" } },
  { key: "verification", label: { pl: "Weryfikacja stron", en: "Checking websites" } },
  { key: "scoring", label: { pl: "Ocena leadów", en: "Scoring leads" } },
];

const STATUS: Record<Job["status"], Text> = {
  queued: { pl: "W kolejce", en: "Queued" },
  running: { pl: "W toku", en: "Running" },
  cancelling: { pl: "Anulowanie…", en: "Cancelling…" },
  cancelled: { pl: "Anulowane", en: "Cancelled" },
  completed: { pl: "Zakończone", en: "Completed" },
  partial: { pl: "Zakończone częściowo", en: "Partly completed" },
  failed: { pl: "Błąd", en: "Failed" },
};

export function JobStatusPill({ status }: { status: Job["status"] }) {
  const t = useT();
  const tone =
    status === "completed"
      ? "bg-mint-18 text-green"
      : status === "partial"
        ? "bg-review-bg text-review"
        : status === "failed"
          ? "bg-error-bg text-error"
          : ACTIVE.has(status)
            ? "bg-ink text-white"
            : "bg-paper text-ink-70";
  return (
    <span className={cn("inline-flex h-6 items-center gap-1.5 rounded-md px-2 text-xs font-semibold", tone)}>
      {ACTIVE.has(status) && <Loader2 className="size-3 animate-spin" />}
      {t.x(STATUS[status])}
    </span>
  );
}

function Counter({ label, value, hint }: { label: string; value: number | undefined; hint?: string }) {
  const t = useT();
  return (
    <div className="min-w-0">
      <dt className="text-xs text-ink-70">{label}</dt>
      <dd className="tnum mt-0.5 text-lg font-bold text-ink" title={hint}>
        {t.num(value ?? 0)}
      </dd>
    </div>
  );
}

export function useJob(jobId: string | null) {
  return useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api<Job>(`/jobs/${jobId}`),
    enabled: !!jobId,
    refetchInterval: (q) => (q.state.data && !ACTIVE.has(q.state.data.status) ? false : 1000),
  });
}

export function JobProgress({ jobId, onDone }: { jobId: string; onDone?: (job: Job) => void }) {
  const t = useT();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: job } = useJob(jobId);
  const notified = useRef(false);
  useEffect(() => {
    if (job && !ACTIVE.has(job.status) && !notified.current) {
      notified.current = true;
      onDone?.(job);
    }
  }, [job, onDone]);
  const cancel = useMutation({
    mutationFn: () => post<Job>(`/jobs/${jobId}/cancel`),
    onSuccess: () => {
      toast.message(t("Wysłano prośbę o anulowanie", "Cancellation requested"));
      qc.invalidateQueries({ queryKey: ["job", jobId] });
    },
  });
  const resume = useMutation({
    mutationFn: () => post<Job>(`/jobs/${jobId}/resume`),
    onSuccess: (j) => {
      toast.success(t("Wznowiono dla nieprzetworzonych lokalizacji", "Resumed for the remaining locations"));
      router.push(`/historia/${j.id}`);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  if (!job) {
    return <div className="h-40 animate-pulse rounded-xl border border-ink-12 bg-white" />;
  }
  const c = job.counters ?? {};
  const active = ACTIVE.has(job.status);
  const phaseIdx = PHASES.findIndex((p) => p.key === job.phase);
  const done = !active;
  const s = job.summary;
  const errors = (job.events ?? []).filter((e) => e.level !== "info");

  return (
    <section className="rounded-xl border border-ink-12 bg-white" aria-live="polite">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-12 px-5 py-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <JobStatusPill status={job.status} />
            <span className="tnum text-xs text-ink-70">{fmtDuration(job.started_at, job.finished_at)}</span>
          </div>
          <p className="mt-1.5 truncate font-semibold">
            {job.country_label}: {job.location_labels.join(", ")} · {job.industry_labels.join(", ")}
          </p>
        </div>
        <div className="flex gap-2">
          {active && job.status !== "cancelling" && (
            <Button variant="outline" size="sm" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
              <X className="size-3.5" /> {t("Anuluj", "Cancel")}
            </Button>
          )}
          {(job.status === "cancelled" || job.status === "partial") && (
            <Button variant="outline" size="sm" onClick={() => resume.mutate()} disabled={resume.isPending}>
              <RotateCw className="size-3.5" /> {t("Wznów pozostałe", "Resume the rest")}
            </Button>
          )}
        </div>
      </header>

      {active && (
        <div className="border-b border-ink-12 px-5 py-4">
          <ol className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
            {PHASES.map((p, i) => {
              const state = i < phaseIdx ? "done" : i === phaseIdx ? "now" : "next";
              return (
                <li key={p.key} className={cn("flex items-center gap-2", state === "next" && "text-ink-70")}>
                  {state === "done" ? (
                    <Check className="size-4 text-green" />
                  ) : state === "now" ? (
                    <Loader2 className="size-4 animate-spin text-green" />
                  ) : (
                    <Circle className="size-4 text-ink-12" />
                  )}
                  <span className={cn(state === "now" && "font-semibold")}>{t.x(p.label)}</span>
                </li>
              );
            })}
          </ol>
          <p className="mt-3 text-sm text-ink-70">
            {job.status === "queued"
              ? t("Czeka na rozpoczęcie (zadania wykonywane są pojedynczo).", "Waiting to start (jobs run one at a time).")
              : [job.current_location, job.current_provider].filter(Boolean).join(" · ")}
            {job.phase === "verification" && c.to_verify
              ? ` · ${t(`${c.verified ?? 0} z ${c.to_verify} firm`, `${c.verified ?? 0} of ${c.to_verify} businesses`)}`
              : ""}
          </p>
          {job.phase === "verification" && c.to_verify ? (
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-ink-12">
              <div
                className="h-full rounded-full bg-green transition-[width] duration-500"
                style={{ width: `${Math.round(((c.verified ?? 0) / c.to_verify) * 100)}%` }}
              />
            </div>
          ) : null}
        </div>
      )}

      <dl className="grid grid-cols-2 gap-x-6 gap-y-4 px-5 py-4 sm:grid-cols-3 lg:grid-cols-6">
        {done && s?.discovered !== undefined ? (
          <>
            <Counter
              label={t("Leady do działania", "Actionable leads")}
              value={s.actionable_high}
              hint={t("Wynik 70+, kontakt, bez strony", "Score 70+, has contact, no website")}
            />
            <Counter label={t("Bez odnalezionej strony", "No website found")} value={s.no_site_discovered} />
            <Counter label={t("Do ręcznej weryfikacji", "To verify manually")} value={s.needs_review} />
            <Counter label={t("Z telefonem", "With phone")} value={s.valid_phone} />
            <Counter label={t("Ze stroną", "With website")} value={s.website_verified} />
            <Counter label={t("Duplikaty scalone", "Duplicates merged")} value={s.duplicates_merged ?? c.duplicates_merged} />
          </>
        ) : (
          <>
            <Counter label={t("Znalezione rekordy", "Records found")} value={c.found} />
            <Counter label={t("Przetworzone", "Processed")} value={c.processed} />
            <Counter label={t("Nowe firmy", "New businesses")} value={c.new} />
            <Counter label={t("Duplikaty pominięte", "Duplicates skipped")} value={c.duplicates_merged} />
            <Counter label={t("Strony sprawdzone", "Websites checked")} value={c.verified} />
            <Counter label={t("Błędy", "Errors")} value={c.errors} />
          </>
        )}
      </dl>

      {done && s?.discovered !== undefined && (
        <p className="border-t border-ink-12 px-5 py-3 text-sm text-ink-70">
          {t("Znaleziono", "Found")} {t.num(s.unique_found ?? s.discovered)}{" "}
          {t.plural(s.unique_found ?? s.discovered, ["unikalną firmę", "unikalne firmy", "unikalnych firm"], ["unique business", "unique businesses"])}
          {s.not_selected
            ? t(
                `, z czego ${t.num(s.discovered)} najbardziej obiecujących zweryfikowano (limit wyników)`,
                `, of which the ${t.num(s.discovered)} most promising were verified (result limit)`,
              )
            : ""}
          .{" "}
          {t("Nowych w bazie", "New in the database")}: {t.num(s.new ?? 0)}.{" "}
          {t("Opinie: brak danych w aktywnych źródłach.", "Reviews: no data in the active sources.")}
        </p>
      )}

      {(job.units?.length ?? 0) > 0 && (
        <details className="border-t border-ink-12" open={active || errors.length > 0}>
          <summary className="cursor-pointer px-5 py-3 text-sm font-semibold">
            {t("Przetworzone lokalizacje i źródła", "Processed locations and sources")} ({job.units!.filter((u) => u.status === "completed").length}/
            {job.units!.length})
          </summary>
          <ul className="divide-y divide-ink-12/70 px-5 pb-3 text-sm">
            {job.units!.map((u, i) => (
              <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                {u.status === "completed" ? (
                  <Check className="size-4 text-green" />
                ) : u.status === "failed" ? (
                  <AlertTriangle className="size-4 text-error" />
                ) : u.status === "skipped" ? (
                  <CircleSlash className="size-4 text-ink-70" />
                ) : (
                  <Loader2 className="size-4 animate-spin text-ink-70" />
                )}
                <span className="font-medium">{u.location}</span>
                <span className="text-ink-70">{u.industry}</span>
                <span className="text-ink-70">{u.provider === "osm" ? "OpenStreetMap" : "Overture"}</span>
                <span className="tnum ml-auto text-ink-70">
                  {u.status === "completed" ? t(`${u.found} rekordów, ${u.new} nowych`, `${u.found} records, ${u.new} new`) : (u.note ?? "")}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {errors.length > 0 && (
        <div className="border-t border-ink-12 bg-error-bg/50 px-5 py-3 text-sm">
          {errors.slice(-4).map((e, i) => (
            <p key={i} className={e.level === "error" ? "text-error" : "text-review"}>
              {e.message}
            </p>
          ))}
        </div>
      )}
      {job.error && <p className="border-t border-ink-12 px-5 py-3 text-sm text-error">{job.error}</p>}
      {done && (
        <div className="border-t border-ink-12 px-5 py-3 text-sm">
          <Link href={`/historia/${job.id}`} className="font-semibold text-green hover:underline">
            {t("Szczegóły wyszukiwania i dziennik", "Search details and log")}
          </Link>
        </div>
      )}
    </section>
  );
}
