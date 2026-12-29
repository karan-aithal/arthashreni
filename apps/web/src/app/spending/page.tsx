"use client";

import { useState } from "react";
import { BankStatement } from "@/components/BankStatement";
import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Spending } from "@/lib/types";
import { SpendingView } from "@/views/Spending";

export default function Page() {
  const [version, setVersion] = useState(0);
  return (
    <Load r={useApi<Spending>("/spending", version)}>
      {(s) => (
        <SpendingView s={s}>
          <BankStatement accounts={s.accounts} choices={s.choices} kinds={s.kinds} onSaved={() => setVersion((v) => v + 1)} />
          <BankStatement card accounts={s.accounts} choices={s.choices} kinds={s.kinds} onSaved={() => setVersion((v) => v + 1)} />
        </SpendingView>
      )}
    </Load>
  );
}
