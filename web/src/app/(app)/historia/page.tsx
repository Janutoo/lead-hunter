"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { JobStatusPill } from "@/components/jobs/job-progress";
import { PageHeader } from "@/components/shell/app-shell";
import { api } from "@/lib/api";
import { fmtDuration } from "@/lib/format";
import { useT, type Text } from "@/lib/i18n";
import type { Job, Paged } from "@/lib/types";

const KIND: Record<string, Text> = {
  manual: { pl: "Ręczne", en: "Manual" },
  smart: { pl: "Odkrywaj okazje", en: "Opportunities" },
  scheduled: { pl: "Automatyczne", en: "Scheduled" },
};

export default function Page() {
  const t = useT();
  const { data, isLoading } = useQuery({
    queryKey: ["jobs", "history"],
    queryFn: () => api<Paged<Job>>("/jobs?limit=100"),
    refetchInterval: 5000,
  });
  return (
    <div className="mx-auto max-w-[1280px]">
      <PageHeader
        title={t("Historia wyszukiwań", "Search history")}
        description={t(
          "Każde wyszukiwanie z listą faktycznie przetworzonych lokalizacji, źródeł i błędów.",
          "Every search with the locations, sources and errors actually processed.",
        )}
      />
      <div className="overflow-x-auto rounded-xl border border-ink-12 bg-white">
        <table className="w-full min-w-[900px] text-sm">
          <thead className="border-b border-ink-12 bg-paper/60 text-left text-xs text-ink-70">
            <tr>
              <th className="px-4 py-2.5 font-semibold">{t("Data", "Date")}</th>
              <th className="px-4 py-2.5 font-semibold">{t("Zakres", "Scope")}</th>
              <th className="px-4 py-2.5 font-semibold">{t("Tryb", "Mode")}</th>
              <th className="px-4 py-2.5 font-semibold">{t("Status", "Status")}</th>
              <th className="px-4 py-2.5 text-right font-semibold">{t("Firmy", "Businesses")}</th>
              <th className="px-4 py-2.5 text-right font-semibold">{t("Do działania", "Actionable")}</th>
              <th className="px-4 py-2.5 text-right font-semibold">{t("Czas", "Time")}</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((j) => (
              <tr key={j.id} className="border-b border-ink-12/70 last:border-b-0 hover:bg-mint-18/40">
                <td className="tnum px-4 py-3 whitespace-nowrap text-ink-70">{t.dateTime(j.created_at)}</td>
                <td className="max-w-[420px] px-4 py-3">
                  <Link href={`/historia/${j.id}`} className="block truncate font-semibold hover:text-green">
                    {j.country_label}: {j.location_labels.join(", ")}
                  </Link>
                  <span className="block truncate text-xs text-ink-70">{j.industry_labels.join(", ")}</span>
                </td>
                <td className="px-4 py-3 text-ink-70">{KIND[j.kind] ? t.x(KIND[j.kind]) : j.kind}</td>
                <td className="px-4 py-3"><JobStatusPill status={j.status} /></td>
                <td className="tnum px-4 py-3 text-right">{j.summary?.discovered !== undefined ? t.num(j.summary.discovered) : "–"}</td>
                <td className="tnum px-4 py-3 text-right font-semibold">{j.summary?.actionable_high !== undefined ? t.num(j.summary.actionable_high) : "–"}</td>
                <td className="tnum px-4 py-3 text-right text-ink-70">{fmtDuration(j.started_at, j.finished_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!isLoading && data?.items.length === 0 && (
          <p className="px-6 py-12 text-center text-sm text-ink-70">
            {t("Nie uruchomiono jeszcze żadnego wyszukiwania.", "No search has been run yet.")}
          </p>
        )}
      </div>
    </div>
  );
}
