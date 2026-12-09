"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { JobProgress, useJob } from "@/components/jobs/job-progress";
import { LeadsTable } from "@/components/lead/leads-table";
import { useT } from "@/lib/i18n";

export default function Page() {
  const t = useT();
  const { id } = useParams<{ id: string }>();
  const { data: job } = useJob(id);
  const done = job && !["queued", "running", "cancelling"].includes(job.status);
  return (
    <div className="mx-auto max-w-[1400px] space-y-5">
      <Link href="/historia" className="inline-flex items-center gap-1.5 text-sm text-ink-70 hover:text-ink">
        <ArrowLeft className="size-4" /> {t("Historia wyszukiwań", "Search history")}
      </Link>
      <JobProgress jobId={id} />
      {done && (
        <>
          <h2 className="text-base font-bold">{t("Wyniki", "Results")}</h2>
          <LeadsTable jobId={id} initial={{ view: "all", include_chains: true }} />
        </>
      )}
      {job?.events && job.events.length > 0 && (
        <details className="rounded-xl border border-ink-12 bg-white">
          <summary className="cursor-pointer px-5 py-3.5 font-bold">{t("Dziennik zadania", "Job log")}</summary>
          <ol className="max-h-96 overflow-y-auto px-5 pb-4 text-sm">
            {job.events.map((e, i) => (
              <li key={i} className="grid grid-cols-[110px_1fr] gap-3 border-b border-ink-12/60 py-1.5 last:border-b-0">
                <span className="tnum text-xs text-ink-70">{t.dateTime(e.ts)}</span>
                <span className={e.level === "error" ? "text-error" : e.level === "warning" ? "text-review" : ""}>{e.message}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
