"use client";

// Ledger differences, quarantined items and a fetch on request (ADR-0041). Every resolution needs a reason.
import type { FormEvent } from "react";
import { fields, useAction } from "@/lib/action";
import type { Manage, Quarantine } from "@/lib/types";
import { post } from "@/lib/write";

type Run = { status: string; stored: number; quarantined: number; detail: string };

export function DataFixes({ m, quarantine, onSaved }: { m: Manage; quarantine: Quarantine; onSaved: () => void }) {
  const { busy, message, run } = useAction();

  const fetchNow = () => void run(async () => {
    const runs = await post<Run[]>("/sources/ingest");
    onSaved();
    const total = (key: "stored" | "quarantined") => runs.reduce((n, r) => n + r[key], 0);
    const failed = runs.filter((r) => r.status !== "OK" && r.status !== "SKIPPED").map((r) => r.detail);
    return `Stored ${total("stored")} new value(s), ${total("quarantined")} held for review.${failed.length ? ` Failed: ${failed.join("; ")}` : ""}`;
  });

  const accept = (id: number) => (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const body = fields(e.currentTarget);
    void run(async () => {
      await post(`/reconciliations/${id}/accept`, body);
      onSaved();
      return "Difference accepted with your reason.";
    });
  };
  const resolve = (id: number) => (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const { value, ...body } = fields(e.currentTarget);
    void run(async () => {
      await post(`/quarantine/${id}/resolve`, body.resolution === "CORRECTED" ? { ...body, value } : body);
      onSaved();
      return "Item resolved.";
    });
  };

  return (
    <section aria-label="Fix data">
      <h2>Fix data</h2>
      <p role="status">{message}</p>
      <p><button type="button" disabled={busy} onClick={fetchNow}>Fetch prices, rates and news now</button></p>
      <p>Uses only the sources you allowed. A source fetched recently is skipped.</p>

      <h3>Ledger differences</h3>
      {m.differences.length === 0 ? <p>None.</p> : m.differences.map((d) => (
        <form key={d.id} aria-label={`Difference ${d.id}`} onSubmit={accept(d.id)}>
          <fieldset disabled={busy}>
            <legend>{d.asset}, {d.account}</legend>
            <p>On {d.as_of} the ledger has {d.ledger_units} units and the statement {d.statement_units}. Import the missing transactions if you can; accept only a difference you can explain.</p>
            <label>Why it is right <input name="reason" required maxLength={2000} /></label>
            <button type="submit">Accept difference</button>
          </fieldset>
        </form>
      ))}

      <h3>Quarantine queue</h3>
      {quarantine.length === 0 ? <p>The queue is empty.</p> : quarantine.map((q) => (
        <form key={q.id} aria-label={`Quarantined item ${q.id}`} onSubmit={resolve(q.id)}>
          <fieldset disabled={busy}>
            <legend>{q.check_name.replace(/_/g, " ")} ({q.table_name}, {q.source_id ?? "no source"})</legend>
            <p>{JSON.stringify(q.detail)}</p>
            <label>What to do <select name="resolution" required defaultValue="">
              <option value="" disabled>choose</option>
              <option value="ACCEPTED">keep the value</option><option value="CORRECTED">correct the value</option><option value="REJECTED">reject it</option>
            </select></label>
            <label>Right value, if you correct it <input name="value" inputMode="decimal" /></label>
            <label>Why <input name="reason" required maxLength={2000} /></label>
            <button type="submit">Resolve</button>
          </fieldset>
        </form>
      ))}
    </section>
  );
}
