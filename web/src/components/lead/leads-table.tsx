"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useCatalog } from "@/hooks/use-catalog";
import { useDebounced } from "@/hooks/use-debounced";
import { api, download, toQuery } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { Lead, Paged } from "@/lib/types";
import { GoogleBulkDialog } from "./google-bulk";
import { EMPTY_FILTERS, apiQuery, fromParams, toApiFilters, toParams, type LeadFilterState, type SortDir, type SortKey } from "./table/filters";
import { LeadCards, LeadRowsTable } from "./table/lead-rows";
import { LeadsToolbar } from "./table/leads-toolbar";
import { SelectionBar } from "./table/selection-bar";
import { SheetsDialog } from "./table/sheets-dialog";

function isTyping(e: KeyboardEvent) {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}

/** Keyboard: / search, j/k move, Enter open, x select. */
function useListKeyboard({
  enabled,
  items,
  cursor,
  setCursor,
  toggle,
  searchRef,
}: {
  enabled: boolean;
  items: Lead[];
  cursor: number;
  setCursor: (update: (c: number) => number) => void;
  toggle: (id: string) => void;
  searchRef: RefObject<HTMLInputElement | null>;
}) {
  const router = useRouter();
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/" && !isTyping(e)) {
        e.preventDefault();
        searchRef.current?.focus();
        return;
      }
      if (isTyping(e) || document.querySelector("[role=dialog]")) return;
      if (e.key === "j") setCursor((c) => Math.min(items.length - 1, c + 1));
      else if (e.key === "k") setCursor((c) => Math.max(0, c - 1));
      else if (e.key === "Enter" && cursor >= 0 && items[cursor]) router.push(`/leady/${items[cursor].id}`);
      else if (e.key === "x" && cursor >= 0 && items[cursor]) toggle(items[cursor].id);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items, cursor, router, toggle, enabled, setCursor, searchRef]);
  useEffect(() => {
    if (cursor >= 0) document.getElementById(`lead-row-${cursor}`)?.scrollIntoView({ block: "nearest" });
  }, [cursor]);
}

export function LeadsTable({
  jobId,
  initial,
  showToolbar = true,
  pageSize = 50,
  syncUrl = false,
}: {
  jobId?: string;
  initial?: Partial<LeadFilterState>;
  showToolbar?: boolean;
  pageSize?: number;
  syncUrl?: boolean;
}) {
  const t = useT();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const { data: catalog } = useCatalog();
  const base = useMemo(() => ({ ...EMPTY_FILTERS, ...initial }), [initial]);
  const [f, setF] = useState<LeadFilterState>(() => (syncUrl ? fromParams(new URLSearchParams(params.toString()), base) : base));
  const [sort, setSort] = useState<SortKey>(() => (syncUrl && (params.get("sort") as SortKey)) || "score");
  const [dir, setDir] = useState<SortDir>(() => (syncUrl && params.get("dir") === "asc" ? "asc" : "desc"));
  const [page, setPage] = useState(() => (syncUrl ? Number(params.get("page") ?? 1) || 1 : 1));
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [cursor, setCursor] = useState(-1);
  const [sheetsOpen, setSheetsOpen] = useState(false);
  const [googleOpen, setGoogleOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const q = useDebounced(f.q);
  const filters = useMemo(() => ({ ...f, q }), [f, q]);

  // Filters live in the URL, so every view can be bookmarked and shared.
  useEffect(() => {
    if (!syncUrl) return;
    const next = toParams(filters, sort, dir, page);
    // Compare with the live URL (not a render-time snapshot) so back/forward is left alone.
    const current = new URLSearchParams(window.location.search).toString();
    if (next !== current) router.replace(next ? `${pathname}?${next}` : pathname, { scroll: false });
  }, [filters, sort, dir, page, syncUrl, pathname, router]);

  const query = useQuery({
    queryKey: ["leads", jobId, filters, sort, dir, page, pageSize],
    queryFn: () =>
      api<Paged<Lead>>(
        `/leads${toQuery({ ...apiQuery(filters), job_id: jobId, sort, direction: dir, page, page_size: pageSize })}`,
      ),
    placeholderData: keepPreviousData,
  });

  // Any filter change starts again from the first page with no keyboard cursor.
  const patchFilters = (update: (prev: LeadFilterState) => LeadFilterState) => {
    setF(update);
    setPage(1);
    setCursor(-1);
  };
  const set = <K extends keyof LeadFilterState>(k: K, v: LeadFilterState[K]) => patchFilters((prev) => ({ ...prev, [k]: v }));
  const onSort = (k: SortKey) => {
    if (sort === k) setDir(dir === "desc" ? "asc" : "desc");
    else {
      setSort(k);
      setDir(k === "name" ? "asc" : "desc");
    }
  };

  const items = useMemo(() => query.data?.items ?? [], [query.data]);
  const total = query.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const toggle = useCallback(
    (id: string) =>
      setSelected((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      }),
    [],
  );
  useListKeyboard({ enabled: showToolbar, items, cursor, setCursor, toggle, searchRef });

  async function exportRows(format: "xlsx" | "csv", which: "selected" | "filtered") {
    try {
      const body = which === "selected" ? { format, ids: [...selected] } : { format, filters: toApiFilters(filters, jobId), sort };
      const n = await download("/exports", body);
      toast.success(`${t("Wyeksportowano", "Exported")} ${t.num(n)} ${t.plural(n, ["leada", "leady", "leadów"], ["lead", "leads"])}`);
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const googleOn = catalog?.capabilities.google_live ?? false;

  return (
    <section className="rounded-xl border border-ink-12 bg-white">
      <SheetsDialog open={sheetsOpen} onOpenChange={setSheetsOpen} ids={[...selected]} filters={toApiFilters(filters, jobId)} />
      {googleOn && <GoogleBulkDialog ids={[...selected]} open={googleOpen} onOpenChange={setGoogleOpen} />}

      {showToolbar && (
        <LeadsToolbar
          f={f}
          jobId={jobId}
          total={total}
          loading={query.isLoading}
          searchRef={searchRef}
          onChange={set}
          onPatch={patchFilters}
          onView={(v) => {
            set("view", v);
            setSelected(new Set());
          }}
          onExport={(format) => exportRows(format, "filtered")}
          onSheets={() => setSheetsOpen(true)}
        />
      )}

      <LeadCards items={items} selected={selected} onToggle={toggle} />
      <LeadRowsTable
        items={items}
        loading={query.isLoading}
        selected={selected}
        onToggle={toggle}
        onSelectPage={setSelected}
        cursor={cursor}
        sort={sort}
        dir={dir}
        onSort={onSort}
      />

      {!query.isLoading && items.length === 0 && (
        <div className="px-6 py-14 text-center">
          <p className="font-semibold">{t("Brak firm w tym widoku", "No businesses in this view")}</p>
          <p className="mt-1 text-sm text-ink-70">
            {f.view === "contact"
              ? t(
                  "„Do kontaktu” pokazuje leady z wynikiem 70+, kontaktem i bez działającej strony. Sprawdź „Do weryfikacji” albo uruchom nowe wyszukiwanie.",
                  "“To contact” shows leads scoring 70+, with contact details and no working website. Check “To verify” or run a new search.",
                )
              : t("Zmień filtry albo uruchom nowe wyszukiwanie.", "Change the filters or run a new search.")}
          </p>
          <Button className="mt-4" variant="outline" onClick={() => router.push("/szukaj")}>
            {t("Znajdź leady", "Find leads")}
          </Button>
        </div>
      )}

      {total > pageSize && (
        <div className="flex items-center justify-between border-t border-ink-12 px-3 py-2 text-xs text-ink-70">
          <span className="tnum">
            {t(`Strona ${page} z ${pages}`, `Page ${page} of ${pages}`)}
          </span>
          <div className="flex gap-1">
            <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              {t("Poprzednia", "Previous")}
            </Button>
            <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              {t("Następna", "Next")}
            </Button>
          </div>
        </div>
      )}

      {selected.size > 0 && (
        <SelectionBar
          selected={selected}
          onClear={() => setSelected(new Set())}
          onExport={() => exportRows("xlsx", "selected")}
          onGoogle={googleOn ? () => setGoogleOpen(true) : undefined}
        />
      )}
    </section>
  );
}
