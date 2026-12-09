"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, MessageCircle } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { useT } from "@/lib/i18n";
import type { Lead } from "@/lib/types";
import { cn } from "cn";
import { LeadStatusSelect } from "../lead-status-select";
import { ScoreMeter } from "../score";
import { CoverageDots, DomainLabel, OpportunityTag, WebsiteStateBadge } from "../website-status";
import { SORTS, type SortDir, type SortKey } from "./filters";
import { LeadActions } from "./lead-actions";

interface Selection {
  selected: Set<string>;
  onToggle: (id: string) => void;
}

/** Phones: compact cards with the fields needed to decide (state, score, contact). */
export function LeadCards({ items, selected, onToggle }: { items: Lead[] } & Selection) {
  const t = useT();
  return (
    <ul className="divide-y divide-ink-12/70 sm:hidden">
      {items.map((l) => (
        <li key={l.id} className={cn("flex gap-3 px-3 py-3", selected.has(l.id) && "bg-mint-18/70")}>
          <Checkbox aria-label={`${t("Zaznacz", "Select")} ${l.name}`} className="mt-0.5" checked={selected.has(l.id)} onCheckedChange={() => onToggle(l.id)} />
          <div className="min-w-0 flex-1">
            <div className="flex items-start justify-between gap-2">
              <Link href={`/leady/${l.id}`} className="min-w-0 font-semibold text-ink">
                <span className="block truncate">{l.name}</span>
                <span className="block truncate text-xs font-normal text-ink-70">{[l.city, l.industry].filter(Boolean).join(" · ")}</span>
              </Link>
              <span className="flex shrink-0 flex-col items-end gap-0.5">
                <ScoreMeter score={l.lead_score} band={l.lead_score_band} />
                <OpportunityTag type={l.opportunity_type} />
              </span>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <WebsiteStateBadge state={l.website_state} />
              <CoverageDots coverage={l.coverage} />
              {l.phone_display ? (
                <a href={`tel:${l.phone_e164}`} className="tnum text-xs text-ink">
                  {l.phone_display}
                </a>
              ) : (
                <span className="text-xs text-ink-70">{t("Brak telefonu", "No phone")}</span>
              )}
            </div>
            <div className="mt-1.5 flex items-center justify-between">
              <LeadStatusSelect lead={l} />
              <LeadActions lead={l} />
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}

function SortHeader({ k, sort, dir, onSort }: { k: SortKey; sort: SortKey; dir: SortDir; onSort: (k: SortKey) => void }) {
  const t = useT();
  const active = sort === k;
  return (
    <th className="px-3 py-2.5 text-left text-xs font-semibold text-ink-70" aria-sort={active ? (dir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => onSort(k)} className="inline-flex items-center gap-1 hover:text-ink">
        {t.x(SORTS[k])}
        {active && (dir === "desc" ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}
      </button>
    </th>
  );
}

function WebsiteCell({ l }: { l: Lead }) {
  return (
    <div className="flex min-w-0 flex-col items-start gap-1">
      <WebsiteStateBadge state={l.website_state} />
      <span className="flex max-w-full items-center gap-2">
        <CoverageDots coverage={l.coverage} />
        <DomainLabel url={l.website_url} dead={l.website_state.key === "dead"} />
      </span>
    </div>
  );
}

function LeadRow({ l, index, isSelected, isCursor, onToggle }: { l: Lead; index: number; isSelected: boolean; isCursor: boolean; onToggle: (id: string) => void }) {
  const t = useT();
  const router = useRouter();
  return (
    <tr
      id={`lead-row-${index}`}
      onClick={() => router.push(`/leady/${l.id}`)}
      className={cn(
        "group h-[60px] cursor-pointer border-b border-ink-12/70 transition-colors duration-100 last:border-b-0 hover:bg-mint-18/50",
        isSelected && "bg-mint-18/70",
        isCursor && "outline-2 -outline-offset-2 outline-green/40",
      )}
    >
      <td className="px-3" onClick={(e) => e.stopPropagation()}>
        <Checkbox aria-label={`${t("Zaznacz", "Select")} ${l.name}`} checked={isSelected} onCheckedChange={() => onToggle(l.id)} />
      </td>
      <td className="px-3">
        <Link href={`/leady/${l.id}`} onClick={(e) => e.stopPropagation()} className="block truncate font-semibold text-ink group-hover:text-green">
          {l.name}
        </Link>
        <span className="block truncate text-xs text-ink-70">
          {[l.city, l.industry].filter(Boolean).join(" · ")}
          {l.is_chain ? ` · ${t("sieć / marka", "chain / brand")}` : ""}
        </span>
      </td>
      <td className="px-3">
        <WebsiteCell l={l} />
      </td>
      <td className="px-3">
        {l.phone_display ? (
          <span className="flex items-center gap-1.5">
            <span className="tnum truncate text-ink">{l.phone_display}</span>
            {l.whatsapp_available && <MessageCircle className="size-3.5 shrink-0 text-ink-70" aria-label={t("Numer może mieć WhatsApp", "The number may have WhatsApp")} />}
          </span>
        ) : (
          <span className="text-xs text-ink-70">{Object.keys(l.socials ?? {}).length ? t("Tylko profil", "Profile only") : t("Brak kontaktu", "No contact")}</span>
        )}
      </td>
      <td className="px-3">
        <ScoreMeter score={l.lead_score} band={l.lead_score_band} />
        <OpportunityTag type={l.opportunity_type} className="mt-0.5 block pl-9" />
      </td>
      <td className="px-3" onClick={(e) => e.stopPropagation()}>
        <LeadStatusSelect lead={l} />
      </td>
      <td className="px-3" onClick={(e) => e.stopPropagation()}>
        <LeadActions lead={l} />
      </td>
    </tr>
  );
}

/** Desktop: sortable table with keyboard cursor and page-wide selection. */
export function LeadRowsTable({
  items,
  loading,
  selected,
  onToggle,
  onSelectPage,
  cursor,
  sort,
  dir,
  onSort,
}: {
  items: Lead[];
  loading: boolean;
  onSelectPage: (next: Set<string>) => void;
  cursor: number;
  sort: SortKey;
  dir: SortDir;
  onSort: (k: SortKey) => void;
} & Selection) {
  const t = useT();
  const allOnPage = items.length > 0 && items.every((l) => selected.has(l.id));
  return (
    <div className="relative hidden overflow-x-auto sm:block xl:overflow-visible">
      <table className="w-full min-w-[920px] table-fixed border-collapse text-sm">
        <colgroup>
          <col className="w-10" />
          <col />
          <col className="w-[228px]" />
          <col className="w-[190px]" />
          <col className="w-[124px]" />
          <col className="w-[158px]" />
          <col className="w-11" />
        </colgroup>
        <thead className="border-b border-ink-12 bg-paper xl:sticky xl:top-0 xl:z-10">
          <tr>
            <th className="w-10 px-3 py-2.5">
              <Checkbox
                aria-label={t("Zaznacz wszystkie na stronie", "Select all on this page")}
                checked={allOnPage}
                onCheckedChange={() => {
                  const next = new Set(selected);
                  items.forEach((l) => (allOnPage ? next.delete(l.id) : next.add(l.id)));
                  onSelectPage(next);
                }}
              />
            </th>
            <SortHeader k="name" sort={sort} dir={dir} onSort={onSort} />
            <th className="px-3 py-2.5 text-left text-xs font-semibold text-ink-70">{t("Strona", "Website")}</th>
            <th className="px-3 py-2.5 text-left text-xs font-semibold text-ink-70">{t("Kontakt", "Contact")}</th>
            <SortHeader k="score" sort={sort} dir={dir} onSort={onSort} />
            <th className="px-3 py-2.5 text-left text-xs font-semibold text-ink-70">Status</th>
            <th className="w-10 px-3 py-2.5">
              <span className="sr-only">{t("Akcje", "Actions")}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {loading &&
            Array.from({ length: 8 }).map((_, i) => (
              <tr key={i} className="h-[60px] border-b border-ink-12/70">
                <td colSpan={7} className="px-3">
                  <span className="block h-3 w-1/3 animate-pulse rounded bg-ink-12/70" />
                  <span className="mt-2 block h-2.5 w-1/5 animate-pulse rounded bg-ink-12/50" />
                </td>
              </tr>
            ))}
          {items.map((l, i) => (
            <LeadRow key={l.id} l={l} index={i} isSelected={selected.has(l.id)} isCursor={cursor === i} onToggle={onToggle} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
