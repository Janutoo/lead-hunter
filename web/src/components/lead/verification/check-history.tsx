"use client";

import { hostOf } from "@/lib/format";
import { useT } from "@/lib/i18n";
import type { LeadDetail } from "@/lib/types";
import { METHOD, OUTCOME } from "./labels";

/** Collapsible log of every website check for this lead. */
export function CheckHistory({ lead }: { lead: LeadDetail }) {
  const t = useT();
  if (lead.website_checks.length === 0) return null;
  return (
    <details className="border-t border-ink-12 px-5 py-3">
      <summary className="cursor-pointer text-sm font-semibold">
        {t("Historia sprawdzeń", "Check history")} ({lead.website_checks.length}) · {t("ostatnie", "last")} {t.dateTime(lead.website_checked_at)}
      </summary>
      <ul className="mt-2 divide-y divide-ink-12/70 text-xs">
        {lead.website_checks
          .filter((c) => c.outcome !== "no_dns")
          .map((c, i) => (
            <li key={i} className="grid grid-cols-[130px_minmax(0,1fr)_auto] gap-2 py-1.5">
              <span className="text-ink-70">{METHOD[c.method] ? t.x(METHOD[c.method]) : c.method}</span>
              <span className="truncate">
                {c.url ? hostOf(c.url) : "–"}
                {c.title ? <span className="text-ink-70"> · {c.title}</span> : null}
              </span>
              <span className={c.outcome === "verified" ? "font-semibold text-green" : "text-ink-70"}>
                {OUTCOME[c.outcome] ? t.x(OUTCOME[c.outcome]) : c.outcome}
              </span>
            </li>
          ))}
      </ul>
      <p className="mt-1 text-[11px] text-ink-70">{t("Domeny, które nie istnieją, są pominięte na liście.", "Domains that do not exist are left out of the list.")}</p>
    </details>
  );
}
