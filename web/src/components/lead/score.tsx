"use client";

import { useT, type Text } from "@/lib/i18n";
import { cn } from "cn";

const BAND: Record<string, { label: Text; bar: string; text: string }> = {
  very_high: { label: { pl: "Bardzo wysoki", en: "Very high" }, bar: "bg-green", text: "text-green" },
  high: { label: { pl: "Wysoki", en: "High" }, bar: "bg-green/75", text: "text-green" },
  medium: { label: { pl: "Średni", en: "Medium" }, bar: "bg-ink/35", text: "text-ink" },
  low: { label: { pl: "Niski", en: "Low" }, bar: "bg-ink/15", text: "text-ink-70" },
};

export function bandLabel(band: string | null): Text {
  if (!band) return { pl: "–", en: "–" };
  return BAND[band]?.label ?? { pl: band, en: band };
}

export function ScoreMeter({
  score,
  band,
  showLabel = false,
}: {
  score: number | null;
  band: string | null;
  showLabel?: boolean;
}) {
  const t = useT();
  if (score === null) return <span className="text-xs text-ink-70">–</span>;
  const b = BAND[band ?? "low"] ?? BAND.low;
  return (
    <span className="inline-flex items-center gap-2" title={`${t("Potencjał", "Potential")}: ${t.x(b.label)}`}>
      <span className={cn("tnum w-7 text-right text-sm font-bold", b.text)}>{score}</span>
      <span className="relative h-1.5 w-14 overflow-hidden rounded-full bg-ink-12" aria-hidden>
        <span className={cn("absolute inset-y-0 left-0 rounded-full", b.bar)} style={{ width: `${score}%` }} />
      </span>
      {showLabel && <span className="text-xs text-ink-70">{t.x(b.label)}</span>}
    </span>
  );
}
