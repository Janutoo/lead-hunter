"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  CalendarClock,
  Compass,
  History,
  LayoutDashboard,
  ListFilter,
  Menu,
  Search,
  Settings,
  X,
} from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { LANGS } from "@/lib/lang";
import { useSetLang, useT, type Text } from "@/lib/i18n";
import type { Job, Paged } from "@/lib/types";
import { cn } from "cn";

const NAV: { href: string; label: Text; icon: typeof Search }[] = [
  { href: "/", label: { pl: "Dashboard", en: "Dashboard" }, icon: LayoutDashboard },
  { href: "/szukaj", label: { pl: "Znajdź leady", en: "Find leads" }, icon: Search },
  { href: "/okazje", label: { pl: "Odkrywaj okazje", en: "Opportunities" }, icon: Compass },
  { href: "/leady", label: { pl: "Baza leadów", en: "Lead database" }, icon: ListFilter },
  { href: "/automatyzacje", label: { pl: "Automatyzacje", en: "Automations" }, icon: CalendarClock },
  { href: "/historia", label: { pl: "Historia wyszukiwań", en: "Search history" }, icon: History },
  { href: "/ustawienia", label: { pl: "Ustawienia", en: "Settings" }, icon: Settings },
];

/** PL / EN switch; the choice is remembered in a cookie. */
function LangSwitch() {
  const t = useT();
  const setLang = useSetLang();
  return (
    <div className="mx-6 mb-4 inline-flex w-fit rounded-md border border-white/15 p-0.5" role="group" aria-label={t("Język", "Language")}>
      {LANGS.map((l) => (
        <button
          key={l}
          type="button"
          aria-pressed={t.lang === l}
          aria-label={l === "pl" ? "Polski" : "English"}
          lang={l}
          onClick={() => setLang(l)}
          className={cn(
            "rounded px-2 py-0.5 text-[11px] font-semibold uppercase transition-colors",
            t.lang === l ? "bg-white/15 text-white" : "text-white/50 hover:text-white",
          )}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

function RunningJob() {
  const t = useT();
  const { data } = useQuery({
    queryKey: ["jobs", "running"],
    queryFn: () => api<Paged<Job>>("/jobs?limit=5"),
    refetchInterval: 4000,
  });
  const running = data?.items.find((j) => j.status === "running" || j.status === "queued");
  if (!running) return null;
  return (
    <Link
      href={`/historia/${running.id}`}
      className="mx-3 mb-3 block rounded-lg border border-white/10 px-3 py-2.5 text-xs text-white/80 hover:bg-white/5"
    >
      <span className="flex items-center gap-2 font-semibold text-mint">
        <span className="relative flex size-2">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-mint opacity-60" />
          <span className="relative inline-flex size-2 rounded-full bg-mint" />
        </span>
        {running.status === "queued" ? t("W kolejce", "Queued") : t("Wyszukiwanie trwa", "Search running")}
      </span>
      <span className="mt-1 block truncate">
        {running.current_location ?? running.location_labels.join(", ")}
      </span>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const t = useT();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const isActive = (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));

  const nav = (
    <nav className="flex flex-col gap-0.5 px-3" aria-label={t("Główna nawigacja", "Main navigation")}>
      {NAV.map(({ href, label, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          onClick={() => setOpen(false)}
          aria-current={isActive(href) ? "page" : undefined}
          className={cn(
            "flex h-9 items-center gap-3 rounded-lg px-3 text-[13px] font-medium text-white/70 transition-colors hover:bg-white/5 hover:text-white",
            isActive(href) && "bg-white/[0.08] text-white",
          )}
        >
          <Icon className={cn("size-4", isActive(href) && "text-mint")} strokeWidth={1.75} />
          {t.x(label)}
        </Link>
      ))}
    </nav>
  );

  const sidebar = (
    <div className="flex h-full flex-col bg-ink">
      <div className="flex h-16 items-center gap-3 px-6">
        <span className="text-lg text-white font-bold tracking-tight">Lead Hunter</span>
      </div>
      <p className="px-6 pb-5 text-xs font-medium text-white/50">{t("Wyszukiwanie leadów", "Lead discovery")}</p>
      {nav}
      <div className="mt-auto pt-6 pb-4">
        <RunningJob />
        <LangSwitch />
      </div>
    </div>
  );

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[232px_1fr]">
      <aside className="sticky top-0 hidden h-dvh lg:block">{sidebar}</aside>
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between bg-ink px-4 lg:hidden">
        <span className="text-base text-white font-bold tracking-tight">Lead Hunter</span>
        <button
          type="button"
          aria-label={open ? t("Zamknij menu", "Close menu") : t("Otwórz menu", "Open menu")}
          onClick={() => setOpen((v) => !v)}
          className="rounded-md p-2 text-white"
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </header>
      {open && <div className="fixed inset-x-0 top-14 bottom-0 z-20 lg:hidden">{sidebar}</div>}
      <main className="min-w-0 px-4 py-6 sm:px-8 lg:py-8">{children}</main>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-title">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-ink-70">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
