"use client";

import { useState } from "react";
import { post } from "@/lib/write";

type Run = { status: string; stored: number; quarantined: number; detail: string };

function summary(runs: Run[]): string {
  const stored = runs.reduce((n, r) => n + r.stored, 0);
  const held = runs.reduce((n, r) => n + r.quarantined, 0);
  const failed = runs.find((r) => r.status !== "OK");
  const end = failed ? `Stopped: ${failed.status} ${failed.detail}` : "Reload the page to update the tables.";
  return `New NAVs stored: ${stored}. Quarantined for review: ${held}. ${end}`;
}

/** Ask the API to fetch public AMFI NAV history (ADR-0028). */
export function NavBackfill() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function run() {
    setBusy(true);
    setMessage("Fetching NAV history from AMFI. The first run can take a few minutes.");
    try {
      setMessage(summary(await post<Run[]>("/sources/amfi-history/backfill")));
    } catch (e) {
      setMessage(`Could not fetch: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p>
        <button type="button" onClick={run} disabled={busy} aria-busy={busy}>Fetch AMFI NAV history</button>
      </p>
      <p role="status">{message}</p>
    </>
  );
}
