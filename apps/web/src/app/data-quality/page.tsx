"use client";

import { LoadAll } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Health, Jobs, Quarantine } from "@/lib/types";
import { DataQualityView } from "@/views/DataQuality";

export default function Page() {
  return (
    <LoadAll a={useApi<Health>("/sources/health")} b={useApi<Quarantine>("/quarantine")} c={useApi<Jobs>("/jobs")}>
      {(health, quarantine, jobs) => <DataQualityView health={health} quarantine={quarantine} jobs={jobs} />}
    </LoadAll>
  );
}
