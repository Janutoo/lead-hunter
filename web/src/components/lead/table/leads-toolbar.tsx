"use client";

import { Download, Search, X } from "lucide-react";
import type { Ref } from "react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { useCatalog } from "@/hooks/use-catalog";
import { useT, type Translator } from "@/lib/i18n";
import { cn } from "cn";
import { LEAD_STATUSES } from "../lead-status-select";
import { FilterMenu } from "./filter-menu";
import {
  CHECKED_OPTIONS,
  EMPTY_FILTERS,
  OPPORTUNITY_OPTIONS,
  PHONE_OPTIONS,
  SCORE_OPTIONS,
  STATE_OPTIONS,
  VIEWS,
  type LeadFilterState,
  type Option,
  type View,
} from "./filters";

type Choice = { key: string; label: string };
type ArrayKey = "city" | "industry" | "website_state" | "website_status" | "opportunity" | "lead_status";

const labelOf = (opts: Choice[], k: string) => opts.find((o) => o.key === k)?.label ?? k;
const localize = (t: Translator, opts: Option[]): Choice[] => opts.map((o) => ({ key: o.key, label: t.x(o.label) }));

function useFilterOptions(country: string) {
  const t = useT();
  const { data: catalog } = useCatalog();
  return {
    state: localize(t, STATE_OPTIONS),
    opportunity: localize(t, OPPORTUNITY_OPTIONS),
    score: localize(t, SCORE_OPTIONS),
    phone: localize(t, PHONE_OPTIONS),
    checked: localize(t, CHECKED_OPTIONS),
    country: catalog?.countries.map((c) => ({ key: c.code, label: c.name })) ?? [],
    city:
      catalog?.countries
        .filter((c) => !country || c.code === country)
        .flatMap((c) => c.locations.map((l) => ({ key: l.key, label: l.name }))) ?? [],
    industry: catalog?.industry_groups.flatMap((g) => g.industries.map((i) => ({ key: i.key, label: i.label }))) ?? [],
    status: localize(t, LEAD_STATUSES),
    rawStatus: (catalog?.website_statuses ?? []).map((s) => ({ key: s.key, label: s.label })),
    sheets: catalog?.capabilities.sheets ?? false,
  };
}

/** Removable chips, one per active filter value. */
function FilterChips({
  f,
  options,
  onChange,
  onPatch,
}: {
  f: LeadFilterState;
  options: ReturnType<typeof useFilterOptions>;
  onChange: <K extends keyof LeadFilterState>(k: K, v: LeadFilterState[K]) => void;
  onPatch: (update: (prev: LeadFilterState) => LeadFilterState) => void;
}) {
  const t = useT();
  const many = (k: ArrayKey, opts: Choice[]) =>
    f[k].map((c) => ({ key: `${k}-${c}`, label: labelOf(opts, c), clear: () => onChange(k, f[k].filter((x) => x !== c)) }));
  const one = (k: "min_score" | "has_phone" | "checked", opts: Choice[]) =>
    f[k] ? [{ key: k, label: labelOf(opts, f[k]), clear: () => onChange(k, "") }] : [];
  const chips = [
    ...(f.country ? [{ key: "country", label: labelOf(options.country, f.country), clear: () => onPatch((p) => ({ ...p, country: "", city: [] })) }] : []),
    ...many("city", options.city),
    ...many("industry", options.industry),
    ...many("website_state", options.state),
    ...many("website_status", options.rawStatus),
    ...many("opportunity", options.opportunity),
    ...many("lead_status", options.status),
    ...one("min_score", options.score),
    ...one("has_phone", options.phone),
    ...one("checked", options.checked),
  ];
  if (!chips.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {chips.map((c) => (
        <button
          key={c.key}
          type="button"
          onClick={c.clear}
          className="inline-flex h-6 items-center gap-1 rounded-md bg-paper px-2 text-xs text-ink ring-1 ring-ink-12 hover:bg-ink-12/60"
          aria-label={`${t("Usuń filtr", "Remove filter")} ${c.label}`}
        >
          {c.label} <X className="size-3 text-ink-70" />
        </button>
      ))}
      <button
        type="button"
        className="h-6 px-1.5 text-xs font-semibold text-green hover:underline"
        onClick={() => onPatch((p) => ({ ...EMPTY_FILTERS, view: p.view, include_chains: p.include_chains }))}
      >
        {t("Wyczyść", "Clear")}
      </button>
    </div>
  );
}

function ViewTabs({ view, onView }: { view: View; onView: (v: View) => void }) {
  const t = useT();
  return (
    <nav className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-ink-12 px-3 pt-2" aria-label={t("Widoki", "Views")}>
      {VIEWS.map((v) => (
        <button
          key={v.key}
          type="button"
          title={t.x(v.hint)}
          aria-current={view === v.key ? "page" : undefined}
          onClick={() => onView(v.key)}
          className={cn(
            "-mb-px h-9 shrink-0 border-b-2 px-3 text-sm font-semibold transition-colors duration-150",
            view === v.key ? "border-green text-ink" : "border-transparent text-ink-70 hover:text-ink",
          )}
        >
          {t.x(v.label)}
        </button>
      ))}
    </nav>
  );
}

/** Views, search, filter menus, export menu and active-filter chips above the lead list. */
export function LeadsToolbar({
  f,
  jobId,
  total,
  loading,
  searchRef,
  onChange,
  onPatch,
  onView,
  onExport,
  onSheets,
}: {
  f: LeadFilterState;
  jobId?: string;
  total: number;
  loading: boolean;
  searchRef: Ref<HTMLInputElement>;
  onChange: <K extends keyof LeadFilterState>(k: K, v: LeadFilterState[K]) => void;
  onPatch: (update: (prev: LeadFilterState) => LeadFilterState) => void;
  onView: (v: View) => void;
  onExport: (format: "xlsx" | "csv") => void;
  onSheets: () => void;
}) {
  const t = useT();
  const options = useFilterOptions(f.country);
  const viewInfo = VIEWS.find((v) => v.key === f.view);

  return (
    <div className="border-b border-ink-12">
      {!jobId && <ViewTabs view={f.view} onView={onView} />}
      <div className="flex flex-col gap-2.5 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-70" />
            <Input
              ref={searchRef}
              value={f.q}
              onChange={(e) => onChange("q", e.target.value)}
              placeholder={t("Szukaj firmy, adresu, telefonu", "Search business, address, phone")}
              aria-label={t("Szukaj w leadach", "Search leads")}
              className="h-8 bg-white pr-8 pl-8 text-sm"
            />
            <kbd className="pointer-events-none absolute top-1/2 right-2 hidden -translate-y-1/2 rounded border border-ink-12 px-1 text-[10px] text-ink-70 sm:block">
              /
            </kbd>
          </div>
          <div className="flex gap-2 overflow-x-auto pb-0.5 sm:flex-wrap sm:overflow-visible sm:pb-0">
            {!jobId && (
              <FilterMenu
                label={t("Kraj", "Country")}
                single
                options={options.country}
                value={f.country ? [f.country] : []}
                onChange={(v) => onPatch((p) => ({ ...p, country: v[0] ?? "", city: [] }))}
              />
            )}
            {!jobId && <FilterMenu label={t("Miasto", "City")} options={options.city} value={f.city} onChange={(v) => onChange("city", v)} />}
            <FilterMenu label={t("Branża", "Industry")} options={options.industry} value={f.industry} onChange={(v) => onChange("industry", v)} />
            <FilterMenu label={t("Strona", "Website")} options={options.state} value={f.website_state} onChange={(v) => onChange("website_state", v)} />
            <FilterMenu label={t("Szansa", "Opportunity")} options={options.opportunity} value={f.opportunity} onChange={(v) => onChange("opportunity", v)} />
            <FilterMenu
              label={t("Weryfikacja", "Verification")}
              single
              options={options.checked}
              value={f.checked ? [f.checked] : []}
              onChange={(v) => onChange("checked", (v[0] ?? "") as LeadFilterState["checked"])}
            />
            <FilterMenu label={t("Potencjał", "Potential")} single options={options.score} value={f.min_score ? [f.min_score] : []} onChange={(v) => onChange("min_score", v[0] ?? "")} />
            <FilterMenu
              label={t("Telefon", "Phone")}
              single
              options={options.phone}
              value={f.has_phone ? [f.has_phone] : []}
              onChange={(v) => onChange("has_phone", (v[0] ?? "") as LeadFilterState["has_phone"])}
            />
            <FilterMenu label={t("Status", "Status")} options={options.status} value={f.lead_status} onChange={(v) => onChange("lead_status", v)} />
          </div>
          <div className="ml-auto flex items-center gap-2">
            <DropdownMenu>
              <DropdownMenuTrigger className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-ink-12 bg-white px-2.5 text-xs font-semibold text-ink hover:bg-paper">
                <Download className="size-3.5" /> {t("Eksport", "Export")}
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60">
                <DropdownMenuItem onClick={() => onExport("xlsx")}>
                  {t("Wyniki do Excela", "Results to Excel")} ({t.num(total)})
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => onExport("csv")}>{t("Wyniki do CSV", "Results to CSV")}</DropdownMenuItem>
                {options.sheets && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem onClick={onSheets}>{t("Synchronizuj z Google Sheets", "Sync with Google Sheets")}</DropdownMenuItem>
                  </>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
        <FilterChips f={f} options={options} onChange={onChange} onPatch={onPatch} />
        <p className="tnum text-xs text-ink-70">
          {loading ? t("Ładowanie…", "Loading…") : `${t.num(total)} ${t.plural(total, ["firma", "firmy", "firm"], ["business", "businesses"])}`}
          {viewInfo && !jobId && ` · ${t.x(viewInfo.hint)}`}
        </p>
      </div>
    </div>
  );
}
