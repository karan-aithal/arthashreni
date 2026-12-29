"use client";

// Bank or card statement to monthly totals (ADR-0037, ADR-0043). The file stays in the browser between preview and save: the server
// keeps only the totals and the payee labels.
import { useState, type FormEvent } from "react";
import { Num } from "@/components/M";
import { categoryName } from "@/lib/format";
import type { SpendAccount, SpendPerson, SpendPreview } from "@/lib/types";
import { post } from "@/lib/write";

interface Chosen { file: File; account: string; password: string }

const ADD = " new"; // no account can have this key: names are trimmed

type Labels = Record<string, string>;

function People({ caption, who, what, people, choices, labels, busy, onChange }: {
  caption: string; who: string; what: string; people: SpendPerson[]; choices: string[]; labels: Labels; busy: boolean; onChange: (l: Labels) => void;
}) {
  return (
    <div className="scroll"><table>
      <caption>{caption}</caption>
      <thead><tr><th scope="col">{who}</th><th scope="col">Payments</th><th scope="col">Total</th><th scope="col">{what}</th></tr></thead>
      <tbody>{people.map((p) => (
        <tr key={p.payee}><th scope="row">{p.payee}</th><td>{p.payments}</td><td><Num m={p.total} kind="inr" /></td>
          <td><select aria-label={`${what} of ${p.payee}`} disabled={busy} value={labels[p.payee] ?? p.category}
            onChange={(e) => onChange({ ...labels, [p.payee]: e.target.value })}>
            {p.category === "mixed" && <option value="mixed" disabled>Mixed</option>}
            {choices.map((c) => <option key={c} value={c}>{categoryName(c)}</option>)}
          </select></td></tr>))}
      </tbody>
    </table></div>
  );
}

export function BankStatement({ card = false, accounts, choices, kinds, onSaved }: { card?: boolean; accounts: SpendAccount[]; choices: string[]; kinds: string[]; onSaved: () => void }) {
  const mine = accounts.filter((a) => a.card === card);
  const what = card ? "card" : "bank";
  const [chosen, setChosen] = useState<Chosen>({ file: new File([], ""), account: mine[0]?.key ?? ADD, password: "" });
  const [name, setName] = useState("");
  const [preview, setPreview] = useState<SpendPreview | null>(null);
  const [labels, setLabels] = useState<Labels>({});
  const [payers, setPayers] = useState<Labels>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const change = (part: Partial<Chosen>) => {
    setChosen({ ...chosen, ...part });
    setPreview(null); // the figures below belong to the earlier choice
    setLabels({});
    setPayers({});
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
    const { saved } = await post<{ saved: number }>("/spending/labels", { labels, payers });
    setLabels({});
    setPayers({});
    setPreview(await send<SpendPreview>("preview"));
    return `Remembered ${saved} name(s) and worked the months out again. The months are not saved yet.`;
  });

  const save = () => void run(async () => {
    const r = await send<{ saved: number; skipped: number }>("save");
    setPreview(null);
    setChosen({ ...chosen, password: "" });
    onSaved();
    return `Saved ${r.saved} month(s), skipped ${r.skipped}.`;
  });

  const waiting = Object.keys(labels).length + Object.keys(payers).length;
  const usable = preview?.months.filter((m) => m.skipped === null).length ?? 0;
  return (
    <section aria-label={card ? "Credit card statement" : "Bank statement"}>
      <form onSubmit={read}>
        <fieldset disabled={busy}>
          <legend>{card ? "Credit card statement" : "Bank statement"}</legend>
          <p>
            {card ? "The monthly PDF of an SBI Card, such as BPCL SBI Card. Cards of other banks can be added to the list, but the app cannot read their statements yet."
              : "PDF, CSV or XLSX with a running balance."}{" "}
            It is read on this computer, and only monthly totals, the names you label, and the date, platform and amount of investment payments are kept.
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
            <thead><tr><th scope="col">Month</th><th scope="col">Rows from and to</th><th scope="col">All money in</th><th scope="col">Income</th><th scope="col">Money in, not sorted</th><th scope="col">Spent</th><th scope="col">Invested or moved</th><th scope="col">Spent, uncategorised</th><th scope="col">On saving</th></tr></thead>
            <tbody>{preview.months.map((m) => (
              <tr key={m.month}><th scope="row">{m.month.slice(0, 7)}</th><td>{m.first_day} to {m.last_day}</td>
                <td><Num m={m.money_in} kind="inr" /></td><td><Num m={m.income} kind="inr" /></td><td><Num m={m.unsorted} kind="inr" /></td><td><Num m={m.spent} kind="inr" /></td><td><Num m={m.not_spent} kind="inr" /></td><td><Num m={m.uncategorised} kind="inr" /></td>
                <td>{m.skipped === null ? (m.replaces ? "Replaces the saved month" : "Will be saved") : `Skipped: ${m.skipped}`}</td></tr>))}
            </tbody>
          </table></div>
          <p>
            <button type="button" disabled={busy || waiting > 0 || usable === 0} onClick={save}>Save {usable} month(s)</button>
            {waiting > 0 && " Remember the changed names first."}
          </p>
          <h2>Who was paid</h2>
          <p>Change a wrong category once; it is remembered for later statements. Months already saved change only when you read their statement again and save it.</p>
          <People caption="Payees, largest total first" who="Payee" what="Category" people={preview.payees} choices={choices} labels={labels} busy={busy} onChange={setLabels} />
          {preview.payers.length > 0 && (
            <>
              <h2>Who paid you</h2>
              <p>Only salary, interest and other income count as income. Money a friend gives back is a refund.</p>
              <People caption="Payers, largest total first" who="Payer" what="Kind" people={preview.payers} choices={kinds} labels={payers} busy={busy} onChange={setPayers} />
            </>
          )}
          <p><button type="button" disabled={busy || waiting === 0} onClick={remember}>Remember {waiting} changed name(s)</button></p>
        </>
      )}
    </section>
  );
}
