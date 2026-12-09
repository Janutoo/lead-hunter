"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { post } from "@/lib/api";
import { useT } from "@/lib/i18n";

/** Push the selected leads (or, with none selected, the current filter results) to a Google Sheet. */
export function SheetsDialog({
  open,
  onOpenChange,
  ids,
  filters,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  ids: string[];
  filters: object;
}) {
  const t = useT();
  const [sheetId, setSheetId] = useState("");
  const sheets = useMutation({
    mutationFn: () =>
      post<{ rows: number; updated: number; appended: number }>("/sheets/sync", {
        spreadsheet_id: sheetId.trim(),
        ids,
        filters: ids.length ? undefined : filters,
      }),
    onSuccess: (r) => {
      toast.success(t(`Google Sheets: ${r.appended} nowych, ${r.updated} zaktualizowanych wierszy`, `Google Sheets: ${r.appended} new, ${r.updated} updated rows`));
      onOpenChange(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("Synchronizacja z Google Sheets", "Sync with Google Sheets")}</DialogTitle>
          <DialogDescription>
            {ids.length ? `${t("Zaznaczone leady", "Selected leads")}: ${ids.length}.` : t("Wyniki bieżącego filtrowania.", "Current filter results.")}{" "}
            {t(
              "Istniejące wiersze zostaną zaktualizowane, nowe dopisane. Arkusz udostępnij adresowi konta serwisowego.",
              "Existing rows are updated, new ones appended. Share the sheet with the service account address.",
            )}
          </DialogDescription>
        </DialogHeader>
        <Input
          aria-label={t("ID arkusza", "Sheet ID")}
          placeholder={t("ID arkusza (z adresu docs.google.com/spreadsheets/d/…/)", "Sheet ID (from docs.google.com/spreadsheets/d/…/)")}
          value={sheetId}
          onChange={(e) => setSheetId(e.target.value)}
          className="bg-white"
        />
        <DialogFooter>
          <Button onClick={() => sheets.mutate()} disabled={sheetId.trim().length < 10 || sheets.isPending}>
            {t("Synchronizuj", "Sync")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
