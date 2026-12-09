"use client";

import { useMutation } from "@tanstack/react-query";
import { Info, Loader2, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useCatalog } from "@/hooks/use-catalog";
import { post } from "@/lib/api";
import { useT, type Text } from "@/lib/i18n";
import type { Job } from "@/lib/types";
import { cn } from "cn";

export type WebsiteFilter = "all" | "no_site" | "social" | "review";

export const WEBSITE_FILTERS: { key: WebsiteFilter; label: Text; statuses: string[] }[] = [
  {
    key: "no_site",
    label: { pl: "Bez odnalezionej strony", en: "No website found" },
    statuses: ["NO_WEBSITE_DISCOVERED", "SOCIAL_MEDIA_ONLY", "DIRECTORY_ONLY", "WEBSITE_NEEDS_REVIEW"],
  },
  { key: "social", label: { pl: "Tylko social media", en: "Social media only" }, statuses: ["SOCIAL_MEDIA_ONLY"] },
  { key: "review", label: { pl: "Do ręcznej weryfikacji", en: "To verify manually" }, statuses: ["WEBSITE_NEEDS_REVIEW"] },
  { key: "all", label: { pl: "Wszystkie (także ze stroną)", en: "All (also with a website)" }, statuses: [] },
];

function Chip({
  active,
  children,
  onClick,
  title,
}: {
  active: boolean;
  children: React.ReactNode;
  onClick: () => void;
  title?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      title={title}
      className={cn(
        "h-8 rounded-lg border px-3 text-[13px] font-medium transition-colors",
        active
          ? "border-green bg-green text-white"
          : "border-ink-12 bg-white text-ink hover:border-green/40 hover:bg-mint-18",
      )}
    >
      {children}
    </button>
  );
}

export function SearchForm({
  onStarted,
  smart = false,
}: {
  onStarted: (job: Job, websiteFilter: WebsiteFilter) => void;
  smart?: boolean;
}) {
  const t = useT();
  const { data: catalog } = useCatalog();
  const [country, setCountry] = useState("PL");
  const [region, setRegion] = useState("");
  const [cities, setCities] = useState<string[]>([]);
  const [industries, setIndustries] = useState<string[]>(["restaurants"]);
  const [websiteFilter, setWebsiteFilter] = useState<WebsiteFilter>("no_site");
  const [maxResults, setMaxResults] = useState("100");
  const [radius, setRadius] = useState("");
  const [force, setForce] = useState(false);

  const countryObj = catalog?.countries.find((c) => c.code === country);
  const regions = useMemo(
    () => [...new Set((countryObj?.locations ?? []).map((l) => l.region).filter((r): r is string => !!r))].sort((a, b) => a.localeCompare(b, t.lang)),
    [countryObj, t.lang],
  );
  const locations = useMemo(
    () => (countryObj?.locations ?? []).filter((l) => l.region === region).sort((a, b) => a.name.localeCompare(b.name, t.lang)),
    [countryObj, region, t.lang],
  );

  const start = useMutation({
    mutationFn: () =>
      post<Job>("/jobs", {
        country,
        // Smart mode with no city picked = every city in the chosen voivodeship.
        locations: smart && cities.length === 0 ? locations.map((l) => l.key) : cities,
        industries,
        max_results: Number(maxResults) || 100,
        radius_m: radius ? Number(radius) : null,
        smart,
        force_refresh: force,
      }),
    onSuccess: (job) => onStarted(job, websiteFilter),
    onError: (e: Error) => toast.error(e.message),
  });

  const toggle = (list: string[], set: (v: string[]) => void, key: string) =>
    set(list.includes(key) ? list.filter((x) => x !== key) : [...list, key]);

  const canSubmit = industries.length > 0 && !!region && (smart || cities.length > 0) && !start.isPending;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (canSubmit) start.mutate();
      }}
      className="rounded-xl border border-ink-12 bg-white"
    >
      <div className="grid grid-cols-1 gap-6 p-5 lg:grid-cols-[220px_1fr]">
        <div className="space-y-1.5">
          <Label htmlFor="country">{t("Kraj", "Country")}</Label>
          <select
            id="country"
            value={country}
            onChange={(e) => {
              const code = e.target.value;
              setCountry(code);
              setRegion("");
              setCities([]);
            }}
            className="h-10 w-full rounded-lg border border-ink-12 bg-white px-3 text-sm font-medium"
          >
            {catalog?.countries.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name} {c.locations.length === 0 ? t("(brak miast)", "(no cities)") : ""}
              </option>
            ))}
          </select>
          {countryObj?.legal_note === "pl_pke" && (
            <p className="text-xs leading-relaxed text-ink-70">
              {t(
                "Kontakt marketingowy z polskimi firmami przez telefon i komunikatory wymaga ich wcześniejszej zgody (Prawo komunikacji elektronicznej, art. 398).",
                "Marketing contact with Polish businesses by phone or messenger needs their prior consent (Electronic Communications Law, art. 398).",
              )}
            </p>
          )}
        </div>

        <div className="min-w-0 space-y-3">
          <div className="max-w-sm space-y-1.5">
            <Label htmlFor="region">{t("Województwo", "Voivodeship (region)")}</Label>
            <select
              id="region"
              value={region}
              onChange={(e) => {
                setRegion(e.target.value);
                setCities([]);
              }}
              className="h-10 w-full rounded-lg border border-ink-12 bg-white px-3 text-sm font-medium"
            >
              <option value="">{t("Wybierz województwo…", "Choose a voivodeship…")}</option>
              {regions.map((r) => (
                <option key={r} value={r}>
                  {r.replace(/^województwo /, "")}
                </option>
              ))}
            </select>
          </div>
          {region && (
            <fieldset className="min-w-0">
              <legend className="mb-1.5 text-sm font-medium">
                {smart ? t("Miasta (bez wyboru: wszystkie w województwie, po kolei)", "Cities (none picked: every city in the voivodeship, one by one)") : t("Miasta", "Cities")}
              </legend>
              <div className="flex flex-wrap gap-1.5">
                {locations.map((l) => (
                  <Chip key={l.key} active={cities.includes(l.key)} onClick={() => toggle(cities, setCities, l.key)}>
                    {l.name}
                  </Chip>
                ))}
              </div>
              {smart && cities.length === 0 && (
                <p className="mt-2 text-xs text-ink-70">
                  {t(
                    `Nie wybrano miasta: przeszukam wszystkie ${locations.length} w województwie, pomijając sprawdzone w ostatnich 14 dniach.`,
                    `No city picked: all ${locations.length} in the voivodeship will be searched, skipping those checked in the last 14 days.`,
                  )}
                </p>
              )}
            </fieldset>
          )}
        </div>

        <div className="space-y-1.5 lg:col-start-1">
          <span className="text-sm font-medium">{t("Branża", "Industry")}</span>
          <p className="text-xs text-ink-70">{t("Można wybrać kilka.", "You can pick several.")}</p>
        </div>
        <div className="space-y-3">
          {catalog?.industry_groups.map((g) => (
            <div key={g.key}>
              <p className="mb-1.5 text-xs font-semibold text-ink-70">{g.label}</p>
              <div className="flex flex-wrap gap-1.5">
                {g.industries.map((i) => (
                  <Chip
                    key={i.key}
                    active={industries.includes(i.key)}
                    onClick={() => toggle(industries, setIndustries, i.key)}
                    title={i.approximate ? `${t("Mapowanie przybliżone.", "Approximate mapping.")} ${i.note ?? ""}` : undefined}
                  >
                    {i.label}
                    {i.approximate && <span className="ml-1 text-xs opacity-70">≈</span>}
                  </Chip>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 border-t border-ink-12 px-5 py-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="space-y-1.5 lg:col-span-2">
          <Label htmlFor="wf">{t("Status strony WWW w wynikach", "Website status in results")}</Label>
          <select
            id="wf"
            value={websiteFilter}
            onChange={(e) => setWebsiteFilter(e.target.value as WebsiteFilter)}
            className="h-10 w-full rounded-lg border border-ink-12 bg-white px-3 text-sm"
          >
            {WEBSITE_FILTERS.map((w) => (
              <option key={w.key} value={w.key}>
                {t.x(w.label)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="max">{t("Maks. wyników", "Max results")}</Label>
          <Input
            id="max"
            type="number"
            min={1}
            max={2000}
            value={maxResults}
            onChange={(e) => setMaxResults(e.target.value)}
            className="tnum h-10"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="radius">{t("Promień (m)", "Radius (m)")}</Label>
          <Input
            id="radius"
            type="number"
            min={300}
            max={50000}
            step={500}
            placeholder={t("domyślny", "default")}
            value={radius}
            onChange={(e) => setRadius(e.target.value)}
            className="tnum h-10"
          />
        </div>
        <div className="space-y-1.5">
          <span className="text-sm font-medium text-ink-70">{t("Min. opinii / ocena", "Min. reviews / rating")}</span>
          <p className="flex h-10 items-center gap-1.5 text-xs text-ink-70" title={catalog?.capabilities.reviews_note}>
            <Info className="size-3.5 shrink-0" /> {t("Niedostępne: źródła nie podają opinii", "Unavailable: the sources have no reviews")}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-ink-12 px-5 py-4">
        <label className="flex items-center gap-2 text-sm text-ink-70">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="accent-green" />
          {t("Wymuś ponowne sprawdzenie stron (wolniej)", "Force re-checking websites (slower)")}
        </label>
        <Button type="submit" size="lg" disabled={!canSubmit} className="h-11 min-w-44 rounded-[10px] text-sm font-semibold">
          {start.isPending ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />}
          {smart ? t("Odkrywaj okazje", "Find opportunities") : t("Znajdź leady", "Find leads")}
        </Button>
      </div>
    </form>
  );
}
