"use client";

// Bank or card statement to monthly totals (ADR-0037, ADR-0043). The file stays in the browser between preview and save: the server
// keeps only the totals and the payee labels.
import { useState, type FormEvent } from "react";
import { Num } from "@/components/M";
import { categoryName } from "@/lib/format";
import type { SpendPreview } from "@/lib/types";
import { post } from "@/lib/write";

interface Chosen { file: File; account: string; password: string }

export function BankStatement({ accounts, choices, onSaved }: { accounts: string[]; choices: string[]; onSaved: () => void }) {
  const [chosen, setChosen] = useState<Chosen>({ file: new File([], ""), account: accounts[0] ?? "Bank", password: "" });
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
    if (!chosen.file.name) return;
    void run(async () => {
      setPreview(await send<SpendPreview>("preview"));
      return "Read. Nothing is saved yet.";
    });
  }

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
    <section aria-label="Bank statement">
      <form onSubmit={read}>
        <fieldset disabled={busy}>
          <legend>Read a bank or card statement</legend>
          <p>A bank statement (PDF, CSV or XLSX) with a running balance, or an SBI Card statement (PDF), which is saved as SBI Card whatever name is given below. It is read on this computer, and only monthly totals and the payees you label are kept. Use the same account name every time.</p>
          <label>Bank account <input name="account" required maxLength={60} value={chosen.account} onChange={(e) => change({ account: e.target.value })} /></label>
          <label>Statement file <input name="file" type="file" required accept=".pdf,.csv,.xlsx" onChange={(e) => change({ file: e.target.files?.[0] ?? new File([], "") })} /></label>
          <label>PDF password, if it has one <input name="password" type="password" autoComplete="off" value={chosen.password} onChange={(e) => change({ password: e.target.value })} /></label>
          <button type="submit">Read statement</button>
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
                <td>{m.skipped === null ? "Will be saved" : `Skipped: ${m.skipped}`}</td></tr>))}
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
