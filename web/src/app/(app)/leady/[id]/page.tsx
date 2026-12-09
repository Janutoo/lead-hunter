"use client";

import { useParams } from "next/navigation";
import { LeadDetailView } from "@/components/lead/lead-detail";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return <LeadDetailView id={id} />;
}
