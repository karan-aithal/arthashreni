import { Num } from "@/components/M";
import type { ImportDetail } from "@/lib/types";

/** One import batch, row by row, exactly as the file states it. */
export function ImportReviewView({ d }: { d: ImportDetail }) {
  return (
    <>
      <p>
        {d.file_name}: {d.status === "PREVIEW" ? "preview, not in the ledger yet" : d.status.toLowerCase()}. New rows: {d.new} of {d.rows.length}.
      </p>
      {d.blocking.length > 0 && <div role="alert"><p>This file cannot be added:</p><ul>{d.blocking.map((b) => <li key={b}>{b}</li>)}</ul></div>}
      {d.warnings.length > 0 && <ul>{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <div className="scroll"><table>
        <caption>Rows in {d.file_name}</caption>
        <thead><tr><th scope="col">Row</th><th scope="col">Status</th><th scope="col">Date</th><th scope="col">Type</th><th scope="col">Asset</th><th scope="col" className="n">Quantity</th><th scope="col" className="n">Price</th><th scope="col" className="n">Net cash (INR)</th><th scope="col">Note</th></tr></thead>
        <tbody>{d.rows.map((r) => (
          <tr key={r.row_no}><td>{r.row_no}</td><td>{r.status}</td><td>{r.date ?? "—"}</td><td>{r.type}</td><td>{r.asset ?? "—"}</td>
            <td><Num m={r.quantity ?? undefined} dp={3} /></td><td><Num m={r.price ?? undefined} dp={4} /></td><td><Num m={r.net_cash_inr ?? undefined} kind="inr" /></td>
            <td>{[r.reason, r.raw].filter(Boolean).join(" · ") || "—"}</td></tr>))}
        </tbody>
      </table></div>
    </>
  );
}
