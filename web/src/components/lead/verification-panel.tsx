"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Ban, ExternalLink, Loader2, MapPin, RefreshCw, Search, UserCheck } from "lucide-react";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useCatalog } from "@/hooks/use-catalog";
import { api, post } from "@/lib/api";
import { hostOf, openExternal } from "@/lib/format";
import { useT } from "@/lib/i18n";
import type { GoogleCheck, LeadDetail, ManualVerdict } from "@/lib/types";
import { cn } from "cn";
import { CheckHistory } from "./verification/check-history";
import { GoogleResult } from "./verification/google-result";
import { verdictSentence } from "./verification/labels";
import { ManualVerifyDialog } from "./verification/manual-verify-dialog";
import { coverageSteps, DomainLabel, WebsiteStateBadge } from "./website-status";

export function VerificationPanel({ lead }: { lead: LeadDetail }) {
  const t = useT();
  const qc = useQueryClient();
  const { data: catalog } = useCatalog();
  const [manualOpen, setManualOpen] = useState(false);
  const [preset, setPreset] = useState<{ verdict?: ManualVerdict; source?: string } | undefined>();
  const [google, setGoogle] = useState<GoogleCheck | null>(null);
  const googleOn = catalog?.capabilities.google_live ?? false;
  const braveOn = catalog?.capabilities.brave ?? false;
  const dead = lead.website_state.key === "dead";

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["lead", lead.id] });
    qc.invalidateQueries({ queryKey: ["leads"] });
    qc.invalidateQueries({ queryKey: ["stats"] });
  };
  const reverify = useMutation({
    mutationFn: () => post(`/leads/${lead.id}/reverify`),
    onSuccess: () => {
      toast.success(t("Strona sprawdzona ponownie", "Website checked again"));
      invalidate();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const googleCheck = useMutation({
    mutationFn: (placeId?: string) =>
      post<GoogleCheck>(`/leads/${lead.id}/google-check`, placeId ? { place_id: placeId } : {}),
    onSuccess: (d) => {
      setGoogle(d);
      qc.invalidateQueries({ queryKey: ["lead", lead.id] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const brave = useMutation({
    mutationFn: () => post(`/leads/${lead.id}/brave-verify`),
    onSuccess: () => {
      toast.success(t("Sprawdzono w wyszukiwarce Brave", "Checked with Brave Search"));
      invalidate();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const reject = useMutation({
    mutationFn: (domain: string) => post(`/leads/${lead.id}/website/reject`, { domain }),
    onSuccess: () => {
      toast.success(t("Zapisano: to nie jest strona tej firmy. Lead sprawdzony ponownie.", "Saved: not this business's website. Lead checked again."));
      invalidate();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const clearManual = useMutation({
    mutationFn: () => api(`/leads/${lead.id}/website/verdict`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success(t("Usunięto weryfikację ręczną", "Manual verification removed"));
      invalidate();
    },
  });
  const saveFromGoogle = useMutation({
    mutationFn: (verdict: ManualVerdict) =>
      post(`/leads/${lead.id}/website/verdict`, {
        verdict,
        source: "google_maps",
        confirm_without_signals: true,
      }),
    onSuccess: () => {
      toast.success(t("Zapisano weryfikację ręczną (źródło: Google Maps, bez adresu)", "Manual verification saved (source: Google Maps, no address)"));
      setGoogle(null);
      invalidate();
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const steps = coverageSteps(lead.coverage, t);
  const rowAction: Record<string, ReactNode> = {
    probe: (
      <Button size="xs" variant="ghost" onClick={() => reverify.mutate()} disabled={reverify.isPending}>
        {reverify.isPending ? <Loader2 className="size-3 animate-spin" /> : <RefreshCw className="size-3" />}
        {t("Sprawdź ponownie", "Check again")}
      </Button>
    ),
    google: googleOn ? (
      <Button size="xs" variant="ghost" onClick={() => googleCheck.mutate(undefined)} disabled={googleCheck.isPending}>
        {googleCheck.isPending ? <Loader2 className="size-3 animate-spin" /> : <Search className="size-3" />}
        {t("Sprawdź w Google", "Check in Google")}
      </Button>
    ) : lead.maps_url ? (
      <Button size="xs" variant="ghost" onClick={() => openExternal(lead.maps_url)}>
        <MapPin className="size-3" /> {t("Otwórz Google Maps", "Open Google Maps")}
      </Button>
    ) : null,
    brave: braveOn ? (
      <Button size="xs" variant="ghost" onClick={() => brave.mutate()} disabled={brave.isPending}>
        <Search className="size-3" /> {t("Sprawdź w Brave", "Check in Brave")}
      </Button>
    ) : null,
    manual: lead.manual_verdict ? (
      <Button size="xs" variant="ghost" onClick={() => clearManual.mutate()} disabled={clearManual.isPending}>
        {t("Cofnij", "Undo")}
      </Button>
    ) : (
      <Button
        size="xs"
        variant="ghost"
        onClick={() => {
          setPreset(undefined);
          setManualOpen(true);
        }}
      >
        <UserCheck className="size-3" /> {t("Zweryfikuj ręcznie", "Verify manually")}
      </Button>
    ),
  };

  return (
    <section id="weryfikacja" className="rounded-xl border border-ink-12 bg-white">
      <ManualVerifyDialog key={`${manualOpen}-${preset?.verdict}`} lead={lead} open={manualOpen} onOpenChange={setManualOpen} preset={preset} />
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-ink-12 px-5 py-4">
        <div className="min-w-0 space-y-1.5">
          <h2 className="font-bold">{t("Strona internetowa", "Website")}</h2>
          <div className="flex flex-wrap items-center gap-2">
            <WebsiteStateBadge state={lead.website_state} />
            {lead.website_url && <DomainLabel url={lead.website_url} dead={dead} />}
          </div>
          <p className="max-w-prose text-sm text-ink">{verdictSentence(lead, t)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {lead.maps_url && (
            <Button size="sm" variant="outline" onClick={() => openExternal(lead.maps_url)}>
              <MapPin className="size-3.5" /> Google Maps
            </Button>
          )}
          {googleOn && (
            <Button size="sm" variant="outline" onClick={() => googleCheck.mutate(undefined)} disabled={googleCheck.isPending}>
              {googleCheck.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Search className="size-3.5" />}
              {t("Sprawdź w Google", "Check in Google")}
            </Button>
          )}
          <Button
            size="sm"
            onClick={() => {
              setPreset(undefined);
              setManualOpen(true);
            }}
          >
            <UserCheck className="size-3.5" /> {t("Zweryfikuj ręcznie", "Verify manually")}
          </Button>
        </div>
      </header>

      <div className="grid gap-5 px-5 py-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-4">
          {lead.website_url && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-ink-12 px-3 py-2.5">
              <span className="min-w-0">
                <span className="block text-xs text-ink-70">
                  {lead.website_state.key === "confirmed" ? t("Strona firmy", "Business website") : t("Kandydat na stronę firmy", "Candidate website")}
                </span>
                <span className={cn("block truncate font-semibold", dead && "line-through decoration-ink-70/60")}>
                  {hostOf(lead.website_url)}
                </span>
              </span>
              <span className="flex gap-1.5">
                <Button size="xs" variant="ghost" onClick={() => openExternal(lead.website_url)}>
                  <ExternalLink className="size-3" /> {t("Otwórz", "Open")}
                </Button>
                <Button
                  size="xs"
                  variant="ghost"
                  className="text-ink-70 hover:text-error"
                  disabled={reject.isPending}
                  onClick={() => {
                    if (confirm(t(`Oznaczyć ${hostOf(lead.website_url)} jako stronę innej firmy?`, `Mark ${hostOf(lead.website_url)} as another business's website?`))) reject.mutate(hostOf(lead.website_url));
                  }}
                >
                  <Ban className="size-3" /> {t("Zgłoś błędne dopasowanie", "Report wrong match")}
                </Button>
              </span>
            </div>
          )}
          {google && (
            <GoogleResult
              lead={lead}
              data={google}
              picking={googleCheck.isPending}
              onPick={(pid) => googleCheck.mutate(pid)}
              onSave={({ verdict }) => saveFromGoogle.mutate(verdict)}
            />
          )}
          {lead.website_evidence.length > 0 && (
            <div>
              <h3 className="mb-1.5 text-xs font-semibold text-ink-70">{t("Dowody", "Evidence")}</h3>
              <ul className="space-y-1 text-sm">
                {lead.website_evidence.map((e, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="mt-2 size-1 shrink-0 rounded-full bg-ink-70" aria-hidden />
                    <span>{e}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="min-w-0">
          <h3 className="mb-1.5 text-xs font-semibold text-ink-70">{t("Co sprawdzono", "What was checked")}</h3>
          <ul className="divide-y divide-ink-12/70 rounded-lg border border-ink-12">
            {steps.map((s) => (
              <li key={s.key} className="flex min-h-10 items-center justify-between gap-2 px-3 py-1.5">
                <span className="flex min-w-0 items-center gap-2.5">
                  <span
                    aria-hidden
                    className={cn("size-2 shrink-0 rounded-full", s.done ? (s.soft ? "bg-ink-70/50" : "bg-green") : "bg-ink-12")}
                  />
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">{s.label}</span>
                    <span className="block text-xs text-ink-70">{s.text}</span>
                  </span>
                </span>
                <span className="shrink-0">{rowAction[s.key]}</span>
              </li>
            ))}
          </ul>
          {lead.coverage.manual.note && (
            <p className="mt-2 text-xs text-ink-70">
              {t("Notatka weryfikacji", "Verification note")}: {lead.coverage.manual.note}
            </p>
          )}
        </div>
      </div>

      <CheckHistory lead={lead} />
    </section>
  );
}
