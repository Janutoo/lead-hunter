// Labels for website-check outcomes, methods, sources and verdicts (Polish and English).

import { hostOf } from "@/lib/format";
import type { Text, Translator } from "@/lib/i18n";
import type { LeadDetail, ManualVerdict } from "@/lib/types";

export const OUTCOME: Record<string, Text> = {
  verified: { pl: "potwierdzona", en: "confirmed" },
  reachable: { pl: "działa", en: "works" },
  blocked: { pl: "blokuje sprawdzenie", en: "blocks the check" },
  dead: { pl: "nie działa", en: "down" },
  no_dns: { pl: "domena nie istnieje", en: "domain does not exist" },
  placeholder: { pl: "parking / na sprzedaż", en: "parked / for sale" },
  hijacked: { pl: "przejęta (spam)", en: "hijacked (spam)" },
  maintenance: { pl: "w budowie / przerwa", en: "under construction / maintenance" },
  likely: { pl: "prawdopodobnie ta firma", en: "probably this business" },
  redirect_social: { pl: "przekierowanie do social media", en: "redirects to social media" },
  redirect_directory: { pl: "przekierowanie do katalogu", en: "redirects to a directory" },
  partial: { pl: "nazwa pasuje, brak potwierdzenia", en: "name matches, not confirmed" },
  no_match: { pl: "inna firma", en: "another business" },
  timeout: { pl: "nie odpowiada", en: "no response" },
  unsafe: { pl: "zablokowana (bezpieczeństwo)", en: "blocked (security)" },
};
export const METHOD: Record<string, Text> = {
  source_url: { pl: "Strona ze źródła", en: "Website from source" },
  domain_probe: { pl: "Odgadnięta domena", en: "Guessed domain" },
  duplicate_hint: { pl: "Strona podobnej firmy", en: "Similar business's site" },
  brave_search: { pl: "Wyszukiwarka Brave", en: "Brave Search" },
};
export const SOURCES: { key: string; label: Text }[] = [
  { key: "website", label: { pl: "Strona firmy", en: "Business website" } },
  { key: "phone", label: { pl: "Telefon do firmy", en: "Phone call" } },
  { key: "facebook", label: { pl: "Facebook / Instagram", en: "Facebook / Instagram" } },
  { key: "google_maps", label: { pl: "Google Maps", en: "Google Maps" } },
  { key: "other", label: { pl: "Inne", en: "Other" } },
];
export const VERDICTS: { key: ManualVerdict; label: Text }[] = [
  { key: "has_site", label: { pl: "Ma stronę", en: "Has a website" } },
  { key: "social_only", label: { pl: "Tylko social media", en: "Social media only" } },
  { key: "no_site", label: { pl: "Nie ma strony", en: "No website" } },
];

const capitalize = (s: string) => s[0].toUpperCase() + s.slice(1);

/** One sentence: what we know and what to do next. */
export function verdictSentence(lead: LeadDetail, t: Translator): string {
  const s = lead.website_state;
  const domain = lead.website_url ? hostOf(lead.website_url) : null;
  const notCheckedInGoogle = t(
    "Darmowe sprawdzenia nie znalazły strony. Google nie było sprawdzane – strona może być podana tylko tam.",
    "Free checks found no website. Google was not checked – the website may be listed only there.",
  );
  if (lead.manual_verdict) {
    const source = lead.coverage.manual.source_label ? ` (${lead.coverage.manual.source_label})` : "";
    return t(
      `Zweryfikowane ręcznie${source}, ${t.date(lead.coverage.manual.at)}. Automatyczne sprawdzenia tego nie zmienią.`,
      `Manually verified${source}, ${t.date(lead.coverage.manual.at)}. Automatic checks will not change this.`,
    );
  }
  switch (s.key) {
    case "confirmed":
      return domain
        ? t(`Strona ${domain} działa i należy do tej firmy.`, `${domain} works and belongs to this business.`)
        : t("Firma ma działającą stronę.", "The business has a working website.");
    case "likely":
      return `${s.detail ? capitalize(s.detail) : t("Prawdopodobnie ma stronę", "Probably has a website")}${domain ? ` (${domain})` : ""}. ${t("Sprawdź przed kontaktem.", "Check before contacting.")}`;
    case "dead":
      return `${domain ? t(`Strona ${domain} nie działa`, `${domain} is down`) : t("Strona nie działa", "The website is down")}. ${t(
        "To okazja na nową stronę – upewnij się, że firma nie ma innej.",
        "A chance for a new website – make sure the business has no other one.",
      )}`;
    case "needs_review":
      return `${s.detail ? capitalize(s.detail) : t("Wymaga weryfikacji", "Needs review")}. ${t("Sprawdź ręcznie.", "Check it manually.")}`;
    case "social_only":
      return lead.coverage.google.done
        ? t(
            "Darmowe sprawdzenia nie znalazły strony, firma ma profil w mediach społecznościowych.",
            "Free checks found no website; the business has a social media profile.",
          )
        : notCheckedInGoogle;
    case "not_found":
      return lead.coverage.google.done ? t("Darmowe sprawdzenia nie znalazły strony.", "Free checks found no website.") : notCheckedInGoogle;
    default:
      return t("Strona nie była jeszcze sprawdzana.", "The website has not been checked yet.");
  }
}
