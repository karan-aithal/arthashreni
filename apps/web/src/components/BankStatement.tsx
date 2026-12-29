"use client";

// Bank or card statement to monthly totals (ADR-0037, ADR-0043). The file stays in the browser between preview and save: the server
// keeps only the totals and the payee labels.
import { useState, type FormEvent } from "react";
import { Num } from "@/components/M";
import { categoryName } from "@/lib/format";
import type { SpendAccount, SpendPreview } from "@/lib/types";
import { post } from "@/lib/write";

interface Chosen { file: File; account: string; password: string }

const ADD = " new"; // no account can have this key: names are trimmed

export function BankStatement({ card = false, accounts, choices, onSaved }: { card?: boolean; accounts: SpendAccount[]; choices: string[]; onSaved: () => void }) {
  const mine = accounts.filter((a) => a.card === card);
  const what = card ? "card" : "bank";
  const [chosen, setChosen] = useState<Chosen>({ file: new File([], ""), account: mine[0]?.key ?? ADD, password: "" });
  const [name, setName] = useState("");
  const [preview, setPreview] = useState<SpendPreview | null>(null);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const change = (part: Partial<Chosen>) => {
    setChosen({ ...chosen, ...part });
    setPreview(null); // the figures below belong to the earlier choice
    setLabels({});
  };

  function send<T>(action: "preview" | "save") {
    const query = new URLSearchParams({ name: chosen.file.name, account: chosen.account });
    const secret: Record<string, string> = chosen.password ? { "X-Statement-Password": encodeURIComponent(chosen.password) } : {};
    return post<T>(`/spending/${action}?${query}`, chosen.file, secret);
  }

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setMessage("Working…");
    try {
      setMessage(await action());
    } catch (e) {
      setMessage(`Not done: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  function read(e: FormEvent) {
    e.preventDefault();
    if (!chosen.file.name || chosen.account === ADD) return;
    void run(async () => {
      setPreview(await send<SpendPreview>("preview"));
      return "Read. Nothing is saved yet.";
    });
  }

  const rename = () => void run(async () => {
    const adding = chosen.account === ADD;
    const { key } = await post<{ key: string }>("/spending/accounts", adding ? { name, card } : { name, key: chosen.account });
    change({ account: key });
    setName("");
    onSaved();
    return adding ? `Added ${name}. Now choose its statement.` : `Renamed to ${name}.`;
  });

  const remember = () => void run(async () => {
    const { saved } = await post<{ saved: number }>("/spending/labels", { labels });
    setLabels({});
    setPreview(await send<SpendPreview>("preview"));
    return `Remembered ${saved} payee(s) and worked the months out again. The months are not saved yet.`;
  });

  const save = () => void run(async () => {
    const r = await send<{ saved: number; skipped: number }>("save");
    setPreview(null);
    setChosen({ ...chosen, password: "" });
    onSaved();
    return `Saved ${r.saved} month(s), skipped ${r.skipped}.`;
  });

  const waiting = Object.keys(labels).length;
  const usable = preview?.months.filter((m) => m.skipped === null).length ?? 0;
  return (
    <section aria-label={card ? "Credit card statement" : "Bank statement"}>
      <form onSubmit={read}>
        <fieldset disabled={busy}>
          <legend>{card ? "Credit card statement" : "Bank statement"}</legend>
          <p>
            {card ? "The monthly PDF of an SBI Card, such as BPCL SBI Card. Cards of other banks can be added to the list, but the app cannot read their statements yet."
              : "PDF, CSV or XLSX with a running balance."}{" "}
            It is read on this computer, and only monthly totals and the payees you label are kept.
          </p>
          <label>{card ? "Credit card" : "Bank account"}
            <select name="account" value={chosen.account} onChange={(e) => change({ account: e.target.value })}>
              {mine.map((a) => <option key={a.key} value={a.key}>{a.name}</option>)}
              <option value={ADD}>Add a new {what}…</option>
            </select>
          </label>
          <label>{chosen.account === ADD ? `Name of the new ${what}` : `New name for this ${what}, to rename it`}
            <input name="name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <button type="button" disabled={!name.trim()} onClick={rename}>{chosen.account === ADD ? `Add ${what}` : `Rename ${what}`}</button>
          <label>Statement file <input name="file" type="file" required accept={card ? ".pdf" : ".pdf,.csv,.xlsx"} onChange={(e) => change({ file: e.target.files?.[0] ?? new File([], "") })} /></label>
          <label>PDF password, if it has one <input name="password" type="password" autoComplete="off" value={chosen.password} onChange={(e) => change({ password: e.target.value })} /></label>
          <button type="submit" disabled={chosen.account === ADD}>Read {what} statement</button>
        </fieldset>
      </form>
      <p role="status">{message}</p>
      {preview && (
        <>
          <h2>Check before saving</h2>
          <p>{preview.rows} rows read for {preview.account}; they add up to the figures the statement gives. {preview.notes.join(" ")}</p>
          <div className="scroll"><table>
            <caption>Months in this statement</caption>
            <thead><tr><th scope="col">Month</th><th scope="col">Rows from and to</th><th scope="col">Money in</th><th scope="col">Spent</th><th scope="col">Invested or moved</th><th scope="col">Uncategorised</th><th scope="col">On saving</th></tr></thead>
            <tbody>{preview.months.map((m) => (
              <tr key={m.month}><th scope="row">{m.month.slice(0, 7)}</th><td>{m.first_day} to {m.last_day}</td>
                <td><Num m={m.money_in} kind="inr" /></td><td><Num m={m.spent} kind="inr" /></td><td><Num m={m.not_spent} kind="inr" /></td><td><Num m={m.uncategorised} kind="inr" /></td>
                <td>{m.skipped === null ? (m.replaces ? "Replaces the saved month" : "Will be saved") : `Skipped: ${m.skipped}`}</td></tr>))}
            </tbody>
          </table></div>
          <p>
            <button type="button" disabled={busy || waiting > 0 || usable === 0} onClick={save}>Save {usable} month(s)</button>
            {waiting > 0 && " Remember the changed payees first."}
          </p>
          <h2>Who was paid</h2>
          <p>Change a wrong category once; it is remembered for later statements. Months already saved change only when you read their statement again and save it.</p>
          <div className="scroll"><table>
            <caption>Payees, largest total first</caption>
            <thead><tr><th scope="col">Payee</th><th scope="col">Payments</th><th scope="col">Total</th><th scope="col">Category</th></tr></thead>
            <tbody>{preview.payees.map((p) => (
              <tr key={p.payee}><th scope="row">{p.payee}</th><td>{p.payments}</td><td><Num m={p.total} kind="inr" /></td>
                <td><select aria-label={`Category of ${p.payee}`} disabled={busy} value={labels[p.payee] ?? p.category}
                  onChange={(e) => setLabels({ ...labels, [p.payee]: e.target.value })}>
                  {p.category === "mixed" && <option value="mixed" disabled>Mixed</option>}
                  {choices.map((c) => <option key={c} value={c}>{categoryName(c)}</option>)}
                </select></td></tr>))}
            </tbody>
          </table></div>
          <p><button type="button" disabled={busy || waiting === 0} onClick={remember}>Remember {waiting} changed payee(s)</button></p>
        </>
      )}
    </section>
  );
}
