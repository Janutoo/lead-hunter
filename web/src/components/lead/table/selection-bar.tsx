"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Loader2, RefreshCw, Search } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { post } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { LeadStatus } from "@/lib/types";
import { LEAD_STATUSES } from "../lead-status-select";

const ghost = "border-white/20 bg-transparent text-white hover:bg-white/10";

/** Sticky bar with bulk actions for the selected leads. */
export function SelectionBar({
  selected,
  onClear,
  onExport,
  onGoogle,
}: {
  selected: Set<string>;
  onClear: () => void;
  onExport: () => void;
  /** Present only when live Google checks are enabled. */
  onGoogle?: () => void;
}) {
  const t = useT();
  const qc = useQueryClient();
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["leads"] });
    qc.invalidateQueries({ queryKey: ["stats"] });
  };
  const bulk = useMutation({
    mutationFn: (s: LeadStatus) => post<{ updated: number }>("/leads/bulk-status", { ids: [...selected], lead_status: s }),
    onSuccess: (r) => {
      toast.success(
        `${t("Zmieniono status", "Status changed for")} ${r.updated} ${t.plural(r.updated, ["leada", "leadów", "leadów"], ["lead", "leads"])}`,
      );
      invalidate();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const reverify = useMutation({
    mutationFn: () => post<{ checked: number; changed: number }>("/leads/bulk-reverify", { ids: [...selected].slice(0, 50) }),
    onSuccess: (r) => {
      toast.success(t(`Sprawdzono ${r.checked}, zmiana wyniku: ${r.changed}`, `Checked ${r.checked}, result changed: ${r.changed}`));
      invalidate();
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <div className="sticky bottom-0 z-20 flex flex-wrap items-center gap-2 rounded-b-xl border-t border-ink-12 bg-ink px-3 py-2.5 text-white">
      <span className="tnum text-sm font-semibold">
        {t("Zaznaczono", "Selected")} {selected.size}
      </span>
      <button type="button" className="text-xs text-white/70 hover:text-white" onClick={onClear}>
        {t("Odznacz", "Clear selection")}
      </button>
      <span className="ml-auto flex flex-wrap items-center gap-2">
        <select
          aria-label={t("Zmień status zaznaczonych", "Change status of selected")}
          value=""
          onChange={(e) => e.target.value && bulk.mutate(e.target.value as LeadStatus)}
          className="h-8 rounded-lg border border-white/20 bg-ink px-2 text-xs font-medium text-white"
        >
          <option value="">{t("Zmień status…", "Change status…")}</option>
          {LEAD_STATUSES.map((s) => (
            <option key={s.key} value={s.key}>
              {t.x(s.label)}
            </option>
          ))}
        </select>
        <Button size="sm" variant="outline" className={ghost} onClick={onExport}>
          <Download className="size-3.5" /> {t("Eksport", "Export")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          className={ghost}
          disabled={reverify.isPending}
          onClick={() => reverify.mutate()}
          title={selected.size > 50 ? t("Sprawdzonych zostanie pierwsze 50", "Only the first 50 are checked") : undefined}
        >
          {reverify.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
          {t("Sprawdź strony ponownie", "Check websites again")}
        </Button>
        {onGoogle && (
          <Button size="sm" className="bg-mint text-ink hover:bg-mint/90" onClick={onGoogle}>
            <Search className="size-3.5" /> {t("Sprawdź w Google (≤ 25)", "Check in Google (≤ 25)")}
          </Button>
        )}
      </span>
    </div>
  );
}
