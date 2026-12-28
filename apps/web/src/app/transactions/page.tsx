"use client";

import { useState } from "react";
import { LoadAll } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { Imports, Transactions } from "@/lib/types";
import { TransactionsView } from "@/views/Transactions";

export default function Page() {
  const [version, setVersion] = useState(0);
  const t = useApi<Transactions>("/transactions", version);
  const imports = useApi<Imports>("/imports", version);
  return (
    <LoadAll a={t} b={imports} c={useApi<string[]>("/accounts")}>
      {(t, imports, accounts) => (
        <TransactionsView t={t} imports={imports} accounts={accounts} onChange={() => setVersion((v) => v + 1)} />
      )}
    </LoadAll>
  );
}
