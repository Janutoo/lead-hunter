"use client";

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { api, post } from "@/lib/api";
import { useT, type Text } from "@/lib/i18n";
import type { GoogleCheck, GoogleQuota } from "@/lib/types";

type BulkItem = GoogleCheck & { id: string; name: string; city?: string | null; error?: string };

const RESULT: Record<string, Text> = {
  confirmed: { pl: "Google podaje działającą stronę", en: "Google lists a working website" },
  likely: { pl: "Google podaje stronę – bez jednoznacznego potwierdzenia", en: "Google lists a website – not clearly confirmed" },
  dead: { pl: "Google podaje stronę, która nie działa", en: "Google lists a website that is down" },
  unchecked: { pl: "Strona z Google nie odpowiedziała", en: "The website from Google did not respond" },
  profile: { pl: "Google wskazuje profil lub portal", en: "Google points to a profile or portal" },
  none: { pl: "Google nie podaje strony", en: "Google lists no website" },
};

/**
 * Capped Google check for selected leads (≤ 25), run only on click, with a cost preview.
 * Results are shown once and not stored; lasting changes are made per lead as manual verdicts.
 */
export function GoogleBulkDialog({
  ids,
  open,
  onOpenChange,
}: {
  ids: string[];
  open: boolean;
  onOpenChange: (v: boolean) => void;
}) {
  const t = useT();
  const qc = useQueryClient();
  const take = ids.slice(0, 25);
  const quota = useQuery({
    queryKey: ["google-quota", take.length],
    queryFn: () => api<GoogleQuota>(`/google/quota?n=${take.length}`),
    enabled: open,
  });
  const run = useMutation({
    mutationFn: () => post<{ items: BulkItem[]; stopped: string | null; quota: GoogleQuota }>("/google/bulk", { ids: take }),
    onSuccess: (r) => {
      if (r.stopped) toast.warning(r.stopped);
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const q = quota.data;

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        onOpenChange(v);
        if (!v) run.reset();
      }}
    >
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {t("Sprawdź w Google", "Check in Google")} ({take.length})
          </DialogTitle>
          <DialogDescription>
            {t(
              "Wyszukanie firmy i sprawdzenie strony podanej w Google. Wyniki są pokazywane tylko teraz i nie są zapisywane. Status leada zmienisz, zapisując weryfikację ręczną w szczegółach firmy.",
              "Looks the business up and checks the website Google lists. Results are shown only now and are not stored. Change a lead's status by saving a manual verification in its details.",
            )}
            {ids.length > 25 &&
              ` ${t(`Sprawdzonych zostanie pierwsze 25 z ${ids.length} zaznaczonych.`, `Only the first 25 of ${ids.length} selected are checked.`)}`}
          </DialogDescription>
        </DialogHeader>

        {!run.data && q && (
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 rounded-lg bg-paper px-4 py-3 text-sm">
            {Object.entries(q.sku).map(([k, s]) => (
              <div key={k} className="contents">
                <dt className="text-ink-70">
                  {s.label}:{" "}
                  {t(
                    `wykorzystano ${t.num(s.used)} z ${t.num(s.cap)} w tym miesiącu`,
                    `${t.num(s.used)} of ${t.num(s.cap)} used this month`,
                  )}
                </dt>
                <dd className="tnum text-right">+{s.needed}</dd>
              </div>
            ))}
            <dt className="border-t border-ink-12 pt-1.5 font-semibold">{t("Szacowany koszt", "Estimated cost")}</dt>
            <dd className="tnum border-t border-ink-12 pt-1.5 text-right font-semibold">
              {q.est_cost_usd === 0 ? t("0 USD (w darmowym limicie)", "0 USD (within the free limit)") : `${q.est_cost_usd.toFixed(2)} USD`}
            </dd>
          </dl>
        )}

        {run.data && (
          <ul className="max-h-80 divide-y divide-ink-12/70 overflow-y-auto rounded-lg border border-ink-12 text-sm">
            {run.data.items.map((it) => (
              <li key={it.id} className="flex items-center justify-between gap-3 px-3 py-2">
                <span className="min-w-0">
                  <Link href={`/leady/${it.id}#weryfikacja`} className="block truncate font-semibold hover:text-green">
                    {it.name}
                  </Link>
                  <span className="block truncate text-xs text-ink-70">
                    {it.error
                      ? it.error
                      : it.website
                        ? `${RESULT[it.website.verdict] ? t.x(RESULT[it.website.verdict]) : it.website.text}${it.website.host ? ` · ${it.website.host}` : ""}`
                        : it.decision === "ambiguous"
                          ? t("Kilka możliwych miejsc – wybierz w szczegółach", "Several possible places – pick one in the details")
                          : t("Brak pasującego miejsca w Google", "No matching place in Google")}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}

        <DialogFooter>
          {run.data ? (
            <Button onClick={() => onOpenChange(false)}>{t("Zamknij", "Close")}</Button>
          ) : (
            <>
              <Button variant="ghost" onClick={() => onOpenChange(false)}>
                {t("Anuluj", "Cancel")}
              </Button>
              <Button onClick={() => run.mutate()} disabled={run.isPending || !q?.enabled}>
                {run.isPending && <Loader2 className="size-4 animate-spin" />}
                {t(`Sprawdź ${take.length} w Google`, `Check ${take.length} in Google`)}
              </Button>
            </>
          )}
        </DialogFooter>
        <p className="text-[11px] text-ink-70">{t("Dane: Google Maps · na żywo, niezapisywane", "Data: Google Maps · live, not stored")}</p>
      </DialogContent>
    </Dialog>
  );
}
