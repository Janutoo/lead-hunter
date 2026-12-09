"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Copy, ExternalLink, MessageCircle, Search, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { JobStatusPill } from "@/components/jobs/job-progress";
import { ScoreMeter } from "@/components/lead/score";
import { DomainLabel, OpportunityTag, WebsiteStateBadge } from "@/components/lead/website-status";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { openExternal } from "@/lib/format";
import { useT, type Translator } from "@/lib/i18n";
import type { Job, Lead, Stats } from "@/lib/types";
import { cn } from "cn";

const firmy = (t: Translator, n: number) => `${t.num(n)} ${t.plural(n, ["firma", "firmy", "firm"], ["business", "businesses"])}`;

const ACTIVE = new Set(["queued", "running", "cancelling"]);

function progressOf(j: Job): number | null {
  const c = j.counters ?? {};
  if (!ACTIVE.has(j.status)) return null;
  if (j.phase === "verification" && c.to_verify) return 50 + (50 * (c.verified ?? 0)) / c.to_verify;
  if (c.units_total) return (50 * ((c.units_done ?? 0) + (c.units_failed ?? 0))) / c.units_total;
  return 5;
}

/** One line of the KPI strip. Every number opens the matching table view. */
function Kpi({ value, label, href, accent = false }: { value: number; label: string; href: string; accent?: boolean }) {
  const t = useT();
  return (
    <Link
      href={href}
      className="group flex min-w-0 items-baseline gap-2 px-4 py-3 transition-colors duration-150 hover:bg-paper sm:px-5"
    >
      <span className={cn("tnum text-xl font-bold tracking-tight", accent ? "text-green" : "text-ink")}>{t.num(value)}</span>
      <span className="truncate text-xs text-ink-70 group-hover:text-ink">{label}</span>
      <ChevronRight className="ml-auto size-3.5 shrink-0 text-ink-12 group-hover:text-ink-70" />
    </Link>
  );
}

function Queue({
  title,
  hint,
  href,
  count,
  children,
  empty,
}: {
  title: string;
  hint: string;
  href: string;
  count: number;
  children: React.ReactNode;
  empty: string;
}) {
  const t = useT();
  return (
    <section className="flex min-w-0 flex-col rounded-xl border border-ink-12 bg-white">
      <header className="flex items-start justify-between gap-3 border-b border-ink-12 px-5 py-3.5">
        <div className="min-w-0">
          <h2 className="font-bold">
            {title} <span className="tnum font-semibold text-ink-70">{t.num(count)}</span>
          </h2>
          <p className="mt-0.5 text-xs text-ink-70">{hint}</p>
        </div>
        <Link href={href} className="shrink-0 text-sm font-semibold text-green hover:underline">
          {t("Wszystkie", "All")}
        </Link>
      </header>
      {count === 0 ? <p className="px-5 py-8 text-sm text-ink-70">{empty}</p> : <ul className="divide-y divide-ink-12/70">{children}</ul>}
    </section>
  );
}

function ContactRow({ l }: { l: Lead }) {
  const t = useT();
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-5 py-2.5 hover:bg-mint-18/40">
      <Link href={`/leady/${l.id}`} className="min-w-0">
        <span className="block truncate font-semibold">{l.name}</span>
        <span className="mt-0.5 flex min-w-0 items-center gap-2 text-xs text-ink-70">
          <span className="truncate">{[l.city, l.industry].filter(Boolean).join(" · ")}</span>
          <WebsiteStateBadge state={l.website_state} className="hidden h-5 px-1.5 text-[11px] md:inline-flex" />
        </span>
      </Link>
      <span className="flex items-center gap-1.5">
        <span className="hidden flex-col items-end sm:flex">
          <ScoreMeter score={l.lead_score} band={l.lead_score_band} />
          <OpportunityTag type={l.opportunity_type} />
        </span>
        {l.phone_e164 && (
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label={`${t("Kopiuj telefon", "Copy phone")} ${l.phone_display ?? ""}`}
            title={l.phone_display ?? undefined}
            onClick={() => {
              navigator.clipboard.writeText(l.phone_e164 ?? "");
              toast.success(`${t("Skopiowano", "Copied")} ${l.phone_display}`);
            }}
          >
            <Copy className="size-3.5" />
          </Button>
        )}
        {l.whatsapp_available && (
          <Button size="sm" variant="outline" render={<Link href={`/leady/${l.id}#wiadomosc`} />} nativeButton={false}>
            <MessageCircle className="size-3.5" /> WhatsApp
          </Button>
        )}
      </span>
    </li>
  );
}

function VerifyRow({ l }: { l: Lead }) {
  const t = useT();
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-5 py-2.5 hover:bg-paper">
      <Link href={`/leady/${l.id}#weryfikacja`} className="min-w-0">
        <span className="block truncate font-semibold">{l.name}</span>
        <span className="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-2 text-xs text-ink-70">
          <span className="truncate">{l.website_state.detail ?? l.website_state.label}</span>
          <DomainLabel url={l.website_url} />
        </span>
      </Link>
      <span className="flex items-center gap-1.5">
        {l.website_url && (
          <Button size="icon-sm" variant="ghost" aria-label={t("Otwórz stronę", "Open website")} onClick={() => openExternal(l.website_url)}>
            <ExternalLink className="size-3.5" />
          </Button>
        )}
        <Button size="sm" variant="outline" render={<Link href={`/leady/${l.id}#weryfikacja`} />} nativeButton={false}>
          <ShieldCheck className="size-3.5" /> {t("Sprawdź stronę", "Check website")}
        </Button>
      </span>
    </li>
  );
}

export default function Dashboard() {
  const t = useT();
  const router = useRouter();
  const { data, isLoading } = useQuery({ queryKey: ["stats"], queryFn: () => api<Stats>("/stats"), refetchInterval: 15_000 });

  if (isLoading || !data) {
    return (
      <div className="mx-auto max-w-[1280px] space-y-5">
        <div className="h-24 animate-pulse rounded-xl border border-ink-12 bg-white" />
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="h-80 animate-pulse rounded-xl border border-ink-12 bg-white" />
          <div className="h-80 animate-pulse rounded-xl border border-ink-12 bg-white" />
        </div>
      </div>
    );
  }
  const m = data.metrics;
  const q = data.queues;

  if (m.discovered === 0) {
    return (
      <div className="mx-auto max-w-xl py-16 text-center">
        <h1 className="text-title">{t("Baza jest jeszcze pusta", "The database is still empty")}</h1>
        <p className="mt-2 text-ink-70">
          {t(
            "Wybierz województwo, miasto i branżę. Wyszukiwanie trwa zwykle 2–4 minuty.",
            "Choose a voivodeship, a city and an industry. A search usually takes 2–4 minutes.",
          )}
        </p>
        <Button className="mt-6 h-11 rounded-[10px] px-5" onClick={() => router.push("/szukaj")}>
          <Search className="size-4" /> {t("Znajdź leady", "Find leads")}
        </Button>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-title">
            {q.contact > 0
              ? `${t.num(q.contact)} ${t.plural(
                  q.contact,
                  ["firma czeka na kontakt", "firmy czekają na kontakt", "firm czeka na kontakt"],
                  ["business waiting for contact", "businesses waiting for contact"],
                )}`
              : t("Nikt nie czeka na kontakt", "Nobody is waiting for contact")}
          </h1>
          <p className="mt-1 text-sm text-ink-70">
            {q.verify > 0
              ? `${t.num(q.verify)} ${t.plural(
                  q.verify,
                  ["firmę trzeba sprawdzić", "firmy trzeba sprawdzić", "firm trzeba sprawdzić"],
                  ["business needs checking", "businesses need checking"],
                )} ${t("zanim trafią do kontaktu.", "before contact.")} `
              : ""}
            {t("W bazie", "In the database:")} {firmy(t, m.discovered)}.
          </p>
        </div>
        <Button className="h-10 rounded-[10px]" onClick={() => router.push("/szukaj")}>
          <Search className="size-4" /> {t("Znajdź leady", "Find leads")}
        </Button>
      </div>

      <nav
        aria-label={t("Skróty", "Shortcuts")}
        className="grid grid-cols-1 divide-y divide-ink-12 overflow-hidden rounded-xl border border-ink-12 bg-white sm:grid-cols-2 sm:divide-x lg:grid-cols-5 lg:divide-y-0"
      >
        <Kpi value={q.contact} label={t("Do kontaktu", "To contact")} href="/leady" accent />
        <Kpi value={q.verify} label={t("Do weryfikacji strony", "Website to verify")} href="/leady?view=verify" />
        <Kpi value={data.new_last_7_days} label={t("Nowe (7 dni)", "New (7 days)")} href="/leady?view=all&sort=first_seen" />
        <Kpi value={data.contacted} label={t("Skontaktowane", "Contacted")} href="/leady?view=contacted" />
        <Kpi value={q.running_jobs} label={t("Wyszukiwania w toku", "Searches running")} href="/historia" />
      </nav>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Queue
          title={t("Do kontaktu teraz", "Contact now")}
          hint={t("Brak działającej strony, kontakt dostępny, wynik 70+", "No working website, contact available, score 70+")}
          href="/leady"
          count={q.contact}
          empty={t(
            "Brak firm w kolejce. Sprawdź firmy do weryfikacji albo uruchom nowe wyszukiwanie.",
            "The queue is empty. Check businesses to verify or run a new search.",
          )}
        >
          {data.top_leads.map((l) => (
            <ContactRow key={l.id} l={l} />
          ))}
        </Queue>
        <Queue
          title={t("Do weryfikacji strony", "Website to verify")}
          hint={t(
            "Prawdopodobnie mają stronę albo wynik jest niepewny – sprawdź przed kontaktem",
            "Probably have a website or the result is uncertain – check before contacting",
          )}
          href="/leady?view=verify"
          count={q.verify}
          empty={t("Wszystkie strony są rozstrzygnięte.", "All websites are resolved.")}
        >
          {data.verify_leads.map((l) => (
            <VerifyRow key={l.id} l={l} />
          ))}
        </Queue>
      </div>

      <section className="rounded-xl border border-ink-12 bg-white">
        <header className="flex items-center justify-between border-b border-ink-12 px-5 py-3.5">
          <h2 className="font-bold">{t("Wyszukiwania", "Searches")}</h2>
          <Link href="/historia" className="text-sm font-semibold text-green hover:underline">
            {t("Historia", "History")}
          </Link>
        </header>
        <ul className="divide-y divide-ink-12/70">
          {data.recent_jobs.map((j) => {
            const p = progressOf(j);
            return (
              <li key={j.id}>
                <Link href={`/historia/${j.id}`} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-5 py-3 hover:bg-paper">
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-semibold">
                      {j.location_labels.length > 3 ? `${j.location_labels.length} ${t("miejscowości", "places")}` : j.location_labels.join(", ")}
                      <span className="font-normal text-ink-70"> · {j.industry_labels.join(", ")}</span>
                    </span>
                    {p !== null ? (
                      <span className="mt-1.5 flex items-center gap-2">
                        <span className="relative h-1 w-full max-w-64 overflow-hidden rounded-full bg-ink-12">
                          <span className="absolute inset-y-0 left-0 rounded-full bg-green transition-[width] duration-500" style={{ width: `${Math.min(100, p)}%` }} />
                        </span>
                        <span className="shrink-0 text-xs text-ink-70">{j.current_location ?? j.current_provider ?? ""}</span>
                      </span>
                    ) : (
                      <span className="mt-0.5 block truncate text-xs text-ink-70">
                        {t.dateTime(j.created_at)}
                        {j.summary?.discovered !== undefined && ` · ${firmy(t, j.summary.discovered)}`}
                        {j.summary?.actionable_high !== undefined && ` · ${j.summary.actionable_high} ${t("do kontaktu", "to contact")}`}
                      </span>
                    )}
                  </span>
                  <JobStatusPill status={j.status} />
                </Link>
              </li>
            );
          })}
        </ul>
        {data.open_duplicates > 0 && (
          <p className="border-t border-ink-12 px-5 py-3 text-xs text-ink-70">
            {t.num(data.open_duplicates)}{" "}
            {t.plural(
              data.open_duplicates,
              ["para możliwych duplikatów czeka", "pary możliwych duplikatów czekają", "par możliwych duplikatów czeka"],
              ["possible duplicate pair awaits", "possible duplicate pairs await"],
            )}{" "}
            {t("na decyzję (w szczegółach firm).", "a decision (in business details).")}
          </p>
        )}
      </section>
    </div>
  );
}
