"use client";

// The approval controls (ADR-0032). They record what the investor decided; nothing is executed.
import { useState, type FormEvent } from "react";
import { post } from "@/lib/write";

function useSend(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function send(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    setMessage("Saving…");
    try {
      await action();
      setMessage(done);
      onDone();
    } catch (e) {
      setMessage(`Not saved: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }
  return { busy, message, send };
}

export function StoreMonth({ period, asOf, onDone }: { period: string; asOf: string; onDone: () => void }) {
  const { busy, message, send } = useSend(onDone);

  function store() {
    if (!window.confirm("This freezes this month's allocation. There is one per month. Continue?")) return;
    void send(() => post("/review/store", { period, as_of: asOf }), "Stored. You can now decide.");
  }

  return (
    <>
      <p>
        <button type="button" onClick={store} disabled={busy} aria-busy={busy}>Store this month for decision</button>
      </p>
      <p role="status">{message}</p>
    </>
  );
}

export function DecisionForm({
  recommendationId, lineId, label, canModify, onDone,
}: {
  recommendationId: number; lineId: number | null; label: string; canModify: boolean; onDone: () => void;
}) {
  const [decision, setDecision] = useState("APPROVE");
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const { busy, message, send } = useSend(onDone);

  function submit(e: FormEvent) {
    e.preventDefault();
    const final = decision === "APPROVE" || decision === "MODIFY";
    if (final && !window.confirm(`${label}: ${decision} is final. Record it?`)) return;
    // the amount stays a string: the server reads it as an exact decimal
    const extra = decision === "MODIFY" ? { modified_amount_inr: amount } : {};
    void send(
      () => post("/review/decisions", { recommendation_id: recommendationId, line_id: lineId, decision, reason, ...extra }),
      "Recorded. Nothing was executed.",
    );
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <legend>Decide: {label}</legend>
        <label>
          Decision
          <select value={decision} onChange={(e) => setDecision(e.target.value)}>
            <option value="APPROVE">Approve</option>
            <option value="REJECT">Reject</option>
            {canModify && <option value="MODIFY">Modify</option>}
            <option value="DEFER">Defer</option>
          </select>
        </label>
        {decision === "MODIFY" && (
          <label>
            Amount you will use instead (INR)
            <input required inputMode="decimal" pattern="[0-9]+(\.[0-9]{1,2})?" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        )}
        <label>
          Reason
          <textarea required maxLength={2000} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
        <button type="submit">Record decision</button>
      </fieldset>
      <p role="status">{message}</p>
    </form>
  );
}
