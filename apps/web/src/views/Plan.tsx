import { Num } from "@/components/M";
import type { Plan } from "@/lib/types";

export function PlanView({ p }: { p: Plan }) {
  return (
    <>
      <h1>Plan</h1>
      <p>{p.dataset} dataset. What the monthly review works from. Change any of it in the forms below.</p>

      <h2>Monthly budget</h2>
      {p.budgets.length === 0 ? <p>No budget is set.</p> : (
        <dl className="kv">{p.budgets.map((b, i) => (
          <div key={i} className="row"><dt>From {b.effective_from}</dt><dd><Num m={b.amount} kind="inr" /></dd></div>))}
        </dl>
      )}

      <h2>SIPs (committed before anything else)</h2>
      <div className="scroll"><table>
        <caption>SIP mandates</caption>
        <thead><tr><th scope="col">Asset</th><th scope="col" className="n">Amount</th><th scope="col">Day</th><th scope="col">Platform</th><th scope="col">Status</th></tr></thead>
        <tbody>{p.sips.map((s, i) => (
          <tr key={i}><th scope="row">{s.asset}</th><td><Num m={s.amount} kind="inr" /></td><td>{s.day_of_month}</td><td>{s.platform}</td><td>{s.status}</td></tr>))}
        </tbody>
      </table></div>

      <h2>Reserves</h2>
      <div className="scroll"><table>
        <caption>Reserves</caption>
        <thead><tr><th scope="col">Reserve</th><th scope="col" className="n">Available</th><th scope="col" className="n">Blocked</th><th scope="col" className="n">Target</th></tr></thead>
        <tbody>{p.reserves.map((r) => (
          <tr key={r.name}><th scope="row">{r.name}</th><td><Num m={r.available} kind="inr" /></td><td><Num m={r.blocked} kind="inr" /></td><td><Num m={r.target} kind="inr" /></td></tr>))}
        </tbody>
      </table></div>

      <h2>Investment Policy Statement</h2>
      {p.ips === null ? <p className="banner">No approved IPS: nothing beyond committed SIPs is allocated.</p> : (
        <>
          <p>Version {p.ips.version}, approved {p.ips.approved_at.slice(0, 10)}. {p.ips.note}</p>
          <dl className="kv">{Object.entries(p.ips.rules).map(([k, v]) => (<div key={k} className="row"><dt>{k}</dt><dd>{v}</dd></div>))}</dl>
          <div className="scroll"><table>
            <caption>Policy limits (bands and limits are fractions of the portfolio)</caption>
            <thead><tr><th scope="col">Rule</th><th scope="col" className="n">Value</th></tr></thead>
            <tbody>{p.ips.facts.map((f) => (<tr key={f.label}><th scope="row">{f.label}</th><td><Num m={f.value} /></td></tr>))}</tbody>
          </table></div>
        </>
      )}

      <h2>Personal context</h2>
      <div className="scroll"><table>
        <caption>Personal financial context</caption>
        <thead><tr><th scope="col">Field</th><th scope="col">Certainty</th><th scope="col" className="n">Value</th></tr></thead>
        <tbody>{p.context.map((c) => (
          <tr key={c.field}><th scope="row">{c.field.replace(/_/g, " ")}</th><td>{c.certainty.toLowerCase()}</td>
            <td>{c.value ? <Num m={c.value} /> : c.text}</td></tr>))}
        </tbody>
      </table></div>
    </>
  );
}
