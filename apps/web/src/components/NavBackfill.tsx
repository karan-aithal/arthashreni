"use client";

import { useState } from "react";

type Run = { status: string; stored: number; quarantined: number; detail: string };

function summary(runs: Run[]): string {
  const stored = runs.reduce((n, r) => n + r.stored, 0);
  const held = runs.reduce((n, r) => n + r.quarantined, 0);
  const failed = runs.find((r) => r.status !== "OK");
  const end = failed ? `Stopped: ${failed.status} ${failed.detail}` : "Reload the page to update the tables.";
  return `New NAVs stored: ${stored}. Quarantined for review: ${held}. ${end}`;
}

async function backfill(): Promise<Run[]> {
  const me = await fetch("/api/auth/me", { credentials: "same-origin" });
  if (!me.ok) throw new Error(`sign in again (${me.status})`);
  const { csrf_token } = (await me.json()) as { csrf_token: string };
  const res = await fetch("/api/sources/amfi-history/backfill", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": csrf_token },
  });
  if (!res.ok) throw new Error(`${res.status} ${(await res.text()).slice(0, 200)}`);
  return (await res.json()) as Run[];
}

/** The only write in the UI besides login (ADR-0028): ask the API to fetch public AMFI NAV history. */
export function NavBackfill() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function run() {
    setBusy(true);
    setMessage("Fetching NAV history from AMFI. The first run can take a few minutes.");
    try {
      setMessage(summary(await backfill()));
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
