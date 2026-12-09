"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { useCatalog } from "@/hooks/use-catalog";
import { api, patch, post } from "@/lib/api";
import { useT, type Text } from "@/lib/i18n";
import { cn } from "cn";

interface Schedule {
  id: number;
  name: string;
  cron: string;
  enabled: boolean;
  country_label: string;
  location_labels: string[];
  industry_labels: string[];
  last_run_at: string | null;
  next_run_at: string | null;
  last_job_id: string | null;
}

const PRESETS: { cron: string; label: Text }[] = [
  { cron: "0 6 * * *", label: { pl: "Codziennie o 6:00", en: "Daily at 6:00" } },
  { cron: "0 6 * * 1", label: { pl: "W poniedziałki o 6:00", en: "Mondays at 6:00" } },
  { cron: "0 6 1 * *", label: { pl: "1. dnia miesiąca o 6:00", en: "1st of the month at 6:00" } },
];

function describeCron(cron: string, t: ReturnType<typeof useT>) {
  const p = PRESETS.find((x) => x.cron === cron);
  return p ? t.x(p.label) : cron;
}

function NewSchedule({ onDone }: { onDone: () => void }) {
  const t = useT();
  const { data: catalog } = useCatalog();
  const [name, setName] = useState(t("Polska – gastronomia", "Poland – food & drink"));
  const [country, setCountry] = useState("PL");
  const [region, setRegion] = useState("");
  const [industries, setIndustries] = useState<string[]>(["restaurants"]);
  const [cron, setCron] = useState(PRESETS[0].cron);
  const create = useMutation({
    mutationFn: () =>
      post("/schedules", {
        name,
        cron,
        enabled: true,
        job_params: { country, industries, smart: true, locations: regionKeys, max_results: 300 },
      }),
    onSuccess: () => {
      toast.success(t("Dodano automatyzację", "Automation added"));
      onDone();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const allIndustries = catalog?.industry_groups.flatMap((g) => g.industries) ?? [];
  const countryLocations = catalog?.countries.find((c) => c.code === country)?.locations ?? [];
  const regions = [...new Set(countryLocations.map((l) => l.region).filter((r): r is string => !!r))].sort((a, b) =>
    a.localeCompare(b, "pl"),
  );
  const regionKeys = countryLocations.filter((l) => l.region === region).map((l) => l.key);
  return (
    <form
      className="grid gap-4 rounded-xl border border-ink-12 bg-white p-5 lg:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor="sname">{t("Nazwa", "Name")}</Label>
        <Input id="sname" value={name} onChange={(e) => setName(e.target.value)} className="h-10 bg-white" />
      </div>
      <div className="grid grid-cols-3 gap-3">
        <div className="space-y-1.5">
          <Label htmlFor="scountry">{t("Kraj", "Country")}</Label>
          <select id="scountry" value={country} onChange={(e) => setCountry(e.target.value)} className="h-10 w-full rounded-lg border border-ink-12 bg-white px-3 text-sm">
            {catalog?.countries.filter((c) => c.locations.length).map((c) => (
              <option key={c.code} value={c.code}>{c.name}</option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="sregion">{t("Województwo", "Voivodeship")}</Label>
          <select id="sregion" value={region} onChange={(e) => setRegion(e.target.value)} className="h-10 w-full rounded-lg border border-ink-12 bg-white px-3 text-sm">
            <option value="">{t("Wybierz…", "Choose…")}</option>
            {regions.map((r) => (
              <option key={r} value={r}>{r.replace(/^województwo /, "")}</option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="scron">{t("Kiedy", "When")}</Label>
          <select id="scron" value={cron} onChange={(e) => setCron(e.target.value)} className="h-10 w-full rounded-lg border border-ink-12 bg-white px-3 text-sm">
            {PRESETS.map((p) => (
              <option key={p.cron} value={p.cron}>{t.x(p.label)}</option>
            ))}
          </select>
        </div>
      </div>
      <fieldset className="lg:col-span-2">
        <legend className="mb-1.5 text-sm font-medium">{t("Branże", "Industries")}</legend>
        <div className="flex flex-wrap gap-1.5">
          {allIndustries.map((i) => {
            const on = industries.includes(i.key);
            return (
              <button
                key={i.key}
                type="button"
                aria-pressed={on}
                onClick={() => setIndustries(on ? industries.filter((x) => x !== i.key) : [...industries, i.key])}
                className={cn("h-8 rounded-lg border px-3 text-[13px] font-medium", on ? "border-green bg-green text-white" : "border-ink-12 bg-white hover:bg-mint-18")}
              >
                {i.label}
              </button>
            );
          })}
        </div>
      </fieldset>
      <p className="text-xs text-ink-70 lg:col-span-2">
        {t(
          "Automatyzacja działa w trybie „Odkrywaj okazje”: przechodzi przez wszystkie miasta wybranego województwa, pomija sprawdzone w ostatnich 14 dniach, dodaje nowe firmy i aktualizuje istniejące. Nigdy nie wysyła wiadomości.",
          "An automation runs in “Find opportunities” mode: it goes through every city of the chosen voivodeship, skips those checked in the last 14 days, adds new businesses and updates existing ones. It never sends messages.",
        )}
      </p>
      <div className="flex justify-end lg:col-span-2">
        <Button type="submit" disabled={!industries.length || !region || create.isPending}>
          {t("Zapisz automatyzację", "Save automation")}
        </Button>
      </div>
    </form>
  );
}

export default function Page() {
  const t = useT();
  const router = useRouter();
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const { data } = useQuery({ queryKey: ["schedules"], queryFn: () => api<{ items: Schedule[] }>("/schedules") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["schedules"] });
  const toggle = useMutation({
    mutationFn: (s: Schedule) => patch(`/schedules/${s.id}`, { enabled: !s.enabled }),
    onSuccess: refresh,
  });
  const runNow = useMutation({
    mutationFn: (s: Schedule) => post<{ id: string }>(`/schedules/${s.id}/run`),
    onSuccess: (j) => {
      toast.success(t("Uruchomiono", "Started"), { action: { label: t("Pokaż", "Show"), onClick: () => router.push(`/historia/${j.id}`) } });
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (s: Schedule) => api(`/schedules/${s.id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });

  return (
    <div className="mx-auto max-w-[1100px] space-y-5">
      <PageHeader
        title={t("Automatyzacje", "Automations")}
        description={t(
          "Cykliczne wyszukiwanie nowych firm. Wyniki trafiają do bazy i historii; kontakt zawsze wykonujesz Ty.",
          "Recurring search for new businesses. Results go to the database and history; you always make the contact yourself.",
        )}
        actions={
          !adding && (
            <Button onClick={() => setAdding(true)}>
              <Plus className="size-4" /> {t("Nowa automatyzacja", "New automation")}
            </Button>
          )
        }
      />
      {adding && (
        <NewSchedule
          onDone={() => {
            setAdding(false);
            refresh();
          }}
        />
      )}
      <ul className="space-y-3">
        {data?.items.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-4 rounded-xl border border-ink-12 bg-white px-5 py-4">
            <Switch checked={s.enabled} onCheckedChange={() => toggle.mutate(s)} aria-label={`${t("Włącz", "Enable")} ${s.name}`} />
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{s.name}</p>
              <p className="truncate text-xs text-ink-70">
                {describeCron(s.cron, t)} · {s.country_label}: {s.location_labels.length} {t("miejscowości", "places")} · {s.industry_labels.join(", ")}
              </p>
              <p className="mt-0.5 text-xs text-ink-70">
                {t("Następne", "Next")}: {s.enabled ? t.dateTime(s.next_run_at) : t("wyłączone", "disabled")} · {t("Ostatnie", "Last")}:{" "}
                {s.last_job_id ? (
                  <Link className="text-green hover:underline" href={`/historia/${s.last_job_id}`}>{t.dateTime(s.last_run_at)}</Link>
                ) : (
                  t("jeszcze nie uruchomiono", "not run yet")
                )}
              </p>
            </div>
            <Button size="sm" variant="outline" onClick={() => runNow.mutate(s)}>
              <Play className="size-3.5" /> {t("Uruchom teraz", "Run now")}
            </Button>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={`${t("Usuń", "Delete")} ${s.name}`}
              onClick={() => confirm(t(`Usunąć automatyzację „${s.name}”?`, `Delete automation “${s.name}”?`)) && remove.mutate(s)}
            >
              <Trash2 className="size-4" />
            </Button>
          </li>
        ))}
        {data && data.items.length === 0 && !adding && (
          <li className="rounded-xl border border-dashed border-ink-12 px-6 py-10 text-center text-sm text-ink-70">
            {t(
              "Brak automatyzacji. Dodaj np. cotygodniowe przeszukiwanie gastronomii w wybranym województwie.",
              "No automations yet. Add e.g. a weekly food & drink search in a chosen voivodeship.",
            )}
          </li>
        )}
      </ul>
    </div>
  );
}
