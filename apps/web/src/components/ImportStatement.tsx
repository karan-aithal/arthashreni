"use client";

// Statement upload (ADR-0036). Uploading only previews; rows reach the ledger when the investor adds them.
import { useState, type FormEvent } from "react";
import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { ImportDetail } from "@/lib/types";
import { post } from "@/lib/write";
import { ImportReviewView } from "@/views/ImportReview";

const why = (e: unknown) => (e instanceof Error ? e.message : String(e));

// A deposit (ADR-0042) and a CAS (ADR-0046) name their own accounts; a broker file does not.
const KINDS = {
  broker: { legend: "Investment statement", file: "File", button: "Preview", accept: ".csv,.xlsx",
    about: "A Zerodha Console tradebook (Coin funds: segment Mutual Funds), or a CSV template, as .csv or .xlsx." },
  indmoney: { legend: "US stocks (INDmoney)", file: "INDmoney report", button: "Preview US stocks", accept: ".xlsx",
    about: "INDmoney files, as .xlsx, one at a time: the Trades (Transactions) Report, then the Holdings Report. Add each to the ledger before you upload the next. Trades Reports of earlier years can follow at any time, and so can the Dividend Report and the Deposit and Withdrawal Report. Use the US stocks tax report last, and only if you cannot get the earlier Trades Reports: it estimates those purchases, and the real ones cannot be added after it. Stocks, splits and the public USD/INR rates are set up from the files. Upload a new Holdings Report to refresh the prices." },
  cas: { legend: "Mutual fund or demat statement (CAS)", file: "CAS file", button: "Preview CAS", accept: ".pdf",
    about: "The CAS PDF from CAMS or KFintech (choose the detailed one, with transactions), or from NSDL or CDSL (holdings only). The password is used for this one read and is not kept. New folios and funds are added from the file." },
  deposit: { legend: "Post office recurring deposit (RD)", file: "RD file", button: "Preview RD", accept: ".xls",
    about: "The deposit's transaction history from the post office's internet banking, as .xls. The file names its own deposit, so a new one is added by itself." },
};

export function UploadStatement({ kind = "broker", accounts = [], onPreview }: { kind?: keyof typeof KINDS; accounts?: string[]; onPreview: (id: number) => void }) {
  const k = KINDS[kind];
  const [file, setFile] = useState<File | null>(null);
  const [account, setAccount] = useState(accounts[0] ?? "");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const field = e.currentTarget.elements.namedItem("password") as HTMLInputElement | null;
    if (!file) return;
    setBusy(true);
    setMessage("Reading the file…");
    try {
      const query = new URLSearchParams({ name: file.name, ...(kind === "broker" ? { account } : kind === "indmoney" ? { only: "indmoney" } : {}) });
      const secret: Record<string, string> = field?.value ? { "X-Statement-Password": encodeURIComponent(field.value) } : {};
      const res = await post<{ batch_id: number; message: string }>(`/imports/preview?${query}`, file, secret);
      if (field) field.value = "";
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
        <legend>{k.legend}</legend>
        <p>{k.about} Rows already in the ledger are skipped.</p>
        {kind === "broker" && <label>
          Account
          <select name="account" value={account} onChange={(e) => setAccount(e.target.value)}>
            {accounts.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </label>}
        <label>
          {k.file}
          <input name="file" type="file" required accept={k.accept} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        {kind === "cas" && <label>CAS password <input name="password" type="password" required autoComplete="off" /></label>}
        <button type="submit">{k.button}</button>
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
