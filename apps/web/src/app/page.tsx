"use client";

import { LoadAll } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Health, Plan, Portfolio, Review, Risk } from "@/lib/types";
import { OverviewView } from "@/views/Overview";

export default function Page() {
  // Loaded apart from the rest: without it only the policy's ranges are missing.
  const plan = useApi<Plan>("/plan");
  return (
    <LoadAll a={useApi<Portfolio>("/portfolio")} b={useApi<Risk>("/risk")} c={useApi<Review>("/review")} d={useApi<Health>("/sources/health")}>
      {(portfolio, risk, review, health) => <OverviewView {...{ portfolio, risk, review, health, plan }} />}
    </LoadAll>
  );
}
