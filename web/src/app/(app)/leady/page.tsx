"use client";

import { Suspense } from "react";
import { LeadsTable } from "@/components/lead/leads-table";
import { PageHeader } from "@/components/shell/app-shell";
import { useT } from "@/lib/i18n";

export default function Page() {
  const t = useT();
  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        title={t("Baza leadów", "Lead database")}
        description={t(
          "„Do kontaktu” to firmy bez działającej strony, z kontaktem i wynikiem 70+. „Do weryfikacji” to firmy, których stronę trzeba sprawdzić przed kontaktem.",
          "“To contact” are businesses with no working website, with contact details and a score of 70+. “To verify” are businesses whose website must be checked before contacting.",
        )}
      />
      <Suspense fallback={<div className="h-96 animate-pulse rounded-xl border border-ink-12 bg-white" />}>
        <LeadsTable syncUrl />
      </Suspense>
    </div>
  );
}
