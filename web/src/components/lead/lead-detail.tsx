"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, ExternalLink, MapPin, MessageCircle, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, patch, post } from "@/lib/api";
import { openExternal, safeUrl } from "@/lib/format";
import { useT, type Text, type Translator } from "@/lib/i18n";
import type { LeadDetail } from "@/lib/types";
import { cn } from "cn";
import { LEAD_STATUSES, LeadStatusSelect } from "./lead-status-select";
import { MessageComposer } from "./message-composer";
import { OfferPanel } from "./offer-panel";
import { bandLabel, ScoreMeter } from "./score";
import { VerificationPanel } from "./verification-panel";
import { OpportunityTag } from "./website-status";

const PROVIDER: Record<string, Text> = {
  osm: { pl: "OpenStreetMap", en: "OpenStreetMap" },
  overture: { pl: "Overture Maps", en: "Overture Maps" },
  manual: { pl: "Ręcznie", en: "Manual" },
};
const ACTIVITY: Record<string, Text> = {
  status_change: { pl: "Zmiana statusu", en: "Status change" },
  note: { pl: "Notatka", en: "Note" },
  draft_saved: { pl: "Zapisano szkic wiadomości", en: "Message draft saved" },
  whatsapp_link_opened: { pl: "Otwarto link WhatsApp (nie oznacza wysłania)", en: "WhatsApp link opened (does not mean sent)" },
  exported: { pl: "Eksport", en: "Export" },
  reverified: { pl: "Ponowna weryfikacja strony", en: "Website checked again" },
  manual_no_website: { pl: "Ręcznie potwierdzono brak strony", en: "No website confirmed manually" },
  manual_verdict: { pl: "Weryfikacja ręczna strony", en: "Manual website verification" },
  manual_verdict_cleared: { pl: "Cofnięto weryfikację ręczną", en: "Manual verification removed" },
  domain_rejected: { pl: "Zgłoszono błędne dopasowanie strony", en: "Wrong website match reported" },
  website_status_change: { pl: "Zmiana wyniku weryfikacji strony", en: "Website check result changed" },
  google_checked: { pl: "Sprawdzono w Google (wynik nie jest przechowywany)", en: "Checked in Google (result not stored)" },
  brave_verified: { pl: "Sprawdzono w wyszukiwarce Brave", en: "Checked with Brave Search" },
  url_verified: { pl: "Sprawdzono podany adres strony", en: "Given website address checked" },
  duplicate_merged: { pl: "Scalono duplikat", en: "Duplicate merged" },
  draft_created: { pl: "Utworzono szkic AI", en: "AI draft created" },
  offer_created: { pl: "Utworzono propozycję AI", en: "AI proposal created" },
};
const VERDICT: Record<string, Text> = {
  has_site: { pl: "ma stronę", en: "has a website" },
  no_site: { pl: "nie ma strony", en: "no website" },
  social_only: { pl: "tylko social media", en: "social media only" },
};
const STATUS: Record<string, Text> = {
  WEBSITE_FOUND: { pl: "strona znaleziona", en: "website found" },
  SOCIAL_MEDIA_ONLY: { pl: "tylko social media", en: "social media only" },
  NO_WEBSITE_DISCOVERED: { pl: "nie odnaleziono strony", en: "no website found" },
  DIRECTORY_ONLY: { pl: "tylko katalogi", en: "directories only" },
  WEBSITE_NEEDS_REVIEW: { pl: "do weryfikacji", en: "needs review" },
  INSUFFICIENT_DATA: { pl: "za mało danych", en: "not enough data" },
};

const textOf = (t: Translator, map: Record<string, Text>, key: unknown) => {
  const k = String(key);
  return map[k] ? t.x(map[k]) : k;
};

function activityText(a: { type: string; payload: Record<string, unknown> }, t: Translator): string {
  const base = textOf(t, ACTIVITY, a.type);
  const p = a.payload;
  if (a.type === "status_change" && p.to) {
    const status = LEAD_STATUSES.find((s) => s.key === p.to);
    return `${base}: ${status ? t.x(status.label) : String(p.to)}`;
  }
  if (a.type === "manual_verdict" && p.verdict) {
    const score =
      p.score_before !== undefined && p.score_after !== undefined ? ` (${t("wynik", "score")} ${p.score_before} → ${p.score_after})` : "";
    return `${base}: ${textOf(t, VERDICT, p.verdict)}${score}`;
  }
  if (a.type === "website_status_change" && p.to) return `${base}: ${textOf(t, STATUS, p.from)} → ${textOf(t, STATUS, p.to)}`;
  if (a.type === "domain_rejected" && p.domain) return `${base}: ${p.domain}`;
  return base;
}

/** One data row: value, and one provenance chip (where the value came from). */
function Field({
  label,
  missing = false,
  source,
  children,
}: {
  label: string;
  missing?: boolean;
  source?: string;
  children?: React.ReactNode;
}) {
  const t = useT();
  return (
    <div className="grid grid-cols-[120px_1fr] gap-3 border-b border-ink-12/70 py-2.5 last:border-b-0 sm:grid-cols-[150px_1fr]">
      <dt className="text-xs font-medium text-ink-70">{label}</dt>
      <dd className="min-w-0 text-sm">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 break-words">{missing ? <span className="text-ink-70">{t("Brak danych", "No data")}</span> : children}</div>
          {source && !missing && (
            <span className="shrink-0 rounded px-1.5 py-0.5 text-[11px] text-ink-70 ring-1 ring-ink-12">{textOf(t, PROVIDER, source)}</span>
          )}
        </div>
      </dd>
    </div>
  );
}

function ContactCard({ lead }: { lead: LeadDetail }) {
  const t = useT();
  const socials = Object.entries(lead.socials ?? {});
  const blocked = lead.lead_status === "NIE_KONTAKTOWAC";
  return (
    <section className="rounded-xl border border-ink-12 bg-white">
      <header className="border-b border-ink-12 px-5 py-3.5">
        <h2 className="font-bold">{t("Kontakt", "Contact")}</h2>
      </header>
      <div className="space-y-3 px-5 py-4">
        {lead.phones.length === 0 && <p className="text-sm text-ink-70">{t("Brak telefonu w źródłach.", "No phone in the sources.")}</p>}
        {lead.phones.map((p) => (
          <div key={p.e164} className="flex items-center justify-between gap-2">
            <span className="min-w-0">
              <span className="tnum block text-base font-semibold">{p.national}</span>
              <span className="block text-xs text-ink-70">
                {p.type === "mobile" ? t("komórkowy", "mobile") : t("stacjonarny lub inny", "landline or other")} · {textOf(t, PROVIDER, p.source)}
              </span>
            </span>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={`${t("Kopiuj", "Copy")} ${p.national}`}
              onClick={() => {
                navigator.clipboard.writeText(p.e164);
                toast.success(t("Skopiowano numer telefonu", "Phone number copied"));
              }}
            >
              <Copy className="size-3.5" />
            </Button>
          </div>
        ))}
        {lead.whatsapp_available && (
          <Button
            className="w-full"
            disabled={blocked}
            onClick={() => {
              window.location.hash = "wiadomosc";
            }}
          >
            <MessageCircle className="size-4" /> {t("Napisz na WhatsApp", "Message on WhatsApp")}
          </Button>
        )}
        {socials.length > 0 && (
          <ul className="space-y-1 border-t border-ink-12 pt-3 text-sm">
            {socials.map(([net, url]) => (
              <li key={net}>
                <a href={safeUrl(url) ?? undefined} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1.5 truncate text-green hover:underline">
                  <ExternalLink className="size-3 shrink-0" />
                  <span className="capitalize">{net}</span>
                  <span className="truncate text-ink-70">{url.replace(/^https?:\/\/(www\.)?/, "")}</span>
                </a>
              </li>
            ))}
          </ul>
        )}
        <p className="text-[11px] leading-relaxed text-ink-70">
          {t("Poprawny format numeru. Aktywność numeru i WhatsApp niezweryfikowane.", "Valid number format. Whether the number and WhatsApp are active is not verified.")}
        </p>
      </div>
    </section>
  );
}

function Panel({ title, children, actions }: { title: string; children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-ink-12 bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-12 px-5 py-3.5">
        <h2 className="font-bold">{title}</h2>
        {actions}
      </header>
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

function Notes({ lead }: { lead: LeadDetail }) {
  const t = useT();
  const qc = useQueryClient();
  const [value, setValue] = useState(lead.notes ?? "");
  // Reset the editor when the saved note changes (adjust state during render, no effect).
  const [savedNotes, setSavedNotes] = useState(lead.notes);
  if (savedNotes !== lead.notes) {
    setSavedNotes(lead.notes);
    setValue(lead.notes ?? "");
  }
  const save = useMutation({
    mutationFn: () => patch(`/leads/${lead.id}`, { notes: value }),
    onSuccess: () => {
      toast.success(t("Notatka zapisana", "Note saved"));
      qc.invalidateQueries({ queryKey: ["lead", lead.id] });
    },
  });
  return (
    <Panel title={t("Notatki", "Notes")}>
      <Textarea value={value} onChange={(e) => setValue(e.target.value)} rows={4} placeholder={t("Np. właściciel mówi po włosku, zadzwonić po sezonie", "E.g. the owner speaks Italian, call after the season")} className="bg-white" />
      <div className="mt-2 flex justify-end">
        <Button size="sm" variant="outline" disabled={value === (lead.notes ?? "") || save.isPending} onClick={() => save.mutate()}>
          {t("Zapisz notatkę", "Save note")}
        </Button>
      </div>
    </Panel>
  );
}

export function LeadDetailView({ id }: { id: string }) {
  const t = useT();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: lead, isLoading, error } = useQuery({ queryKey: ["lead", id], queryFn: () => api<LeadDetail>(`/leads/${id}`) });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["lead", id] });
    qc.invalidateQueries({ queryKey: ["leads"] });
  };
  const dup = useMutation({
    mutationFn: ({ dupId, action }: { dupId: number; action: "merge" | "distinct" }) =>
      post<{ kept_id?: string }>(`/duplicates/${dupId}`, { action }),
    onSuccess: (r, v) => {
      toast.success(v.action === "merge" ? t("Scalono firmy", "Businesses merged") : t("Oznaczono jako różne firmy", "Marked as different businesses"));
      if (r.kept_id && r.kept_id !== id) router.replace(`/leady/${r.kept_id}`);
      invalidate();
    },
  });
  const remove = useMutation({
    mutationFn: () => api(`/leads/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success(t("Usunięto firmę (nie wróci przy kolejnych skanach)", "Business removed (it will not come back on later scans)"));
      qc.invalidateQueries({ queryKey: ["leads"] });
      router.push("/leady");
    },
  });

  useEffect(() => {
    if (lead) document.title = `${lead.name} · Lead Hunter`;
  }, [lead]);

  if (isLoading) return <div className="h-96 animate-pulse rounded-xl border border-ink-12 bg-white" />;
  if (error || !lead) return <p className="text-error">{t("Nie udało się wczytać firmy.", "Could not load the business.")}</p>;

  const fs = lead.field_sources ?? {};
  const where = [lead.address, lead.city, lead.region, lead.country].filter(Boolean).join(", ");

  return (
    <div className="mx-auto max-w-[1280px] space-y-5 pb-20 lg:pb-0">
      <Link href="/leady" className="inline-flex items-center gap-1.5 text-sm text-ink-70 hover:text-ink">
        <ArrowLeft className="size-4" /> {t("Baza leadów", "Lead database")}
      </Link>

      <header className="rounded-xl border border-ink-12 bg-white px-5 py-5 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-title break-words">{lead.name}</h1>
            <p className="mt-1 flex flex-wrap items-center gap-x-1.5 text-sm text-ink-70">
              <MapPin className="size-3.5 shrink-0" />
              <span>{where}</span>
              {lead.industry && <span>· {lead.industry}</span>}
              {lead.is_chain && <span className="rounded bg-paper px-1.5 text-xs">{t("Sieć / marka", "Chain / brand")}
                  {lead.brand ? `: ${lead.brand}` : ""}</span>}
            </p>
            <p className="mt-2 text-xs text-ink-70">
              {t("Źródła", "Sources")}: {lead.providers.map((p) => textOf(t, PROVIDER, p)).join(", ") || t("brak", "none")} · {t("dodano", "added")}{" "}
              {t.date(lead.first_seen_at)}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <div className="text-right">
              <ScoreMeter score={lead.lead_score} band={lead.lead_score_band} />
              <p className="mt-1 text-xs text-ink-70">
                {t.x(bandLabel(lead.lead_score_band))} · <OpportunityTag type={lead.opportunity_type} />
              </p>
            </div>
            <LeadStatusSelect lead={lead} className="hidden rounded-lg border border-ink-12 bg-white sm:inline-flex" />
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {lead.maps_url && (
            <Button variant="outline" size="sm" onClick={() => openExternal(lead.maps_url!)}>
              <MapPin className="size-3.5" /> {t("Mapy Google", "Google Maps")}
            </Button>
          )}
          {lead.source_url && (
            <Button variant="outline" size="sm" onClick={() => openExternal(lead.source_url!)}>
              <ExternalLink className="size-3.5" /> {t("Profil źródłowy", "Source profile")}
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto text-ink-70 hover:text-error"
            onClick={() => {
              if (
                confirm(
                  t(
                    `Usunąć „${lead.name}”? Firma nie zostanie ponownie dodana przy kolejnych skanach.`,
                    `Remove “${lead.name}”? The business will not be added again on later scans.`,
                  ),
                )
              )
                remove.mutate();
            }}
          >
            <Trash2 className="size-3.5" /> {t("Usuń", "Remove")}
          </Button>
        </div>
      </header>

      {/* Mobile: one column in working order (contact, website, score, message, notes, history).
          Desktop: work on the left, contact and conversation on the right. */}
      <div className="flex flex-col gap-5 lg:grid lg:grid-cols-[minmax(0,1fr)_380px] lg:items-start">
        <div className="min-w-0 space-y-5 max-lg:contents">
          <div className="max-lg:order-2">
            <VerificationPanel lead={lead} />
          </div>
          <div className="max-lg:order-3">
            <Panel title={t("Dlaczego ten wynik", "Why this score")}>
              <p className="max-w-prose text-sm leading-relaxed">{lead.lead_score_explanation ?? t("Brak oceny.", "Not scored.")}</p>
              {lead.lead_score_breakdown.length > 0 && (
                <ul className="mt-4 divide-y divide-ink-12/70 text-sm">
                  {lead.lead_score_breakdown.map((p) => (
                    <li key={p.key} className="flex items-center justify-between gap-4 py-1.5">
                      <span className="text-ink-70">{p.text}</span>
                      <span className={cn("tnum font-semibold", p.points < 0 ? "text-error" : "text-ink")}>
                        {p.points > 0 ? "+" : ""}
                        {p.points}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>
          <div className="space-y-5 max-lg:order-8">
            <Panel title={t("Dane firmy", "Business data")}>
              <dl>
                <Field label={t("Adres", "Address")} missing={!lead.address} source={fs.address}>
                  {lead.address}
                  {lead.postcode ? `, ${lead.postcode}` : ""}
                </Field>
                <Field label={t("Godziny otwarcia", "Opening hours")} missing={!lead.opening_hours} source={fs.opening_hours}>
                  {lead.opening_hours}
                </Field>
                <Field label={t("Opinie i ocena", "Reviews and rating")} missing />
                <Field label={t("Kategorie źródłowe", "Source categories")} missing={!lead.categories.length}>
                  <span className="text-xs">{lead.categories.join(", ")}</span>
                </Field>
                <Field label={t("Współrzędne", "Coordinates")} missing={!lead.lat} source={fs.coordinates}>
                  <span className="tnum text-xs">
                    {lead.lat?.toFixed(5)}, {lead.lon?.toFixed(5)}
                  </span>
                </Field>
                <Field label={t("Pewność istnienia", "Existence confidence")} missing={lead.overture_confidence === null} source="overture">
                  <span className="tnum">{lead.overture_confidence?.toFixed(2)}</span>
                  <span className="text-xs text-ink-70"> (0–1)</span>
                </Field>
              </dl>
            </Panel>

            {lead.duplicate_candidates.length > 0 && (
              <Panel title={t("Możliwe duplikaty", "Possible duplicates")}>
                <ul className="space-y-2 text-sm">
                  {lead.duplicate_candidates.map((d) => (
                    <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-ink-12 px-3 py-2">
                      <span>
                        <Link href={`/leady/${d.other_id}`} className="font-semibold hover:underline">
                          {d.other_name}
                        </Link>
                        <span className="text-ink-70"> · {d.reason}</span>
                      </span>
                      <span className="flex gap-2">
                        <Button size="xs" variant="outline" onClick={() => dup.mutate({ dupId: d.id, action: "merge" })}>
                          {t("Scal", "Merge")}
                        </Button>
                        <Button size="xs" variant="ghost" onClick={() => dup.mutate({ dupId: d.id, action: "distinct" })}>
                          {t("To różne firmy", "Different businesses")}
                        </Button>
                      </span>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}

            <Panel title={t("Źródła danych", "Data sources")}>
              <ul className="space-y-2 text-sm">
                {lead.sources.map((s) => (
                  <li key={`${s.provider}-${s.provider_id}`} className="flex flex-wrap items-baseline justify-between gap-2">
                    <span>
                      <span className="font-semibold">{textOf(t, PROVIDER, s.provider)}</span>
                      <span className="text-ink-70"> · „{s.name}”</span>
                      {s.datasets.length > 0 && <span className="text-xs text-ink-70"> · {s.datasets.join(", ")}</span>}
                    </span>
                    <span className="text-xs text-ink-70">
                      {t("pobrano", "fetched")} {t.date(s.fetched_at)} · {s.license}
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
        </div>

        <div className="min-w-0 space-y-5 max-lg:contents">
          <div className="max-lg:order-1">
            <ContactCard lead={lead} />
          </div>
          <div className="max-lg:order-4">
            <MessageComposer lead={lead} />
          </div>
          <div className="max-lg:order-5">
            <OfferPanel lead={lead} />
          </div>
          <div className="max-lg:order-6">
            <Notes lead={lead} />
          </div>
          <div className="max-lg:order-7">
            <Panel title={t("Historia", "History")}>
              <ol className="space-y-2 text-sm">
                {lead.activities.map((a, i) => (
                  <li key={i} className="flex justify-between gap-3">
                    <span>{activityText(a, t)}</span>
                    <span className="tnum shrink-0 text-xs text-ink-70">{t.dateTime(a.ts)}</span>
                  </li>
                ))}
                <li className="flex justify-between gap-3 text-ink-70">
                  <span>{t("Znaleziono firmę", "Business found")}</span>
                  <span className="tnum text-xs">{t.dateTime(lead.first_seen_at)}</span>
                </li>
              </ol>
            </Panel>
          </div>
        </div>
      </div>

      {/* Phone: the two things you do on a lead, always within reach. */}
      <div className="fixed inset-x-0 bottom-0 z-20 flex items-center gap-2 border-t border-ink-12 bg-white/95 px-4 py-2.5 backdrop-blur lg:hidden">
        <LeadStatusSelect lead={lead} className="min-w-0 flex-1 rounded-lg border border-ink-12 bg-white" />
        <Button
          className="shrink-0"
          disabled={!lead.whatsapp_available || lead.lead_status === "NIE_KONTAKTOWAC"}
          onClick={() => {
            window.location.hash = "wiadomosc";
          }}
        >
          <MessageCircle className="size-4" /> WhatsApp
        </Button>
      </div>
    </div>
  );
}
