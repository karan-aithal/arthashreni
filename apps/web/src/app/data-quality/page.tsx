"use client";

import { useState } from "react";
import { DataFixes } from "@/components/DataFixes";
import { LoadAll } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Health, Jobs, Manage, Quarantine } from "@/lib/types";
import { DataQualityView } from "@/views/DataQuality";

export default function Page() {
  const [version, setVersion] = useState(0);
  const saved = () => setVersion((v) => v + 1);
  const health = useApi<Health>("/sources/health", version);
  const jobs = useApi<Jobs>("/jobs", version);
  const quarantine = useApi<Quarantine>("/quarantine", version);
  const manage = useApi<Manage>("/manage", version);
  return (
    <>
      <LoadAll a={health} b={jobs}>{(h, j) => <DataQualityView health={h} jobs={j} />}</LoadAll>
      <LoadAll a={manage} b={quarantine}>{(m, q) => <DataFixes m={m} quarantine={q} onSaved={saved} />}</LoadAll>
    </>
  );
}
