"use client";

import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Plan, Portfolio } from "@/lib/types";
import { PortfolioView } from "@/views/Portfolio";

export default function Page() {
  const plan = useApi<Plan>("/plan"); // without it only the policy's ranges are missing
  return <Load r={useApi<Portfolio>("/portfolio")}>{(p) => <PortfolioView p={p} plan={plan} />}</Load>;
}
