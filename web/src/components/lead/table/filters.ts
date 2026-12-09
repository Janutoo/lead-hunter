// Lead list filters: state shape, options, and URL / API encoding.

import type { Text } from "@/lib/i18n";

export type Option = { key: string; label: Text };

export type View = "contact" | "verify" | "all" | "contacted" | "blocked" | "best";

export interface LeadFilterState {
  q: string;
  view: View;
  country: string;
  city: string[];
  industry: string[];
  website_state: string[];
  website_status: string[]; // raw statuses (job result shortcuts)
  opportunity: string[];
  lead_status: string[];
  min_score: string;
  has_phone: "" | "true" | "false";
  checked: "" | "manual" | "google" | "unchecked";
  include_chains: boolean;
}

export const EMPTY_FILTERS: LeadFilterState = {
  q: "",
  view: "contact",
  country: "",
  city: [],
  industry: [],
  website_state: [],
  website_status: [],
  opportunity: [],
  lead_status: [],
  min_score: "",
  has_phone: "",
  checked: "",
  include_chains: false,
};

export const VIEWS: { key: View; label: Text; hint: Text }[] = [
  {
    key: "contact",
    label: { pl: "Do kontaktu", en: "To contact" },
    hint: { pl: "Wynik 70+, kontakt, brak działającej strony, jeszcze bez kontaktu", en: "Score 70+, has contact, no working website, not contacted yet" },
  },
  {
    key: "verify",
    label: { pl: "Do weryfikacji", en: "To verify" },
    hint: { pl: "Prawdopodobna strona albo wynik wymaga sprawdzenia", en: "Probable website, or the result needs a check" },
  },
  { key: "all", label: { pl: "Wszystkie", en: "All" }, hint: { pl: "Cała baza (bez sieci)", en: "Whole database (no chains)" } },
  { key: "contacted", label: { pl: "Skontaktowane", en: "Contacted" }, hint: { pl: "Po pierwszym kontakcie", en: "After the first contact" } },
  {
    key: "blocked",
    label: { pl: "Nie kontaktować", en: "Do not contact" },
    hint: { pl: "Oznaczone jako „Nie kontaktować”", en: "Marked “Do not contact”" },
  },
];
export const STATE_OPTIONS: Option[] = [
  { key: "social_only", label: { pl: "Tylko social media", en: "Social media only" } },
  { key: "not_found", label: { pl: "Nie odnaleziono strony", en: "No website found" } },
  { key: "dead", label: { pl: "Strona nie działa", en: "Website down" } },
  { key: "likely", label: { pl: "Prawdopodobnie ma stronę", en: "Probably has a website" } },
  { key: "needs_review", label: { pl: "Wymaga weryfikacji", en: "Needs review" } },
  { key: "confirmed", label: { pl: "Strona potwierdzona", en: "Website confirmed" } },
  { key: "not_checked", label: { pl: "Nie sprawdzono", en: "Not checked" } },
];
export const OPPORTUNITY_OPTIONS: Option[] = [
  { key: "new_site", label: { pl: "Nowa strona", en: "New website" } },
  { key: "redesign", label: { pl: "Redesign", en: "Redesign" } },
  { key: "insufficient", label: { pl: "Za mało danych", en: "Not enough data" } },
  { key: "none", label: { pl: "Brak szansy", en: "No opportunity" } },
];
export const SCORE_OPTIONS: Option[] = [
  { key: "70", label: { pl: "Wysoki (70+)", en: "High (70+)" } },
  { key: "40", label: { pl: "Średni i wyższy (40+)", en: "Medium or higher (40+)" } },
];
export const PHONE_OPTIONS: Option[] = [
  { key: "true", label: { pl: "Z telefonem", en: "With phone" } },
  { key: "false", label: { pl: "Bez telefonu", en: "Without phone" } },
];
export const CHECKED_OPTIONS: Option[] = [
  { key: "manual", label: { pl: "Zweryfikowane ręcznie", en: "Manually verified" } },
  { key: "google", label: { pl: "Sprawdzone w Google", en: "Checked in Google" } },
  { key: "unchecked", label: { pl: "Bez weryfikacji ręcznej", en: "Not manually verified" } },
];

export const SORTS = {
  score: { pl: "Potencjał", en: "Potential" },
  name: { pl: "Firma", en: "Business" },
  first_seen: { pl: "Data", en: "Date" },
} as const satisfies Record<string, Text>;
export type SortKey = keyof typeof SORTS;
export type SortDir = "asc" | "desc";

const ARRAY_KEYS = ["city", "industry", "website_state", "website_status", "opportunity", "lead_status"] as const;
const SCALAR_KEYS = ["q", "view", "country", "min_score", "has_phone", "checked"] as const;

export function fromParams(sp: URLSearchParams, base: LeadFilterState): LeadFilterState {
  const f = { ...base };
  for (const k of SCALAR_KEYS) {
    const v = sp.get(k);
    if (v !== null) (f as Record<string, unknown>)[k] = v;
  }
  for (const k of ARRAY_KEYS) {
    const v = sp.getAll(k);
    if (v.length) f[k] = v;
  }
  return f;
}

export function toParams(f: LeadFilterState, sort: string, dir: string, page: number): string {
  const sp = new URLSearchParams();
  for (const k of SCALAR_KEYS) {
    const v = f[k];
    if (v && !(k === "view" && v === EMPTY_FILTERS.view)) sp.set(k, String(v));
  }
  for (const k of ARRAY_KEYS) f[k].forEach((x) => sp.append(k, x));
  if (sort !== "score") sp.set("sort", sort);
  if (dir !== "desc") sp.set("dir", dir);
  if (page > 1) sp.set("page", String(page));
  return sp.toString();
}

export function apiQuery(f: LeadFilterState) {
  return {
    q: f.q,
    view: f.view,
    country: f.country,
    city: f.city,
    industry: f.industry,
    website_state: f.website_state,
    website_status: f.website_status,
    opportunity: f.opportunity,
    lead_status: f.lead_status,
    min_score: f.min_score,
    has_phone: f.has_phone,
    manual_checked: f.checked === "manual" ? true : f.checked === "unchecked" ? false : undefined,
    google_checked: f.checked === "google" ? true : undefined,
    include_chains: f.include_chains,
  };
}

export function toApiFilters(f: LeadFilterState, jobId?: string) {
  return {
    q: f.q || undefined,
    view: f.view,
    country: f.country || undefined,
    cities: f.city,
    industries: f.industry,
    website_states: f.website_state,
    website_statuses: f.website_status,
    opportunities: f.opportunity,
    lead_statuses: f.lead_status,
    min_score: f.min_score ? Number(f.min_score) : undefined,
    has_phone: f.has_phone === "" ? undefined : f.has_phone === "true",
    manual_checked: f.checked === "manual" ? true : f.checked === "unchecked" ? false : undefined,
    google_checked: f.checked === "google" ? true : undefined,
    include_chains: f.include_chains,
    job_id: jobId,
  };
}
