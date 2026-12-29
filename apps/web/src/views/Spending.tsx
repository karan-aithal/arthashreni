import type { ReactNode } from "react";
import { Num } from "@/components/M";
import { categoryName } from "@/lib/format";
import type { SpendMonth, Spending } from "@/lib/types";

const ROWS: [string, (m: SpendMonth) => SpendMonth["spent"]][] = [
  ["Spent", (m) => m.spent],
  ["Invested or moved to own accounts", (m) => m.not_spent],
  ["Money in", (m) => m.money_in],
];

export function SpendingView({ s, children }: { s: Spending; children?: ReactNode }) {
  return (
    <>
      <h1>Spending</h1>
      {children}
      <p>
        {s.dataset} dataset. Average spent per month: <Num m={s.average_spent} kind="inr" />{" "}
        ({s.average_months} complete month(s) counted; investments and own transfers left out).
      </p>
      {s.months.length === 0 ? <p>No month saved yet. Read a statement to start.</p> : (
        <div className="scroll"><table>
          <caption>Money per month, newest first</caption>
          <thead><tr><th scope="col">Category</th>{s.months.map((m) => <th scope="col" key={m.month}>{m.month.slice(0, 7)}</th>)}</tr></thead>
          <tbody>
            {ROWS.map(([label, of]) => (
              <tr key={label}><th scope="row">{label}</th>{s.months.map((m) => <td key={m.month}><Num m={of(m)} kind="inr" /></td>)}</tr>))}
            {s.categories.map((c) => (
              <tr key={c}><th scope="row">{categoryName(c)}</th>{s.months.map((m) => <td key={m.month}><Num m={m.categories[c]} kind="inr" /></td>)}</tr>))}
            <tr><th scope="row">Accounts</th>{s.months.map((m) => (
              <td key={m.month}>{m.accounts.join(", ")}{m.without.length > 0 && `; no statement for ${m.without.join(", ")}`}</td>))}</tr>
          </tbody>
        </table></div>
      )}
      <p>Estimated means the figure may be incomplete: the statement may not cover the whole month, or an account has no statement for it. A refund counts as money in; it does not lower a category. A card bill paid from a bank is left out as far as the card statement shows it as received, because its purchases are counted; what stays under Card payment went to a card without a statement here.</p>
    </>
  );
}
