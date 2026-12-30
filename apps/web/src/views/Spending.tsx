import type { ReactNode } from "react";
import { Num } from "@/components/M";
import { categoryName } from "@/lib/format";
import { InvestmentMatch } from "@/views/InvestmentMatch";
import type { SpendMonth, Spending } from "@/lib/types";

const ROWS: [string, (m: SpendMonth) => SpendMonth["spent"], ("inr" | "pct")?][] = [
  ["Income", (m) => m.income],
  ["Spent", (m) => m.spent],
  ["Saved (income less spent)", (m) => m.saved],
  ["Savings rate", (m) => m.savings_rate, "pct"],
  ["Invested or moved to own accounts", (m) => m.not_spent],
  ["All money in", (m) => m.money_in],
  ["Money in, not sorted", (m) => m.unsorted],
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
      <p>
        Savings rate: <Num m={s.savings_rate} kind="pct" /> of an average income of <Num m={s.average_income} kind="inr" />{" "}
        ({s.income_months} complete month(s) with known income).
      </p>
      {s.months.length === 0 ? <p>No month saved yet. Read a statement to start.</p> : (
        <div className="scroll"><table>
          <caption>Money per month, newest first</caption>
          <thead><tr><th scope="col">Category</th>{s.months.map((m) => <th scope="col" className="n" key={m.month}>{m.month.slice(0, 7)}</th>)}</tr></thead>
          <tbody>
            {ROWS.map(([label, of, kind = "inr"]) => (
              <tr key={label}><th scope="row">{label}</th>{s.months.map((m) => <td key={m.month}><Num m={of(m)} kind={kind} /></td>)}</tr>))}
            {s.categories.map((c) => (
              <tr key={c}><th scope="row">{categoryName(c)}</th>{s.months.map((m) => <td key={m.month}><Num m={m.categories[c]} kind="inr" /></td>)}</tr>))}
            <tr><th scope="row">Accounts</th>{s.months.map((m) => (
              <td key={m.month}>{m.accounts.join(", ")}{m.without.length > 0 && `; no statement for ${m.without.join(", ")}`}</td>))}</tr>
          </tbody>
        </table></div>
      )}
      <InvestmentMatch v={s.investments} />
      <p>Income is salary, interest and what you mark as other income. Refunds, transfers between your own accounts and money that is not sorted are left out. Saved is what income leaves after spending, so an investment counts as saved.</p>
      <p>Estimated means the figure may be incomplete: the statement may not cover the whole month, or an account has no statement for it. A refund counts as money in; it does not lower a category. A card bill paid from a bank is left out as far as the card statement shows it as received, because its purchases are counted; what stays under Card payment went to a card without a statement here.</p>
    </>
  );
}
