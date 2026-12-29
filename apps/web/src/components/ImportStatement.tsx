"use client";

// Statement upload (ADR-0036). Uploading only previews; rows reach the ledger when the investor adds them.
import { useState, type FormEvent } from "react";
import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { ImportDetail } from "@/lib/types";
import { post } from "@/lib/write";
import { ImportReviewView } from "@/views/ImportReview";

const why = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** `deposit`: a post office recurring deposit, whose file names its own account (ADR-0042). */
export function UploadStatement({ deposit = false, accounts = [], onPreview }: { deposit?: boolean; accounts?: string[]; onPreview: (id: number) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [account, setAccount] = useState(accounts[0] ?? "");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setMessage("Reading the file…");
    try {
      const query = new URLSearchParams(deposit ? { name: file.name } : { name: file.name, account });
      const res = await post<{ batch_id: number; message: string }>(`/imports/preview?${query}`, file);
      setMessage(res.message || "Read. Check the rows below; nothing is in the ledger yet.");
      onPreview(res.batch_id);
    } catch (err) {
      setMessage(`Not read: ${why(err)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <legend>{deposit ? "Post office recurring deposit (RD)" : "Investment statement"}</legend>
        <p>
          {deposit ? "The deposit's transaction history from the post office's internet banking, as .xls. The file names its own deposit, so a new one is added by itself."
            : "A Zerodha Console tradebook (Coin funds: segment Mutual Funds) or a CSV template, as .csv or .xlsx."}{" "}
          Rows already in the ledger are skipped.
        </p>
        {!deposit && <label>
          Account
          <select name="account" value={account} onChange={(e) => setAccount(e.target.value)}>
            {accounts.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </label>}
        <label>
          {deposit ? "RD file" : "File"}
          <input name="file" type="file" required accept={deposit ? ".xls" : ".csv,.xlsx"} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <button type="submit">{deposit ? "Preview RD" : "Preview"}</button>
      </fieldset>
      <p role="status">{message}</p>
    </form>
  );
}

export function ReviewImport({ id, onDone }: { id: number; onDone: () => void }) {
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const loaded = useApi<ImportDetail>(`/imports/${id}`, version);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setMessage("Saving…");
    try {
      setMessage(await action());
      setVersion((v) => v + 1);
      onDone();
    } catch (e) {
      setMessage(`Not saved: ${why(e)}`);
    } finally {
      setBusy(false);
    }
  }

  function add(rows: number) {
    if (!window.confirm(`Add ${rows} row(s) to the ledger? Ledger rows can be corrected later but not deleted.`)) return;
    void run(async () => {
      const r = await post<{ inserted: number; open_differences: number }>(`/imports/${id}/commit`);
      const differences = r.open_differences ? ` Differences from statements to resolve: ${r.open_differences}.` : "";
      return `Added ${r.inserted} row(s) to the ledger.${differences}`;
    });
  }

  const discard = () => void run(async () => {
    await post(`/imports/${id}/reject`);
    return "Discarded. The ledger was not changed.";
  });

  return (
    <section aria-label={`Import ${id}`}>
      <h2>Import {id}</h2>
      <Load r={loaded}>{(d) => (
        <>
          <ImportReviewView d={d} />
          {d.status === "PREVIEW" && (
            <p>
              {d.can_commit && <button type="button" disabled={busy} onClick={() => add(d.new)}>Add {d.new} new row(s) to the ledger</button>}{" "}
              <button type="button" disabled={busy} onClick={discard}>Discard this preview</button>
            </p>
          )}
          {d.status === "PREVIEW" && !d.can_commit && (
            <p>{d.new === 0 ? "There is nothing new in this file." : "Some rows need attention (see Note), so the file cannot be added here. Fix the cause and upload it again."}</p>
          )}
        </>
      )}</Load>
      <p role="status">{message}</p>
    </section>
  );
}
