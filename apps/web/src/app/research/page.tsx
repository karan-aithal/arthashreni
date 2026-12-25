"use client";

import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Research } from "@/lib/types";
import { ResearchView } from "@/views/Research";

export default function Page() {
  return <Load r={useApi<Research>("/research")}>{(r) => <ResearchView r={r} />}</Load>;
}
