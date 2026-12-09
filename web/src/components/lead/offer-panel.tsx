"use client";

import { useMutation } from "@tanstack/react-query";
import { Copy, FileText, Loader2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useCatalog } from "@/hooks/use-catalog";
import { post } from "@/lib/api";
import { useT, type Translator } from "@/lib/i18n";
import type { LeadDetail } from "@/lib/types";

interface Offer {
  summary: string;
  reasons: string[];
  website_type: string;
  sections: string[];
  languages: string[];
  features: string[];
  intro_message: string;
  proposal_outline: string[];
  to_verify: string[];
}

const heading = (t: Translator) => ({
  reasons: t("Dlaczego strona może pomóc", "Why a website could help"),
  type: t("Rodzaj strony", "Website type"),
  sections: t("Sekcje", "Sections"),
  languages: t("Wersje językowe", "Language versions"),
  features: t("Funkcje", "Features"),
  outline: t("Zarys oferty", "Proposal outline"),
  intro: t("Wiadomość wstępna", "Intro message"),
  verify: t("Sprawdź przed kontaktem", "Check before contacting"),
});

function toMarkdown(name: string, o: Offer, t: Translator): string {
  const h = heading(t);
  const list = (xs: string[]) => xs.map((x) => `- ${x}`).join("\n");
  return [
    `# ${t("Propozycja strony", "Website proposal")}: ${name}`,
    o.summary,
    `## ${h.reasons}\n${list(o.reasons)}`,
    `## ${h.type}\n${o.website_type}`,
    `## ${h.sections}\n${list(o.sections)}`,
    `## ${h.languages}\n${list(o.languages)}`,
    `## ${h.features}\n${list(o.features)}`,
    `## ${h.outline}\n${o.proposal_outline.map((x, i) => `${i + 1}. ${x}`).join("\n")}`,
    `## ${h.intro}\n${o.intro_message}`,
    `## ${h.verify}\n${list(o.to_verify)}`,
  ].join("\n\n");
}

function Block({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <h3 className="text-xs font-semibold text-ink-70">{title}</h3>
      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">
        {items.map((x, i) => (
          <li key={i}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

export function OfferPanel({ lead }: { lead: LeadDetail }) {
  const t = useT();
  const h = heading(t);
  const { data: catalog } = useCatalog();
  const [offer, setOffer] = useState<Offer | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const language = lead.suggested_languages[0] ?? "en";
  const gen = useMutation({
    mutationFn: () => post<{ offer: Offer; model: string }>(`/leads/${lead.id}/ai-offer`, { language }),
    onSuccess: (r) => {
      setOffer(r.offer);
      setModel(r.model);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const aiReady = catalog?.capabilities.ai ?? false;
  // Hidden until an AI provider is configured (Ustawienia keeps the link).
  if (!aiReady) return null;

  return (
    <section className="rounded-xl border border-ink-12 bg-white">
      <header className="flex items-center justify-between gap-2 border-b border-ink-12 px-5 py-3.5">
        <h2 className="font-bold">{t("Propozycja oferty", "Offer proposal")}</h2>
        <Button
          size="sm"
          variant={offer ? "outline" : "default"}
          disabled={!aiReady || gen.isPending}
          onClick={() => gen.mutate()}
          title={aiReady ? undefined : t("Skonfiguruj dostawcę AI w Ustawieniach", "Set up an AI provider in Settings")}
        >
          {gen.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <FileText className="size-3.5" />}
          {offer ? t("Przygotuj ponownie", "Prepare again") : t("Przygotuj ofertę", "Prepare offer")}
        </Button>
      </header>
      <div className="space-y-4 px-5 py-4">
        {!offer && (
          <p className="text-sm text-ink-70">
            {aiReady
              ? t(
                  "AI przygotuje zarys strony i oferty wyłącznie na podstawie znanych faktów o firmie, z listą rzeczy do sprawdzenia.",
                  "AI drafts a website and offer outline from known facts about the business only, with a list of things to check.",
                )
              : t("Funkcja wymaga skonfigurowanego dostawcy AI (Ustawienia).", "This needs an AI provider (Settings).")}
          </p>
        )}
        {offer && (
          <>
            <p className="text-sm leading-relaxed">{offer.summary}</p>
            <Block title={h.reasons} items={offer.reasons} />
            <div>
              <h3 className="text-xs font-semibold text-ink-70">{h.type}</h3>
              <p className="mt-1 text-sm">{offer.website_type}</p>
            </div>
            <Block title={h.sections} items={offer.sections} />
            <Block title={h.languages} items={offer.languages} />
            <Block title={h.features} items={offer.features} />
            <Block title={h.outline} items={offer.proposal_outline} />
            <div>
              <h3 className="text-xs font-semibold text-ink-70">{h.intro}</h3>
              <p className="mt-1 rounded-lg bg-paper px-3 py-2 text-sm whitespace-pre-line">{offer.intro_message}</p>
            </div>
            <div className="rounded-lg bg-review-bg px-3 py-2">
              <Block title={h.verify} items={offer.to_verify} />
            </div>
            <div className="flex items-center justify-between text-xs text-ink-70">
              <span>{model}</span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  navigator.clipboard.writeText(toMarkdown(lead.name, offer, t));
                  toast.success(t("Skopiowano ofertę (Markdown)", "Offer copied (Markdown)"));
                }}
              >
                <Copy className="size-3.5" /> {t("Kopiuj", "Copy")}
              </Button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
