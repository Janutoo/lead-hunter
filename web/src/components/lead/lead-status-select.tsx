"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { patch } from "@/lib/api";
import { useT, type Text } from "@/lib/i18n";
import type { Lead, LeadStatus } from "@/lib/types";
import { cn } from "cn";

export const LEAD_STATUSES: { key: LeadStatus; label: Text }[] = [
  { key: "NOWY", label: { pl: "Nowy", en: "New" } },
  { key: "DO_SPRAWDZENIA", label: { pl: "Do sprawdzenia", en: "To check" } },
  { key: "WARTO_SKONTAKTOWAC", label: { pl: "Warto skontaktować", en: "Worth contacting" } },
  { key: "WIADOMOSC_PRZYGOTOWANA", label: { pl: "Wiadomość przygotowana", en: "Message ready" } },
  { key: "SKONTAKTOWANO", label: { pl: "Skontaktowano", en: "Contacted" } },
  { key: "ODPOWIEDZIAL", label: { pl: "Odpowiedział", en: "Replied" } },
  { key: "ZAINTERESOWANY", label: { pl: "Zainteresowany", en: "Interested" } },
  { key: "NIEZAINTERESOWANY", label: { pl: "Niezainteresowany", en: "Not interested" } },
  { key: "KLIENT", label: { pl: "Klient", en: "Client" } },
  { key: "NIE_KONTAKTOWAC", label: { pl: "Nie kontaktować", en: "Do not contact" } },
];

const DOT: Partial<Record<LeadStatus, string>> = {
  WARTO_SKONTAKTOWAC: "bg-green",
  WIADOMOSC_PRZYGOTOWANA: "bg-mint",
  SKONTAKTOWANO: "bg-ink/50",
  ODPOWIEDZIAL: "bg-green",
  ZAINTERESOWANY: "bg-green",
  KLIENT: "bg-green",
  NIE_KONTAKTOWAC: "bg-error",
  NIEZAINTERESOWANY: "bg-ink/30",
};

export function LeadStatusSelect({ lead, className }: { lead: Pick<Lead, "id" | "lead_status">; className?: string }) {
  const t = useT();
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: (s: LeadStatus) => patch<Lead>(`/leads/${lead.id}`, { lead_status: s }),
    onSuccess: (_, s) => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead", lead.id] });
      toast.success(`${t("Status zmieniony", "Status changed")}: ${t.x(LEAD_STATUSES.find((x) => x.key === s)?.label ?? { pl: s, en: s })}`);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <span className={cn("relative inline-flex items-center", className)}>
      <span
        className={cn("pointer-events-none absolute left-2 size-1.5 rounded-full", DOT[lead.lead_status] ?? "bg-ink-12")}
        aria-hidden
      />
      <select
        aria-label={t("Status leada", "Lead status")}
        value={lead.lead_status}
        disabled={m.isPending}
        onChange={(e) => m.mutate(e.target.value as LeadStatus)}
        onClick={(e) => e.stopPropagation()}
        className="h-7 max-w-[9.5rem] cursor-pointer appearance-none truncate rounded-md border border-transparent bg-transparent pr-2 pl-5 text-xs font-medium text-ink hover:border-ink-12 hover:bg-white focus-visible:border-green"
      >
        {LEAD_STATUSES.map((s) => (
          <option key={s.key} value={s.key}>
            {t.x(s.label)}
          </option>
        ))}
      </select>
    </span>
  );
}
