"use client";

import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Plan } from "@/lib/types";
import { PlanView } from "@/views/Plan";

export default function Page() {
  return <Load r={useApi<Plan>("/plan")}>{(p) => <PlanView p={p} />}</Load>;
}
