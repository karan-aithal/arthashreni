"use client";

import { useState } from "react";
import { Load } from "@/components/Load";
import { EmergencyFund } from "@/components/EmergencyFund";
import { PlanEdit } from "@/components/PlanEdit";
import { RealFigures } from "@/components/RealFigures";
import { PolicySetup } from "@/components/PolicySetup";
import { useApi } from "@/lib/api";
import type { Manage, Plan, PolicyState } from "@/lib/types";
import { PlanView } from "@/views/Plan";

export default function Page() {
  const [version, setVersion] = useState(0);
  const saved = () => setVersion((v) => v + 1);
  const plan = useApi<Plan>("/plan", version);
  const policy = useApi<PolicyState>("/policy", version);
  const manage = useApi<Manage>("/manage", version);
  return (
    <>
      <Load r={plan}>{(p) => <PlanView p={p} />}</Load>
      <Load r={policy}>{(s) => <RealFigures items={s.from_spending} onSaved={saved} />}</Load>
      <EmergencyFund onSaved={saved} />
      <Load r={manage}>{(m) => <PlanEdit m={m} onSaved={saved} />}</Load>
      <Load r={policy}>{(s) => <PolicySetup s={s} onSaved={saved} />}</Load>
    </>
  );
}
