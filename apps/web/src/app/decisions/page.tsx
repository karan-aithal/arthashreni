"use client";

import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Decisions } from "@/lib/types";
import { DecisionsView } from "@/views/Decisions";

export default function Page() {
  return <Load r={useApi<Decisions>("/decisions")}>{(d) => <DecisionsView d={d} />}</Load>;
}
