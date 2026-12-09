"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Catalog } from "@/lib/types";

export function useCatalog() {
  return useQuery({ queryKey: ["catalog"], queryFn: () => api<Catalog>("/catalog"), staleTime: Infinity });
}

export function useLocationName() {
  const { data } = useCatalog();
  return (key: string | null) => {
    if (!key || !data) return key ?? "";
    for (const c of data.countries) {
      const l = c.locations.find((x) => x.key === key);
      if (l) return l.name;
    }
    return key;
  };
}
