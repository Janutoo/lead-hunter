"use client";

import { ExternalLink, MapPin, UserCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { openExternal, safeUrl } from "@/lib/format";
import { useT } from "@/lib/i18n";
import type { GoogleCheck, LeadDetail, ManualVerdict } from "@/lib/types";
import { OUTCOME } from "./labels";

/** Live Google result. Rendered once; nothing here is stored except the place id. */
export function GoogleResult({
  lead,
  data,
  onPick,
  picking,
  onSave,
}: {
  lead: LeadDetail;
  data: GoogleCheck;
  onPick: (placeId: string) => void;
  picking: boolean;
  onSave: (p: { verdict: ManualVerdict; url?: string }) => void;
}) {
  const t = useT();
  const w = data.website;
  return (
    <div className="rounded-lg border border-ink-12 bg-paper/60 p-3 text-sm">
      {(data.decision === "ambiguous" || data.decision === "none") && (
        <>
          <p className="font-semibold">
            {data.decision === "none"
              ? t("Google nie zwrócił pasującego miejsca", "Google returned no matching place")
              : t("Kilka możliwych miejsc – wybierz właściwe", "Several possible places – pick the right one")}
          </p>
          <ul className="mt-2 space-y-1.5">
            {data.candidates.map((c) => (
              <li key={c.place_id} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-white px-2.5 py-2 ring-1 ring-ink-12">
                <span className="min-w-0">
                  <span className="block truncate font-semibold">{c.name}</span>
                  <span className="block truncate text-xs text-ink-70">
                    {c.address} · {t("nazwa", "name")} {c.name_similarity}% · {c.reasons.join(", ")}
                  </span>
                </span>
                <span className="flex gap-1.5">
                  {c.maps_url && (
                    <Button size="xs" variant="ghost" onClick={() => openExternal(c.maps_url)}>
                      <ExternalLink className="size-3" /> {t("Mapy", "Maps")}
                    </Button>
                  )}
                  <Button size="xs" variant="outline" disabled={picking} onClick={() => onPick(c.place_id)}>
                    {t("To ta firma", "This business")}
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      {w && (
        <div className="space-y-2">
          <p className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{w.text}</span>
            {w.url && (
              <a href={safeUrl(w.url) ?? undefined} target="_blank" rel="noopener noreferrer" className="text-green hover:underline">
                {w.host}
              </a>
            )}
          </p>
          {w.kind === "official" && (
            <p className="text-xs text-ink-70">
              {t("Nasze sprawdzenie", "Our check")}: {OUTCOME[w.outcome ?? ""] ? t.x(OUTCOME[w.outcome ?? ""]) : w.outcome}
              {w.title ? ` · „${w.title}”` : ""}
              {w.phone_match ? ` · ${t("telefon zgodny", "phone matches")}` : ""}
              {w.city_match ? ` · ${t("miasto na stronie", "city on the page")}` : ""}
            </p>
          )}
          {data.place?.phone_match && <p className="text-xs text-ink-70">{t("Telefon w Google zgadza się z telefonem leada.", "The phone in Google matches the lead's phone.")}</p>}
          <div className="flex flex-wrap gap-2 pt-1">
            {w.kind === "official" && w.verdict !== "dead" && (
              <Button size="sm" onClick={() => onSave({ verdict: "has_site" })}>
                <UserCheck className="size-3.5" /> {t("Zapisz: ma stronę", "Save: has a website")}
              </Button>
            )}
            {w.kind === "social" && (
              <Button size="sm" variant="outline" onClick={() => onSave({ verdict: "social_only" })}>
                {t("Zapisz: tylko social media", "Save: social media only")}
              </Button>
            )}
            {(w.kind === "none" || w.verdict === "dead") && (
              <Button size="sm" variant="outline" onClick={() => onSave({ verdict: "no_site" })}>
                {t("Zapisz: brak działającej strony", "Save: no working website")}
              </Button>
            )}
            {(data.place?.maps_url || lead.maps_url) && (
              <Button size="sm" variant="ghost" onClick={() => openExternal(data.place?.maps_url ?? lead.maps_url)}>
                <MapPin className="size-3.5" /> {t("Otwórz w Google Maps", "Open in Google Maps")}
              </Button>
            )}
          </div>
        </div>
      )}
      <p className="mt-3 border-t border-ink-12 pt-2 text-[11px] text-ink-70">
        {data.attribution} ·{" "}
        {t(
          "wynik na żywo, nie jest zapisywany ani eksportowany. Status leada zmienia się tylko po zapisaniu weryfikacji ręcznej.",
          "live result, never stored or exported. The lead's status changes only when you save a manual verification.",
        )}
      </p>
    </div>
  );
}
