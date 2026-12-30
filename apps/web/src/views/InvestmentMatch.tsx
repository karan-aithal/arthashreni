import { Num } from "@/components/M";
import type { InvestmentLine, Spending } from "@/lib/types";

const PLATFORM: Record<string, string> = { ZERODHA: "Zerodha", INDMONEY: "INDmoney" };
const STATE: Record<InvestmentLine["state"], string> = {
  IN_LEDGER: "In your portfolio",
  WAITING: "Waiting for units (up to 10 days)",
  NOT_IN_LEDGER: "Paid, but not in your portfolio",
  NO_PAYMENT: "In your portfolio, but no payment found",
};

export function InvestmentMatch({ v }: { v: Spending["investments"] }) {
  if (v.lines.length === 0 && v.unread.length === 0) return null;
  return (
    <section aria-labelledby="matched">
      <h2 id="matched">Investments: bank and portfolio</h2>
      {v.problems > 0 && <p className="banner bad" role="alert">{v.problems} investment(s) are only on one side. Check them below.</p>}
      {v.unread.length > 0 && <p>Read the statements of {v.unread.map((m) => m.slice(0, 7)).join(", ")} again to check their investments.</p>}
      {v.lines.length > 0 && (
        <div className="scroll"><table>
          <caption>Investment payments, those to check first</caption>
          <thead><tr><th scope="col">Date</th><th scope="col">Paid from</th><th scope="col">Platform</th><th scope="col" className="n">Amount</th><th scope="col">Bought</th><th scope="col">Result</th></tr></thead>
          <tbody>{v.lines.map((x, i) => (
            <tr key={i}><th scope="row">{x.day}</th><td>{x.account ?? "Not found"}</td><td>{x.platform ? PLATFORM[x.platform] ?? x.platform : "Not named"}</td>
              <td><Num m={x.amount} kind="inr" /></td><td>{x.asset ? `${x.asset}, ${x.bought_on}` : "Nothing"}</td><td>{STATE[x.state]}</td></tr>))}
          </tbody>
        </table></div>
      )}
      <p>A payment matches a purchase, or a deposit to the platform&apos;s balance, on the same platform within 10 days and 1% of the amount. &quot;Not in your portfolio&quot; usually means that the platform&apos;s statement is not uploaded yet; it can also be a failed order whose money came back.</p>
      {v.unchecked > 0 && <p>{v.unchecked} purchase(s) could not be checked, because no complete bank statement covers their dates.</p>}
    </section>
  );
}
