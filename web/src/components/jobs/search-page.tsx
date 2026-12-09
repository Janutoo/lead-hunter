"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { JobProgress } from "@/components/jobs/job-progress";
import { SearchForm, WEBSITE_FILTERS, type WebsiteFilter } from "@/components/jobs/search-form";
import { LeadsTable } from "@/components/lead/leads-table";
import { PageHeader } from "@/components/shell/app-shell";
import { useT } from "@/lib/i18n";

export function SearchPage({ smart }: { smart: boolean }) {
  const t = useT();
  const router = useRouter();
  const params = useSearchParams();
  const jobId = params.get("job");
  const wf = (params.get("wf") as WebsiteFilter) ?? "no_site";
  const [finishedJob, setFinishedJob] = useState<string | null>(null);
  const statuses = WEBSITE_FILTERS.find((w) => w.key === wf)?.statuses ?? [];

  return (
    <div className="mx-auto max-w-[1400px] space-y-6">
      <PageHeader
        title={smart ? t("Odkrywaj okazje", "Find opportunities") : t("Znajdź leady", "Find leads")}
        description={
          smart
            ? t(
                "Przeszukuje kolejne miejscowości jedna po drugiej, pomija sprawdzone niedawno i łączy wyniki w jeden ranking.",
                "Searches towns one after another, skips recently checked ones and merges the results into one ranking.",
              )
            : t(
                "Wyszukaj prawdziwe firmy w wybranych miastach. Dane z OpenStreetMap i Overture Maps, strony sprawdzane automatycznie.",
                "Find real businesses in the chosen cities. Data from OpenStreetMap and Overture Maps, websites checked automatically.",
              )
        }
      />
      <SearchForm
        smart={smart}
        onStarted={(job, websiteFilter) => {
          setFinishedJob(null);
          router.push(`?job=${job.id}&wf=${websiteFilter}`);
        }}
      />
      {jobId && (
        <>
          <JobProgress key={jobId} jobId={jobId} onDone={(j) => setFinishedJob(j.id)} />
          {finishedJob === jobId && (
            <div className="space-y-3">
              <h2 className="text-base font-bold">{t("Wyniki tego wyszukiwania", "Results of this search")}</h2>
              <LeadsTable
                key={`${jobId}-${wf}`}
                jobId={jobId}
                initial={{ view: "all", website_status: statuses, include_chains: true }}
              />
            </div>
          )}
        </>
      )}
    </div>
  );
}

