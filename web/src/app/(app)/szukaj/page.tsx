"use client";

import { Suspense } from "react";
import { SearchPage } from "@/components/jobs/search-page";

export default function Page() {
  return (
    <Suspense>
      <SearchPage smart={false} />
    </Suspense>
  );
}
