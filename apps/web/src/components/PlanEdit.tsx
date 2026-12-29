"use client";

// Budget, SIPs and reserves (ADR-0041). These record what is true at your platforms; none of them moves money.
import type { FormEvent } from "react";
import { fields, useAction } from "@/lib/action";
import type { Manage, Named } from "@/lib/types";
import { post } from "@/lib/write";

const Pick = ({ name, label, items }: { name: string; label: string; items: Named[] }) => (
  <label>{label} <select name={name} required defaultValue="">
    <option value="" disabled>choose</option>
    {items.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
  </select></label>
);
const Amount = ({ name = "amount", label, required = true }: { name?: string; label: string; required?: boolean }) => (
  <label>{label} <input name={name} inputMode="decimal" required={required} /></label>
);
const Day = ({ name, label, required = true }: { name: string; label: string; required?: boolean }) => (
  <label>{label} <input name={name} type="date" required={required} /></label>
);

export function PlanEdit({ m, onSaved }: { m: Manage; onSaved: () => void }) {
  const { busy, message, run } = useAction();

  /** Send the form, then clear it. `ask` is a question to confirm first. */
  const send = (action: (f: Record<string, string>) => Promise<unknown>, done: string, ask?: string) => (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    if (ask && !window.confirm(ask)) return;
    void run(async () => {
      await action(fields(form));
      form.reset();
      onSaved();
      return done;
    });
  };
  const sips = m.sips.map((s) => ({ id: s.id, name: `${s.name}, ₹${s.amount} on day ${s.day}` }));
  const waiting = m.waiting.map((w) => ({ id: w.id, name: `${w.name}, ₹${w.amount} due ${w.due}` }));

  return (
    <section aria-label="Change the plan">
      <h2>Change the plan</h2>
      <p>These only update the records here. Start or stop a SIP, or move money, at your platform or bank yourself.</p>
      <p role="status">{message}</p>
      <fieldset disabled={busy}>
        <legend>Monthly budget</legend>
        <form onSubmit={send((f) => post("/budget", f), "Budget saved.")}>
          <Amount label="Budget for everything together, a month (INR)" />
          <Day name="effective_from" label="From" />
          <button type="submit">Save budget</button>
        </form>
      </fieldset>

      <fieldset disabled={busy}>
        <legend>SIPs</legend>
        <form aria-label="Add a SIP" onSubmit={send(({ asset_id, account_id, day, ...f }) => post("/sips", { ...f, asset_id: Number(asset_id), account_id: Number(account_id), day: Number(day) }), "SIP added.")}>
          <h3>Add a SIP that already runs</h3>
          <Pick name="asset_id" label="Fund or asset" items={m.assets} />
          <Pick name="account_id" label="Account" items={m.accounts} />
          <Amount label="Amount a month (INR)" />
          <label>Day of the month <input name="day" type="number" min={1} max={31} required /></label>
          <Day name="start" label="First instalment" />
          <Day name="end" label="Last instalment, if known" required={false} />
          <button type="submit">Add SIP</button>
        </form>
        {waiting.length > 0 && (
          <form aria-label="Record an instalment" onSubmit={send(({ id, ...f }) => post(`/sips/${id}/confirm`, f), "Instalment recorded in the ledger.", "Record this purchase in the ledger?")}>
            <h3>Record an instalment</h3>
            <p>Copy the figures from the platform after the units are allotted, or upload the statement on the Transactions page instead.</p>
            <Pick name="id" label="Instalment" items={waiting} />
            <Day name="on" label="NAV date" />
            <Amount name="units" label="Units" />
            <Amount name="nav" label="NAV" />
            <Amount name="amount" label="Amount paid, if different (INR)" required={false} />
            <Amount name="stamp_duty" label="Stamp duty (INR)" required={false} />
            <button type="submit">Record instalment</button>
          </form>
        )}
        {sips.length > 0 && (
          <form aria-label="End a SIP" onSubmit={send(({ id, on }) => post(`/sips/${id}/end`, { on }), "SIP marked as ended.", "Mark this SIP as ended? This does not stop it at the platform.")}>
            <h3>Mark a SIP as ended</h3>
            <Pick name="id" label="Running SIP" items={sips} />
            <Day name="on" label="Ended on" />
            <button type="submit">Mark as ended</button>
          </form>
        )}
      </fieldset>

      <fieldset disabled={busy}>
        <legend>Reserves</legend>
        <form aria-label="Add a reserve" onSubmit={send((f) => post("/reserves", f), "Reserve added.")}>
          <h3>Add a reserve</h3>
          <label>Name <input name="name" required maxLength={60} /></label>
          <label>Kind <select name="kind" defaultValue="CASH_RESERVE"><option value="CASH_RESERVE">Cash reserve</option><option value="IPO_SINKING_FUND">IPO savings</option></select></label>
          <Amount name="target" label="Target, if any (INR)" required={false} />
          <button type="submit">Add reserve</button>
        </form>
        {m.reserves.length > 0 && (
          <form aria-label="Money into a reserve" onSubmit={send(({ id, ...f }) => post(`/reserves/${id}/entries`, f), "Entry recorded.")}>
            <h3>Money that came into a reserve</h3>
            <p>Amounts you approve in the monthly review are recorded by themselves: do not enter them again.</p>
            <Pick name="id" label="Reserve" items={m.reserves} />
            <label>What it was <select name="kind" defaultValue="TRANSFER_IN"><option value="TRANSFER_IN">Transfer</option><option value="DIVIDEND_IN">Dividend</option><option value="SALE_PROCEEDS_IN">Sale proceeds</option></select></label>
            <Amount label="Amount (INR)" />
            <Day name="on" label="Date" />
            <label>Note <input name="note" maxLength={2000} /></label>
            <button type="submit">Record entry</button>
          </form>
        )}
      </fieldset>
    </section>
  );
}
