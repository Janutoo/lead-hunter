"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, Loader2, MessageCircle, Save, Sparkles, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useCatalog } from "@/hooks/use-catalog";
import { api, post } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { LeadDetail } from "@/lib/types";

interface DraftOut {
  language: string;
  body: string;
  source: string;
  note: string | null;
  model?: string | null;
  provider?: string;
}

export function MessageComposer({ lead }: { lead: LeadDetail }) {
  const t = useT();
  const qc = useQueryClient();
  const { data: catalog } = useCatalog();
  const languages = catalog?.languages ?? [];
  const suggested = lead.suggested_languages;
  const [language, setLanguage] = useState(lead.drafts[0]?.language ?? suggested[0] ?? "en");
  // Follow the newest saved draft's language when the drafts list changes.
  const [seenDrafts, setSeenDrafts] = useState(lead.drafts);
  if (seenDrafts !== lead.drafts) {
    setSeenDrafts(lead.drafts);
    if (lead.drafts[0]) setLanguage(lead.drafts[0].language);
  }
  const [body, setBody] = useState(lead.drafts[0]?.body ?? "");
  const [meta, setMeta] = useState<{ provider: string; model: string | null; note: string | null }>({
    provider: lead.drafts[0]?.provider ?? "template",
    model: lead.drafts[0]?.model ?? null,
    note: null,
  });
  const [edited, setEdited] = useState(false);
  const aiReady = catalog?.capabilities.ai ?? false;
  const blocked = lead.lead_status === "NIE_KONTAKTOWAC";
  // Collapsed until needed; opened by a saved draft or a link to #wiadomosc.
  const [open, setOpen] = useState(lead.drafts.length > 0);
  useEffect(() => {
    const sync = () => {
      if (window.location.hash === "#wiadomosc") {
        setOpen(true);
        requestAnimationFrame(() => document.getElementById("wiadomosc")?.scrollIntoView({ block: "start" }));
      }
    };
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  const refresh = () => qc.invalidateQueries({ queryKey: ["lead", lead.id] });

  const template = useMutation({
    mutationFn: (lang: string) =>
      api<DraftOut>(`/leads/${lead.id}/template-draft?language=${encodeURIComponent(lang)}`),
    onSuccess: (d) => {
      setBody(d.body);
      setMeta({ provider: "template", model: null, note: d.note });
      setEdited(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const ai = useMutation({
    mutationFn: (lang: string) => post<DraftOut>(`/leads/${lead.id}/ai-draft`, { language: lang }),
    onSuccess: (d) => {
      setBody(d.body);
      setMeta({ provider: d.provider ?? "ai", model: d.model ?? null, note: d.note });
      setEdited(false);
      refresh();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const save = useMutation({
    mutationFn: () =>
      post(`/leads/${lead.id}/drafts`, {
        language,
        body,
        provider: meta.provider,
        model: meta.model,
        edited,
      }),
    onSuccess: () => {
      toast.success(t("Szkic zapisany", "Draft saved"));
      refresh();
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  // Logs that the link was opened (never that a message was sent).
  const logWa = useMutation({
    mutationFn: () => post<{ url: string }>(`/leads/${lead.id}/whatsapp`, { message: body || null }),
    onSuccess: refresh,
  });
  const openWhatsApp = () => {
    if (!lead.phone_e164) return;
    // Opened synchronously inside the click: Safari blocks pop-ups opened after an await.
    const digits = lead.phone_e164.replace(/\D/g, "");
    const url = `https://wa.me/${digits}${body ? `?text=${encodeURIComponent(body)}` : ""}`;
    window.open(url, "_blank", "noopener,noreferrer");
    logWa.mutate();
  };

  const ordered = [
    ...suggested.map((k) => languages.find((l) => l.key === k)).filter(Boolean),
    ...languages.filter((l) => !suggested.includes(l.key)),
  ] as { key: string; label: string }[];

  if (!open) {
    return (
      <section id="wiadomosc" className="scroll-mt-20 rounded-xl border border-ink-12 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div>
            <h2 className="font-bold">{t("Wiadomość WhatsApp", "WhatsApp message")}</h2>
            <p className="mt-0.5 text-xs text-ink-70">{t("Szkic do edycji. Nic nie jest wysyłane automatycznie.", "A draft to edit. Nothing is sent automatically.")}</p>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={blocked}
            onClick={() => {
              setOpen(true);
              if (!body) template.mutate(language);
            }}
          >
            <MessageCircle className="size-3.5" /> {t("Napisz wiadomość", "Write message")}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section id="wiadomosc" className="scroll-mt-20 rounded-xl border border-ink-12 bg-white">
      <header className="border-b border-ink-12 px-5 py-4">
        <h2 className="font-bold">{t("Wiadomość WhatsApp", "WhatsApp message")}</h2>
        <p className="mt-0.5 text-xs text-ink-70">
          {t("Szkic do przeczytania i edycji. Nic nie jest wysyłane automatycznie.", "A draft to read and edit. Nothing is sent automatically.")}
        </p>
      </header>
      <div className="space-y-3 px-5 py-4">
        {lead.legal_note === "pl_pke" && (
          <p className="rounded-lg bg-review-bg px-3 py-2 text-xs leading-relaxed text-review">
            {t(
              "Polska firma: marketing bezpośredni przez telefon lub komunikator wymaga jej wcześniejszej zgody (PKE, art. 398). Rozważ inny pierwszy kontakt albo prośbę o zgodę.",
              "Polish business: direct marketing by phone or messenger needs its prior consent (Electronic Communications Law, art. 398). Consider another first contact or asking for consent.",
            )}
          </p>
        )}
        {blocked && (
          <p className="rounded-lg bg-error-bg px-3 py-2 text-xs text-error">
            {t("Ta firma jest oznaczona jako „Nie kontaktować”.", "This business is marked “Do not contact”.")}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={t("Język wiadomości", "Message language")}
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="h-8 rounded-lg border border-ink-12 bg-white px-2 text-xs font-medium"
          >
            {ordered.map((l) => (
              <option key={l.key} value={l.key}>
                {l.label}
                {suggested.includes(l.key) ? ` (${t("sugerowany", "suggested")})` : ""}
              </option>
            ))}
          </select>
          <Button
            size="sm"
            variant="outline"
            onClick={() => template.mutate(language)}
            disabled={template.isPending}
          >
            {template.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Wand2 className="size-3.5" />}
            {t("Szablon", "Template")}
          </Button>
          <Button
            size="sm"
            onClick={() => ai.mutate(language)}
            disabled={!aiReady || ai.isPending}
            title={aiReady ? undefined : t("Skonfiguruj dostawcę AI w Ustawieniach", "Set up an AI provider in Settings")}
          >
            {ai.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Sparkles className="size-3.5" />}
            {body && meta.provider !== "template" ? t("Generuj ponownie", "Regenerate") : t("Przygotuj wiadomość AI", "Prepare AI message")}
          </Button>
        </div>
        <Textarea
          aria-label={t("Treść wiadomości", "Message text")}
          value={body}
          onChange={(e) => {
            setBody(e.target.value);
            setEdited(true);
          }}
          rows={9}
          placeholder={t("Wybierz szablon albo wygeneruj wiadomość AI. Tekst możesz dowolnie edytować.", "Pick a template or generate an AI message. You can edit the text freely.")}
          className="resize-y bg-white text-sm leading-relaxed"
        />
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-70">
          <span>
            {body.length} {t("znaków", "characters")}
            {meta.model ? ` · ${meta.model}` : meta.provider === "template" && body ? ` · ${t("szablon", "template")}` : ""}
            {edited ? ` · ${t("edytowano", "edited")}` : ""}
          </span>
          {meta.note && <span className="text-review">{meta.note}</span>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={!body}
            onClick={() => {
              navigator.clipboard.writeText(body);
              toast.success(t("Skopiowano wiadomość", "Message copied"));
            }}
          >
            <Copy className="size-3.5" /> {t("Kopiuj", "Copy")}
          </Button>
          <Button variant="outline" size="sm" disabled={!body || save.isPending} onClick={() => save.mutate()}>
            <Save className="size-3.5" /> {t("Zapisz szkic", "Save draft")}
          </Button>
          <Button
            size="sm"
            disabled={!lead.whatsapp_available || blocked}
            onClick={openWhatsApp}
            className="ml-auto"
          >
            <MessageCircle className="size-3.5" /> {t("Otwórz WhatsApp", "Open WhatsApp")}
          </Button>
        </div>
        <p className="text-xs leading-relaxed text-ink-70">
          {lead.whatsapp_available
            ? t(
                "Otwiera czat wa.me z wpisaną treścią. Nie wiemy, czy numer ma WhatsApp. Otwarcie linku nie oznacza wysłania – status zmień ręcznie po wysłaniu.",
                "Opens a wa.me chat with the text filled in. We do not know whether the number has WhatsApp. Opening the link does not mean sending – change the status yourself after sending.",
              )
            : t("Brak poprawnego numeru telefonu – WhatsApp niedostępny.", "No valid phone number – WhatsApp unavailable.")}
        </p>
      </div>
    </section>
  );
}
