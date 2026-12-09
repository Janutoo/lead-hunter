"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { PageHeader } from "@/components/shell/app-shell";
import { useT, type Text } from "@/lib/i18n";
import { cn } from "cn";

interface Integration {
  key: string;
  label: string;
  status: "connected" | "not_configured" | "error" | "unavailable";
  detail: string;
  required: boolean;
}

const STATUS: Record<Integration["status"], { label: Text; cls: string }> = {
  connected: { label: { pl: "Połączono", en: "Connected" }, cls: "bg-mint-18 text-green" },
  not_configured: { label: { pl: "Nie skonfigurowano", en: "Not configured" }, cls: "bg-paper text-ink-70" },
  error: { label: { pl: "Błąd konfiguracji", en: "Configuration error" }, cls: "bg-error-bg text-error" },
  unavailable: { label: { pl: "Niedostępne", en: "Unavailable" }, cls: "bg-paper text-ink-70" },
};

const HOW: Record<string, Text> = {
  brave: {
    pl: "Ustaw BRAVE_API_KEY w .env. Wyniki wyszukiwania są używane tylko na bieżąco i nie są zapisywane.",
    en: "Set BRAVE_API_KEY in .env. Search results are used on the fly only and are never stored.",
  },
  google: {
    pl: "Ustaw GOOGLE_PLACES_API_KEY. Dane Google są pokazywane na żywo; w bazie zapisujemy tylko place_id.",
    en: "Set GOOGLE_PLACES_API_KEY. Google data is shown live; only the place_id is stored.",
  },
  ai: {
    pl: "Ustaw AI_PROVIDER_DRAFT (anthropic, openai, openrouter, ollama) i klucz API.",
    en: "Set AI_PROVIDER_DRAFT (anthropic, openai, openrouter, ollama) and an API key.",
  },
  sheets: {
    pl: "Ustaw GOOGLE_SHEETS_CREDENTIALS_JSON (konto serwisowe). Eksport CSV i Excel działa bez tego.",
    en: "Set GOOGLE_SHEETS_CREDENTIALS_JSON (service account). CSV and Excel export work without it.",
  },
};

interface AISettings {
  purposes: Record<"draft" | "offer", { provider: string; model: string | null; ready: boolean; reason: string }>;
  providers: { key: string; ready: boolean }[];
  month_cost_usd: number;
  monthly_budget_usd: number | null;
}

const PURPOSE: Record<"draft" | "offer", Text> = {
  draft: { pl: "Wiadomości WhatsApp (tani model)", en: "WhatsApp messages (cheap model)" },
  offer: { pl: "Propozycje ofert (mocniejszy model)", en: "Offer proposals (stronger model)" },
};

function AIPurposeRow({ purpose, data }: { purpose: "draft" | "offer"; data: AISettings }) {
  const t = useT();
  const qc = useQueryClient();
  const cur = data.purposes[purpose];
  const [provider, setProvider] = useState(cur.provider);
  const [model, setModel] = useState(cur.model ?? "");
  const save = useMutation({
    mutationFn: () =>
      api("/ai/settings", { method: "PUT", body: JSON.stringify({ purpose, provider, model: model || null }) }),
    onSuccess: () => {
      toast.success(t("Zapisano ustawienia AI", "AI settings saved"));
      qc.invalidateQueries({ queryKey: ["ai-settings"] });
      qc.invalidateQueries({ queryKey: ["catalog"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <div className="grid gap-2 border-b border-ink-12/70 py-3 last:border-b-0 sm:grid-cols-[1fr_150px_200px_auto] sm:items-center">
      <div>
        <p className="text-sm font-semibold">{t.x(PURPOSE[purpose])}</p>
        <p className={cn("text-xs", cur.ready ? "text-green" : "text-ink-70")}>{cur.ready ? t("Gotowe", "Ready") : cur.reason}</p>
      </div>
      <select
        aria-label={t("Dostawca", "Provider")}
        value={provider}
        onChange={(e) => setProvider(e.target.value)}
        className="h-9 rounded-lg border border-ink-12 bg-white px-2 text-sm"
      >
        <option value="none">{t("Wyłączone", "Off")}</option>
        {data.providers.map((p) => (
          <option key={p.key} value={p.key}>
            {p.key}
            {p.ready ? "" : t(" (brak klucza)", " (no key)")}
          </option>
        ))}
      </select>
      <Input aria-label="Model" value={model} onChange={(e) => setModel(e.target.value)} placeholder={t("domyślny", "default")} className="h-9 bg-white" />
      <Button size="sm" variant="outline" onClick={() => save.mutate()} disabled={save.isPending}>
        {t("Zapisz", "Save")}
      </Button>
    </div>
  );
}

function AISection() {
  const t = useT();
  const { data } = useQuery({ queryKey: ["ai-settings"], queryFn: () => api<AISettings>("/ai/settings") });
  if (!data) return null;
  return (
    <section className="rounded-xl border border-ink-12 bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-12 px-5 py-3.5">
        <h2 className="font-bold">AI</h2>
        <span className="tnum text-xs text-ink-70">
          {t("Koszt w tym miesiącu", "Cost this month")}: ${data.month_cost_usd.toFixed(4)}
          {data.monthly_budget_usd !== null
            ? t(` z ${data.monthly_budget_usd} USD budżetu`, ` of ${data.monthly_budget_usd} USD budget`)
            : ""}
        </span>
      </header>
      <div className="px-5 py-1">
        <AIPurposeRow purpose="draft" data={data} />
        <AIPurposeRow purpose="offer" data={data} />
      </div>
      <p className="border-t border-ink-12 px-5 py-3 text-xs text-ink-70">
        {t(
          "Klucze API ustawiasz w pliku .env (ANTHROPIC_API_KEY, OPENAI_API_KEY, OPENROUTER_API_KEY; Ollama działa lokalnie bez klucza). Domyślnie: Claude Haiku 5.5 dla wiadomości i Claude Sonnet 5.5 dla ofert.",
          "API keys go in the .env file (ANTHROPIC_API_KEY, OPENAI_API_KEY, OPENROUTER_API_KEY; Ollama runs locally without a key). Defaults: Claude Haiku 5.5 for messages and Claude Sonnet 5.5 for offers.",
        )}
      </p>
    </section>
  );
}

export default function Page() {
  const t = useT();
  const { data } = useQuery({
    queryKey: ["integrations"],
    queryFn: () =>
      api<{
        items: Integration[];
        overture_extracts: { location_key: string; release: string; radius_m: number; rows: number; synced_at: string }[];
      }>("/integrations"),
  });
  return (
    <div className="mx-auto max-w-[1000px] space-y-5">
      <PageHeader
        title={t("Ustawienia i integracje", "Settings and integrations")}
        description={t(
          "Darmowe źródła działają bez konfiguracji. Płatne integracje tylko rozszerzają możliwości.",
          "Free sources work with no setup. Paid integrations only add capabilities.",
        )}
      />
      <ul className="divide-y divide-ink-12 rounded-xl border border-ink-12 bg-white">
        {data?.items.map((i) => (
          <li key={i.key} className="flex flex-wrap items-start justify-between gap-3 px-5 py-4">
            <div className="min-w-0 max-w-xl">
              <p className="font-semibold">
                {i.label}
                {i.required && <span className="ml-2 text-xs font-normal text-ink-70">{t("podstawowe źródło", "core source")}</span>}
              </p>
              <p className="mt-0.5 text-sm text-ink-70">{i.detail}</p>
              {i.status === "not_configured" && HOW[i.key] && <p className="mt-1 text-xs text-ink-70">{t.x(HOW[i.key])}</p>}
            </div>
            <span className={cn("rounded-md px-2 py-1 text-xs font-semibold", STATUS[i.status].cls)}>
              {t.x(STATUS[i.status].label)}
            </span>
          </li>
        ))}
      </ul>
      <AISection />
      {data && data.overture_extracts.length > 0 && (
        <section className="rounded-xl border border-ink-12 bg-white">
          <h2 className="border-b border-ink-12 px-5 py-3.5 font-bold">{t("Lokalne dane Overture", "Local Overture data")}</h2>
          <table className="w-full text-sm">
            <tbody>
              {data.overture_extracts.map((e) => (
                <tr key={e.location_key} className="border-b border-ink-12/70 last:border-b-0">
                  <td className="px-5 py-2">{e.location_key}</td>
                  <td className="px-5 py-2 text-ink-70">{t("wydanie", "release")} {e.release}</td>
                  <td className="tnum px-5 py-2 text-right">{t.num(e.rows)} {t("miejsc", "places")}</td>
                  <td className="tnum px-5 py-2 text-right text-ink-70">{t.dateTime(e.synced_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <section className="rounded-xl border border-ink-12 bg-white px-5 py-4 text-sm leading-relaxed text-ink-70">
        <h2 className="mb-1 font-bold text-ink">{t("Źródła i licencje", "Sources and licences")}</h2>
        {t(
          "Dane: © OpenStreetMap contributors (ODbL 1.0) oraz Overture Maps Foundation (CDLA-Permissive-2.0 / Apache-2.0, zależnie od źródła). Liczba opinii i oceny nie są zapisywane. Publiczny numer telefonu nie oznacza zgody na marketing ani aktywnego konta WhatsApp.",
          "Data: © OpenStreetMap contributors (ODbL 1.0) and Overture Maps Foundation (CDLA-Permissive-2.0 / Apache-2.0, depending on the source). Review counts and ratings are not stored. A public phone number does not mean consent to marketing or an active WhatsApp account.",
        )}
      </section>
    </div>
  );
}
