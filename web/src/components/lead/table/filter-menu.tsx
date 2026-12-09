"use client";

import { Checkbox } from "@/components/ui/checkbox";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useT } from "@/lib/i18n";
import { cn } from "cn";

/** One filter control used for every filter (multi or single choice). */
export function FilterMenu({
  label,
  options,
  value,
  onChange,
  single = false,
}: {
  label: string;
  options: { key: string; label: string }[];
  value: string[];
  onChange: (v: string[]) => void;
  single?: boolean;
}) {
  const t = useT();
  const active = value.length > 0;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className={cn(
          "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors duration-150",
          active ? "border-green/40 bg-mint-18 text-green" : "border-ink-12 bg-white text-ink hover:bg-paper",
        )}
      >
        {label}
        {active && <span className="tnum rounded bg-green px-1 text-[10px] text-white">{value.length}</span>}
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-64 p-1">
        <div className="max-h-72 overflow-y-auto">
          {options.map((o) => {
            const checked = value.includes(o.key);
            return (
              <label key={o.key} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-paper">
                <Checkbox
                  checked={checked}
                  onCheckedChange={() =>
                    onChange(single ? (checked ? [] : [o.key]) : checked ? value.filter((x) => x !== o.key) : [...value, o.key])
                  }
                />
                <span className="truncate">{o.label}</span>
              </label>
            );
          })}
        </div>
        {active && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => onChange([])}>{t("Wyczyść", "Clear")}</DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
