"use client";

// Income and spending from the saved statements, next to what the plan uses (ADR-0049). Nothing changes until
// the investor confirms a figure.
import { Num } from "@/components/M";
import { useAction } from "@/lib/action";
import type { FromSpending } from "@/lib/types";
import { post } from "@/lib/write";

const NAMES: Record<string, string> = { take_home_income_inr: "Take-home income a month", essential_expenses_inr: "Essential expenses a month" };

export function RealFigures({ items, onSaved }: { items: FromSpending[]; onSaved: () => void }) {
  const { busy, message, run } = useAction();
  if (items.length === 0) return null;
  const use = (x: FromSpending) => {
    if (!window.confirm(`Use ₹${x.found.value} for "${NAMES[x.field]}" in your plan?`)) return;
    void run(async () => {
      await post("/policy/context", { [x.field]: { value: x.found.value, certainty: "ASSUMED" } });
      onSaved();
      return `${NAMES[x.field]} saved as an estimate.`;
    });
  };
  const spent = items.find((x) => x.unplaced);
  return (
    <section aria-labelledby="real-figures">
      <h2 id="real-figures">Figures from your statements</h2>
      <p>Averages of the complete months on the Spending page. Nothing changes until you press a button. To save another amount, type it under Set up below.</p>
      <p role="status">{message}</p>
      <div className="scroll"><table>
        <caption>Your plan and your statements</caption>
        <thead><tr><th scope="col">Figure</th><th scope="col" className="n">In your plan now</th><th scope="col" className="n">From your statements</th><th scope="col">Months</th><th scope="col">Change</th></tr></thead>
        <tbody>{items.map((x) => (
          <tr key={x.field}><th scope="row">{NAMES[x.field] ?? x.field}</th><td>{x.now ? <Num m={x.now} kind="inr" /> : "Not set"}</td><td><Num m={x.found} kind="inr" /></td><td>{x.months}</td>
            <td>{x.same ? "Same" : <button type="button" disabled={busy} onClick={() => use(x)} aria-label={`Use ${NAMES[x.field]} from statements`}>Use this</button>}</td></tr>))}
        </tbody>
      </table></div>
      {spent && (
        <>
          <p>The statements show everything you spent, not only essentials, so this is an upper limit. <Num m={spent.unplaced!} kind="inr" /> of it a month has no category yet.</p>
          {spent.fund_then && !spent.same && <p>Your policy&apos;s minimum emergency fund is {spent.fund_now ? <><Num m={spent.fund_now} kind="inr" /> now and </> : null}<Num m={spent.fund_then} kind="inr" /> with the figure from your statements.</p>}
        </>
      )}
    </section>
  );
}
