"use client";

// Savings account statement to the emergency fund figure (ADR-0041). Reading proposes; saving is a second click.
import { useState, type FormEvent } from "react";
import { Num } from "@/components/M";
import { useAction } from "@/lib/action";
import type { SavingsPreview } from "@/lib/types";
import { post } from "@/lib/write";

export function EmergencyFund({ onSaved }: { onSaved: () => void }) {
  const { busy, message, run } = useAction();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<SavingsPreview | null>(null);

  function read(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!file) return;
    const password = String(new FormData(e.currentTarget).get("password") ?? "");
    setPreview(null);
    void run(async () => {
      const query = new URLSearchParams({ name: file.name });
      const secret: Record<string, string> = password ? { "X-Statement-Password": encodeURIComponent(password) } : {};
      setPreview(await post<SavingsPreview>(`/emergency-fund/from-statement?${query}`, file, secret));
      return "Read. Nothing is saved yet.";
    });
  }

  const save = (p: SavingsPreview) => void run(async () => {
    await post("/policy/context", { emergency_fund_inr: { value: p.proposed, certainty: p.certainty } });
    setPreview(null);
    onSaved();
    return "Saved as your emergency fund.";
  });

  return (
    <section aria-label="Emergency fund">
      <h2>Emergency fund from a statement</h2>
      <form onSubmit={read}>
        <fieldset disabled={busy}>
          <legend>Read a savings account statement</legend>
          <p>Upload the savings account statement, not the recurring deposit one. The closing balance is the emergency fund: money already moved to a recurring deposit is out of it. Use it only if the whole balance is for emergencies. The file is not kept.</p>
          <label>Statement (PDF, CSV or XLSX, or the post office mini statement XLS) <input type="file" required accept=".pdf,.csv,.xlsx,.xls" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); }} /></label>
          <label>PDF password, if it has one <input name="password" type="password" autoComplete="off" /></label>
          <button type="submit">Read balance</button>
        </fieldset>
      </form>
      <p role="status">{message}</p>
      {preview && (
        <>
          <p>Closing balance: <Num m={preview.balance} kind="inr" />{preview.certainty === "ASSUMED" && " The statement's last transaction is more than a month old, so this is saved as an estimate."}</p>
          {preview.already_saved && <p>This balance is already saved as your emergency fund. There is nothing to change.</p>}
          {preview.saved_later && <p>Your saved figure was entered on {preview.saved_later}, after this statement ends. Save this one only if it is the newer statement.</p>}
          <div className="scroll"><table>
            <caption>What moved the balance</caption>
            <thead><tr><th scope="col">Month</th><th scope="col">Money in</th><th scope="col">Same amount each month (such as an RD)</th><th scope="col">Other withdrawals</th><th scope="col">Balance at the end</th></tr></thead>
            <tbody>{preview.months.map((m) => (
              <tr key={m.month}><th scope="row">{m.month}</th><td><Num m={m.money_in} kind="inr" /></td><td><Num m={m.fixed_out} kind="inr" /></td><td><Num m={m.other_out} kind="inr" /></td><td><Num m={m.balance} kind="inr" /></td></tr>))}
            </tbody>
          </table></div>
          <p><button type="button" disabled={busy || preview.already_saved} onClick={() => save(preview)}>Save as my emergency fund</button></p>
        </>
      )}
    </section>
  );
}
