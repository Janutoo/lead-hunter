"use client";

import { useRouter } from "next/navigation";
import { Copy, Download, ExternalLink, Globe, MoreHorizontal, Sparkles } from "lucide-react";
import { toast } from "sonner";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { download } from "@/lib/api";
import { openExternal } from "@/lib/format";
import { useT } from "@/lib/i18n";
import type { Lead } from "@/lib/types";

export function LeadActions({ lead }: { lead: Lead }) {
  const t = useT();
  const router = useRouter();
  const social = Object.values(lead.socials ?? {})[0];
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`${t("Akcje", "Actions")}: ${lead.name}`}
        onClick={(e) => e.stopPropagation()}
        className="inline-flex size-7 items-center justify-center rounded-md text-ink-70 hover:bg-paper hover:text-ink"
      >
        <MoreHorizontal className="size-4" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuItem onClick={() => router.push(`/leady/${lead.id}`)}>{t("Szczegóły firmy", "Business details")}</DropdownMenuItem>
        <DropdownMenuItem onClick={() => router.push(`/leady/${lead.id}#weryfikacja`)}>
          <Globe className="size-4" /> {t("Zweryfikuj stronę", "Verify website")}
        </DropdownMenuItem>
        {lead.whatsapp_available && lead.lead_status !== "NIE_KONTAKTOWAC" && (
          <DropdownMenuItem onClick={() => router.push(`/leady/${lead.id}#wiadomosc`)}>
            <Sparkles className="size-4" /> {t("Przygotuj wiadomość", "Prepare message")}
          </DropdownMenuItem>
        )}
        {lead.phone_display && (
          <DropdownMenuItem
            onClick={() => {
              navigator.clipboard.writeText(lead.phone_e164 ?? "");
              toast.success(t("Skopiowano numer telefonu", "Phone number copied"));
            }}
          >
            <Copy className="size-4" /> {t("Kopiuj telefon", "Copy phone")}
          </DropdownMenuItem>
        )}
        <DropdownMenuSeparator />
        {(lead.source_url || social) && (
          <DropdownMenuItem onClick={() => openExternal(lead.source_url ?? social)}>
            <ExternalLink className="size-4" /> {t("Profil źródłowy", "Source profile")}
          </DropdownMenuItem>
        )}
        {lead.maps_url && (
          <DropdownMenuItem onClick={() => openExternal(lead.maps_url!)}>
            <ExternalLink className="size-4" /> {t("Otwórz Google Maps", "Open Google Maps")}
          </DropdownMenuItem>
        )}
        {lead.website_url && !lead.website_dead && (
          <DropdownMenuItem onClick={() => openExternal(lead.website_url!)}>
            <Globe className="size-4" /> {t("Otwórz stronę", "Open website")}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem
          onClick={async () => {
            const n = await download("/exports", { format: "xlsx", ids: [lead.id] });
            toast.success(t(`Wyeksportowano ${n} leada`, `Exported ${n} lead`));
          }}
        >
          <Download className="size-4" /> {t("Eksportuj leada", "Export lead")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
