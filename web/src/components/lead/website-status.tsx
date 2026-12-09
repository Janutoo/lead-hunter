"use client";

import { cn } from "cn";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { hostOf } from "@/lib/format";
import { useT, type Text, type Translator } from "@/lib/i18n";
import type { Coverage, Opportunity, WebsiteState } from "@/lib/types";

/*
 * Website verification vocabulary (Website Verification 2.0). Seven display states in three
 * tones, decided on the server (website_state):
 *   site        – the business has a website
 *   check       – a person must look before contacting
 *   opportunity – no working website (the reason to reach out)
 */
const TONE: Record<WebsiteState["tone"], { dot: string; text: string; ring: string }> = {
  site: { dot: "bg-ink-70", text: "text-ink", ring: "ring-ink-12 bg-white" },
  check: { dot: "bg-[#c98a00]", text: "text-review", ring: "ring-[#f3dfa8] bg-review-bg" },
  opportunity: { dot: "bg-green", text: "text-green", ring: "ring-line bg-mint-18" },
  neutral: { dot: "bg-ink-12", text: "text-ink-70", ring: "ring-ink-12 bg-paper" },
};

export function WebsiteStateBadge({
  state,
  className,
  withDetail = false,
}: {
  state: WebsiteState;
  className?: string;
  withDetail?: boolean;
}) {
  const t = TONE[state.tone] ?? TONE.neutral;
  return (
    <span
      className={cn(
        "inline-flex h-6 max-w-full items-center gap-1.5 rounded-md px-2 text-xs font-semibold whitespace-nowrap ring-1 ring-inset",
        t.ring,
        t.text,
        className,
      )}
      title={state.detail ?? undefined}
    >
      <span className={cn("size-1.5 shrink-0 rounded-full", t.dot)} aria-hidden />
      <span className="truncate">{state.label}</span>
      {withDetail && state.detail && <span className="truncate font-normal opacity-80">· {state.detail}</span>}
    </span>
  );
}

export const OPPORTUNITY: Record<Opportunity, { label: Text; cls: string }> = {
  new_site: { label: { pl: "Nowa strona", en: "New website" }, cls: "text-green" },
  redesign: { label: { pl: "Redesign", en: "Redesign" }, cls: "text-ink" },
  insufficient: { label: { pl: "Za mało danych", en: "Not enough data" }, cls: "text-ink-70" },
  none: { label: { pl: "Brak szansy", en: "No opportunity" }, cls: "text-ink-70" },
};

export function OpportunityTag({ type, className }: { type: Opportunity | null; className?: string }) {
  const t = useT();
  if (!type) return null;
  const o = OPPORTUNITY[type];
  return <span className={cn("text-[11px] font-semibold whitespace-nowrap", o.cls, className)}>{t.x(o.label)}</span>;
}

/** A domain as text: struck through when the site does not work, never a link by itself. */
export function DomainLabel({ url, dead, className }: { url: string | null; dead?: boolean; className?: string }) {
  const t = useT();
  if (!url) return null;
  return (
    <span className={cn("max-w-full truncate text-xs text-ink-70", className)}>
      <span className={cn(dead && "line-through decoration-ink-70/60")}>{hostOf(url)}</span>
      {dead && <span className="no-underline"> ({t("nie działa", "down")})</span>}
    </span>
  );
}

type Step = { key: keyof Coverage; label: string; done: boolean; text: string; soft?: boolean };

export function coverageSteps(c: Coverage, t: Translator): Step[] {
  return [
    {
      key: "sources",
      label: t("Źródła", "Sources"),
      done: c.sources.done,
      text: c.sources.done
        ? `${t("Dane mapowe", "Map data")}: ${c.sources.providers.join(", ")}`
        : t("Brak danych źródłowych", "No source data"),
    },
    {
      key: "probe",
      label: t("Domeny", "Domains"),
      done: c.probe.done,
      text: c.probe.done
        ? `${t("Sprawdzenie stron i domen", "Websites and domains checked")}: ${t.date(c.probe.at)}`
        : t("Domeny nie sprawdzone", "Domains not checked"),
    },
    {
      key: "google",
      label: "Google",
      done: c.google.done,
      soft: true,
      text: c.google.done
        ? t(`Google: sprawdzono ${t.date(c.google.at)} – wynik nie jest przechowywany`, `Google: checked ${t.date(c.google.at)} – the result is not stored`)
        : t("Google: nie sprawdzono", "Google: not checked"),
    },
    {
      key: "brave",
      label: "Brave",
      done: c.brave.done,
      text: c.brave.done ? t("Wyszukiwarka Brave: sprawdzono", "Brave Search: checked") : t("Brave: nie sprawdzono", "Brave: not checked"),
    },
    {
      key: "manual",
      label: t("Ręcznie", "Manual"),
      done: c.manual.done,
      text: c.manual.done
        ? `${t("Ręcznie", "Manual")}: ${c.manual.source_label ?? t("inne", "other")}, ${t.date(c.manual.at)}`
        : t("Ręcznie: nie zweryfikowano", "Manual: not verified"),
    },
  ];
}

/** Five-step coverage indicator: what was checked before the state above was decided. */
export function CoverageDots({ coverage, className }: { coverage: Coverage; className?: string }) {
  const t = useT();
  const steps = coverageSteps(coverage, t);
  return (
    <Tooltip>
      <TooltipTrigger
        render={<span />}
        className={cn("inline-flex items-center gap-[3px] align-middle", className)}
        aria-label={steps.map((s) => s.text).join(". ")}
      >
        {steps.map((s) => (
          <span
            key={s.key}
            aria-hidden
            className={cn(
              "h-2.5 w-1.5 rounded-[2px]",
              s.done ? (s.soft ? "bg-ink-70/50" : s.key === "manual" ? "bg-green" : "bg-green/60") : "bg-ink-12",
            )}
          />
        ))}
      </TooltipTrigger>
      <TooltipContent side="bottom" className="flex-col items-start gap-0.5">
        {steps.map((s) => (
          <span key={s.key} className={s.done ? "" : "opacity-60"}>
            {s.done ? "✓" : "–"} {s.text}
          </span>
        ))}
      </TooltipContent>
    </Tooltip>
  );
}
