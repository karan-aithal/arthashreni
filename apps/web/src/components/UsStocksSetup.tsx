"use client";

// What US trades need before their first upload (ADR-0050): the stocks themselves and old USD/INR rates.
import { useState, type FormEvent } from "react";
import { post } from "@/lib/write";

type Run = { status: string; stored: number; quarantined: number; detail: string };

export function UsStocksSetup() {
  const [list, setList] = useState<File | null>(null);
  const [since, setSince] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function run(e: FormEvent, action: () => Promise<string>) {
    e.preventDefault();
    setBusy(true);
    setMessage("Working…");
    try {
      setMessage(await action());
    } catch (err) {
      setMessage(`Not done: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  }

  const addStocks = async () => {
    const r = await post<{ added: number }>("/assets/load", list!);
    return `New stocks added: ${r.added}. Those already known were skipped.`;
  };
  const fetchRates = async () => {
    const [r] = await post<Run[]>(`/sources/usd-inr/backfill?since=${since}`);
    if (r?.status !== "OK") return `Not fetched: ${r?.detail || r?.status}`;
    return `New rates stored: ${r.stored}. Held for review: ${r.quarantined}.`;
  };

  return (
    <details>
      <summary>Before the first US upload, or when you buy a new stock</summary>
      <form onSubmit={(e) => void run(e, addStocks)}>
        <fieldset disabled={busy}>
          <legend>Add US stocks from a list</legend>
          <p>A CSV with the columns asset_class, name, currency, country, ticker and exchange_mic. The INDmoney report gives only tickers, so a stock must be known here before its trades can be read.</p>
          <label>Stock list <input name="list" type="file" required accept=".csv" onChange={(e) => setList(e.target.files?.[0] ?? null)} /></label>
          <button type="submit">Add stocks</button>
        </fieldset>
      </form>
      <form onSubmit={(e) => void run(e, fetchRates)}>
        <fieldset disabled={busy}>
          <legend>Fetch past USD/INR rates</legend>
          <p>Public reference rates, needed from the day of your first US trade. Only the dates are sent.</p>
          <label>From <input name="since" type="date" required value={since} onChange={(e) => setSince(e.target.value)} /></label>
          <button type="submit">Fetch rates</button>
        </fieldset>
      </form>
      <p role="status">{message}</p>
    </details>
  );
}
