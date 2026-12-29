"use client";

// Personal context and Investment Policy Statement (ADR-0038). Nothing is chosen for the investor: bands start
// empty, a draft is never used, and approving it is the investor's own click with a note.
import { useState, type FormEvent } from "react";
import { post } from "@/lib/write";
import type { PolicyState } from "@/lib/types";

const AMOUNTS: [string, string][] = [
  ["essential_expenses_inr", "Essential expenses a month (INR)"],
  ["emergency_fund_inr", "Emergency fund saved (INR)"],
  ["take_home_income_inr", "Take-home income a month (INR)"],
  ["loans_emi_inr", "Loan EMIs a month (INR)"],
  ["cash_reserves_inr", "Other cash reserves (INR)"],
];
const RULES: [string, string][] = [
  ["max_holding", "Largest share of one fund or stock (empty: no limit)"],
  ["emergency_fund_min_months", "Months of expenses to keep as emergency fund"],
  ["max_monthly_mix_change", "Largest change of the mix in a month"],
  ["cooldown_months", "Months to wait after a change"],
];
const DEFAULTS = { max_holding: null, emergency_fund_min_months: "6", max_monthly_mix_change: "0.05", cooldown_months: "3" };

type Band = { low?: string; high?: string };
type Bands = Record<string, Band>;
type Rules = Record<string, unknown> & { asset_class_bands?: Bands; fund_bands?: Bands };

const filled = (bands: Bands = {}) => Object.fromEntries(Object.entries(bands).filter(([, b]) => b.low || b.high));
const current = (c?: { value: unknown; certainty: string }) => (c ? `now ${JSON.stringify(c.value)}, ${c.certainty.toLowerCase()}` : "not set");

export function PolicySetup({ s, onSaved }: { s: PolicyState; onSaved: () => void }) {
  const [entered, setEntered] = useState<Record<string, string>>({});
  const [assumed, setAssumed] = useState<Record<string, boolean>>({});
  const [rules, setRules] = useState<Rules>(() => (s.latest?.body as Rules | undefined) ?? DEFAULTS);
  const [statement, setStatement] = useState<{ file: File | null; password: string }>({ file: null, password: "" });
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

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

  const readStatement = () => {
    const { file, password } = statement;
    if (!file) return;
    void run(async () => {
      const query = new URLSearchParams({ name: file.name });
      const secret: Record<string, string> = password ? { "X-Statement-Password": encodeURIComponent(password) } : {};
      const r = await post<{ months: number; proposed: Record<string, string>; already_saved: string[] }>(`/policy/context/from-statement?${query}`, file, secret);
      const names = Object.keys(r.proposed);
      setEntered((now) => ({ ...now, ...r.proposed }));
      setAssumed((now) => ({ ...now, ...Object.fromEntries(names.map((n) => [n, true])) }));
      setStatement({ file, password: "" });
      const same = r.already_saved.length ? ` ${r.already_saved.length} figure(s) are already saved with the same value.` : "";
      if (names.length) return `Filled ${names.length} figure(s) from ${r.months} month(s). Check them, then save. Nothing is saved yet.${same}`;
      return same ? `Nothing to change:${same}` : "The statement gave no figure; enter them by hand.";
    });
  };

  function saveContext(e: FormEvent) {
    e.preventDefault();
    const entries: Record<string, { value: unknown; certainty: string }> = {};
    const add = (name: string, value: unknown) => (entries[name] = { value, certainty: assumed[name] ? "ASSUMED" : "KNOWN" });
    for (const [name] of AMOUNTS) if (entered[name]?.trim()) add(name, entered[name].trim());
    if (entered.income_stable) add("income_stable", entered.income_stable === "yes");
    if (entered.planned === "none") add("planned_expenses", []);
    if (entered.planned === "listed")
      add("planned_expenses", (entered.expenses ?? "").split("\n").filter((l) => l.trim()).map((l) => {
        const [date, amount] = l.trim().split(/\s+/);
        return { date, amount };
      }));
    void run(async () => {
      if (!Object.keys(entries).length) return "Nothing entered.";
      const { saved } = await post<{ saved: number }>("/policy/context", entries);
      setEntered({});
      setAssumed({});
      onSaved();
      return `Saved ${saved} figure(s).`;
    });
  }

  const setBand = (group: "asset_class_bands" | "fund_bands", key: string, edge: "low" | "high", v: string) =>
    setRules((r) => ({ ...r, [group]: { ...r[group], [key]: { ...r[group]?.[key], [edge]: v.trim() } } }));

  const upload = (file?: File) => {
    if (!file) return;
    void run(async () => {
      const body: unknown = JSON.parse(await file.text());
      if (typeof body !== "object" || body === null || Array.isArray(body)) throw new Error("the file is not an IPS");
      setRules(body as Rules);
      return "File loaded into the form. Check it, then save it as a draft.";
    });
  };

  function saveDraft(e: FormEvent) {
    e.preventDefault();
    const body: Rules = { ...rules, asset_class_bands: filled(rules.asset_class_bands), fund_bands: filled(rules.fund_bands) };
    for (const [name] of RULES) if (body[name] === "") body[name] = name === "max_holding" ? null : undefined;
    void run(async () => {
      const { version } = await post<{ version: number }>("/policy/ips/draft", body);
      onSaved();
      return `Saved draft ${version}. Read it below, then approve it. A draft is not used.`;
    });
  }

  function approve(e: FormEvent) {
    e.preventDefault();
    const version = s.latest?.version;
    if (!window.confirm(`Approve IPS version ${version}? Recommendations will follow it.`)) return;
    void run(async () => {
      await post(`/policy/ips/${version}/approve`, { note });
      setNote("");
      onSaved();
      return `Version ${version} approved.`;
    });
  }

  const bandRow = (group: "asset_class_bands" | "fund_bands", key: string, label: string) => (
    <tr key={key}>
      <th scope="row">{label}</th>
      {(["low", "high"] as const).map((edge) => (
        <td key={edge}><input inputMode="decimal" aria-label={`${label} ${edge}`} value={String(rules[group]?.[key]?.[edge] ?? "")} onChange={(e) => setBand(group, key, edge, e.target.value)} /></td>
      ))}
    </tr>
  );

  return (
    <section aria-label="Set up">
      <h2>Set up</h2>
      <p role="status">{message}</p>
      <form onSubmit={saveContext}>
        <fieldset disabled={busy}>
          <legend>1. Your figures</legend>
          <p>Fill only what you want to change. Tick “estimate” for a figure you are not sure of.</p>
          <label>Fill from a bank statement (PDF, CSV or XLSX) <input type="file" accept=".pdf,.csv,.xlsx" onChange={(e) => setStatement({ ...statement, file: e.target.files?.[0] ?? null })} /></label>
          <label>PDF password, if it has one <input type="password" autoComplete="off" value={statement.password} onChange={(e) => setStatement({ ...statement, password: e.target.value })} /></label>
          <button type="button" disabled={!statement.file} onClick={readStatement}>Fill from statement</button>
          {AMOUNTS.map(([name, label]) => (
            <p key={name}>
              <label>{label} <input inputMode="decimal" placeholder={current(s.context[name])} value={entered[name] ?? ""} onChange={(e) => setEntered({ ...entered, [name]: e.target.value })} /></label>
              <label><input type="checkbox" checked={assumed[name] ?? false} onChange={(e) => setAssumed({ ...assumed, [name]: e.target.checked })} /> estimate</label>
            </p>
          ))}
          <label>Is your income stable? ({current(s.context.income_stable)})
            <select value={entered.income_stable ?? ""} onChange={(e) => setEntered({ ...entered, income_stable: e.target.value })}>
              <option value="">leave as it is</option><option value="yes">yes</option><option value="no">no</option>
            </select>
          </label>
          <label>Large planned expenses ({current(s.context.planned_expenses)})
            <select value={entered.planned ?? ""} onChange={(e) => setEntered({ ...entered, planned: e.target.value })}>
              <option value="">leave as it is</option><option value="none">none planned</option><option value="listed">listed below</option>
            </select>
          </label>
          {entered.planned === "listed" && (
            <label>One per line: date (YYYY-MM-DD) and amount <textarea rows={3} value={entered.expenses ?? ""} onChange={(e) => setEntered({ ...entered, expenses: e.target.value })} /></label>
          )}
          <button type="submit">Save figures</button>
        </fieldset>
      </form>

      <form onSubmit={saveDraft}>
        <fieldset disabled={busy}>
          <legend>2. Investment Policy Statement</legend>
          <p>Shares are fractions of the whole portfolio: 0.3 is 30%. Leave a class empty to leave it out. The choice is yours; nothing is suggested.</p>
          <label>Upload an IPS file (JSON) <input type="file" accept=".json,application/json" onChange={(e) => upload(e.target.files?.[0])} /></label>
          <div className="scroll"><table>
            <caption>Bands per asset class</caption>
            <thead><tr><th scope="col">Class</th><th scope="col">Low</th><th scope="col">High</th></tr></thead>
            <tbody>{s.asset_classes.map((c) => bandRow("asset_class_bands", c, c))}</tbody>
          </table></div>
          {s.funds.length > 0 && (
            <div className="scroll"><table>
              <caption>Bands per mutual fund (optional)</caption>
              <thead><tr><th scope="col">Fund</th><th scope="col">Low</th><th scope="col">High</th></tr></thead>
              <tbody>{s.funds.map((f) => bandRow("fund_bands", f.key, f.name))}</tbody>
            </table></div>
          )}
          {RULES.map(([name, label]) => (
            <label key={name}>{label} <input inputMode="decimal" value={String(rules[name] ?? "")} onChange={(e) => setRules({ ...rules, [name]: e.target.value.trim() })} /></label>
          ))}
          <button type="submit">Save as draft</button>
        </fieldset>
      </form>

      {s.latest?.status === "DRAFT" && (
        <form onSubmit={approve}>
          <fieldset disabled={busy}>
            <legend>3. Approve draft {s.latest.version}</legend>
            <pre>{JSON.stringify(s.latest.body, null, 2)}</pre>
            <label>Why you approve it <textarea required maxLength={2000} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></label>
            <button type="submit" disabled={!note.trim()}>Approve this draft</button>
          </fieldset>
        </form>
      )}
    </section>
  );
}
