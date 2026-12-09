"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { post } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { LeadDetail, ManualVerdict, UrlCheckResult } from "@/lib/types";
import { cn } from "cn";
import { SOURCES, VERDICTS } from "./labels";

export function ManualVerifyDialog({
  lead,
  open,
  onOpenChange,
  preset,
}: {
  lead: LeadDetail;
  open: boolean;
  onOpenChange: (v: boolean) => void;
  preset?: { verdict?: ManualVerdict; source?: string; url?: string };
}) {
  const t = useT();
  const qc = useQueryClient();
  const [verdict, setVerdict] = useState<ManualVerdict>(preset?.verdict ?? "has_site");
  const [source, setSource] = useState(preset?.source ?? "website");
  const [url, setUrl] = useState(preset?.url ?? lead.website_url ?? "");
  const [note, setNote] = useState("");
  const [check, setCheck] = useState<UrlCheckResult | null>(null);
  const [force, setForce] = useState(false);
  const fromGoogle = source === "google_maps";

  const test = useMutation({
    mutationFn: () => post<UrlCheckResult>(`/leads/${lead.id}/website/check-url`, { url }),
    onSuccess: setCheck,
    onError: (e: Error) => toast.error(e.message),
  });
  const save = useMutation({
    mutationFn: () =>
      post(`/leads/${lead.id}/website/verdict`, {
        verdict,
        source,
        url: verdict === "has_site" && !fromGoogle ? url || null : null,
        note: note || null,
        confirm_without_signals: force || (verdict === "has_site" && !url),
      }),
    onSuccess: () => {
      toast.success(t("Zapisano weryfikację ręczną", "Manual verification saved"));
      qc.invalidateQueries({ queryKey: ["lead", lead.id] });
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      onOpenChange(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("Weryfikacja ręczna strony", "Manual website verification")}</DialogTitle>
          <DialogDescription>
            {t(
              "Twoja decyzja zastępuje wynik automatyczny i nie zmieni się przy kolejnych skanach.",
              "Your decision replaces the automatic result and will not change on later scans.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <fieldset>
            <legend className="mb-1.5 text-xs font-semibold text-ink-70">{t("Wynik", "Result")}</legend>
            <div className="grid grid-cols-3 gap-1 rounded-lg border border-ink-12 p-0.5" role="radiogroup">
              {VERDICTS.map((v) => (
                <button
                  key={v.key}
                  type="button"
                  role="radio"
                  aria-checked={verdict === v.key}
                  onClick={() => setVerdict(v.key)}
                  className={cn(
                    "h-8 rounded-md text-xs font-semibold",
                    verdict === v.key ? "bg-ink text-white" : "text-ink-70 hover:text-ink",
                  )}
                >
                  {t.x(v.label)}
                </button>
              ))}
            </div>
          </fieldset>
          <label className="block">
            <span className="mb-1.5 block text-xs font-semibold text-ink-70">{t("Skąd to wiesz", "How do you know")}</span>
            <select
              value={source}
              onChange={(e) => setSource(e.target.value)}
              className="h-9 w-full rounded-lg border border-ink-12 bg-white px-2 text-sm"
            >
              {SOURCES.map((s) => (
                <option key={s.key} value={s.key}>
                  {t.x(s.label)}
                </option>
              ))}
            </select>
          </label>
          {verdict === "has_site" && (
            <div>
              <span className="mb-1.5 block text-xs font-semibold text-ink-70">{t("Adres strony", "Website address")}</span>
              {fromGoogle ? (
                <p className="rounded-lg bg-paper px-3 py-2 text-xs text-ink-70">
                  {t(
                    "Adresu z Google Maps nie zapisujemy (warunki Google). Zapiszemy tylko Twoją decyzję „ma stronę”.",
                    "Addresses from Google Maps are not stored (Google's terms). Only your “has a website” decision is saved.",
                  )}
                </p>
              ) : (
                <>
                  <div className="flex gap-2">
                    <Input
                      value={url}
                      onChange={(e) => {
                        setUrl(e.target.value);
                        setCheck(null);
                      }}
                      placeholder={t("np. hotel-przyklad.pl", "e.g. example-hotel.com")}
                      className="bg-white"
                      aria-label={t("Adres strony", "Website address")}
                    />
                    <Button variant="outline" onClick={() => test.mutate()} disabled={url.length < 4 || test.isPending}>
                      {test.isPending ? <Loader2 className="size-4 animate-spin" /> : <ShieldCheck className="size-4" />}
                      {t("Sprawdź", "Check")}
                    </Button>
                  </div>
                  {check && (
                    <p className={cn("mt-2 text-xs", check.alive ? "text-green" : "text-review")}>
                      {check.text}
                      {check.title ? ` · „${check.title}”` : ""}
                      {check.phone_match ? ` · ${t("telefon zgodny", "phone matches")}` : ""}
                    </p>
                  )}
                  {check && !check.alive && (
                    <label className="mt-2 flex items-center gap-2 text-xs">
                      <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
                      {t("Potwierdzam, że to strona tej firmy, mimo braku odpowiedzi", "I confirm this is the business's website, even though it does not respond")}
                    </label>
                  )}
                </>
              )}
            </div>
          )}
          <label className="block">
            <span className="mb-1.5 block text-xs font-semibold text-ink-70">{t("Notatka (opcjonalnie)", "Note (optional)")}</span>
            <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className="bg-white" />
          </label>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t("Anuluj", "Cancel")}
          </Button>
          <Button onClick={() => save.mutate()} disabled={save.isPending}>
            {save.isPending && <Loader2 className="size-4 animate-spin" />}
            {t("Zapisz weryfikację", "Save verification")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

