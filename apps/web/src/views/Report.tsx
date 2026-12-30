import { DecisionForm, StoreMonth } from "@/components/Decide";
import { Num, Stated } from "@/components/M";
import type { Decision, EvidenceSet, Explanation, Review } from "@/lib/types";

const FINAL = ["APPROVE", "MODIFY"];
const hasMoney = (amount: string) => /[1-9]/.test(amount);

function History({ items }: { items: Decision[] }) {
  if (items.length === 0) return <p>Not decided.</p>;
  return (
    <ul>{items.map((d) => (
      <li key={d.id}>
        {d.decision}{d.modified_inr && <> to <Num m={d.modified_inr} kind="inr" /></>}: {d.reason} <small>({d.decided_at.slice(0, 10)})</small>
      </li>))}
    </ul>
  );
}

function Evidence({ ids, evidence }: { ids: string[]; evidence: EvidenceSet }) {
  return (
    <details>
      <summary>Evidence behind this line</summary>
      {ids.map((id) => {
        const item = evidence.items[id];
        if (!item) return <p key={id}>{id}: not available</p>;
        return (
          <section key={id}>
            <h4>{item.title} <small>[{id}]</small></h4>
            {item.notes.map((n, i) => <p key={i}>{n}</p>)}
            {item.facts.length > 0 && (
              <div className="scroll"><table>
                <caption>{item.title}</caption>
                <thead><tr><th scope="col">What</th><th scope="col" className="n">Value</th></tr></thead>
                <tbody>{item.facts.map((f, i) => (<tr key={i}><th scope="row">{f.label}</th><td><Num m={f.value} dp={4} /></td></tr>))}</tbody>
              </table></div>
            )}
          </section>
        );
      })}
    </details>
  );
}

function ModelText({ x }: { x: Explanation }) {
  return (
    <section>
      <h2>Explanation by the local model</h2>
      {x.text ? (
        <>
          {!x.current && <p className="banner bad" role="note">The review has changed since this was written. Trust the figures on this page, not this text.</p>}
          <p>{x.text.replace(/\[E:/g, "[")}</p>
          <p><small>Written on {x.written_at.slice(0, 10)} by {x.model} on this computer. Numbers and sources were checked by code; the meaning was not, so a sentence can still be wrong. It has no effect on the recommendation.</small></p>
        </>
      ) : <p>No explanation this month: {x.note}. The report above is complete without it.</p>}
    </section>
  );
}

export function ReportView({ review, evidence, onChange = () => {} }: { review: Review; evidence?: EvidenceSet; onChange?: () => void }) {
  const r = review.recommendation;
  const e = r.envelope;
  const of = (lineId: number) => review.decisions.filter((d) => d.line_id === lineId); // newest first
  const isFinal = (lineId: number) => FINAL.includes(of(lineId)[0]?.decision ?? "");
  const open = review.line_ids.filter((id) => !isFinal(id));
  return (
    <>
      <h1>Monthly report {r.period}</h1>
      <p className="banner">{r.label}. {review.stored ? "Stored recommendation." : "Not yet stored: this is what the engines produce now."} A decision is only recorded: you place any order yourself.</p>
      {!review.stored && <StoreMonth period={r.period} asOf={r.review_date} onDone={onChange} />}
      <dl className="kv">
        <dt>Review date</dt><dd>{r.review_date}</dd>
        <dt>Risk level</dt><dd>{r.risk_level}</dd>
        <dt>Overall action</dt><dd data-testid="overall-action">{r.overall_action}</dd>
        <dt>Data confidence</dt><dd>{r.confidence}</dd>
        <dt>Human approval required</dt><dd>{r.human_approval_required ? "Yes" : "No"}</dd>
      </dl>
      {review.blockers.length > 0 && (
        <div className="banner bad" role="note">
          <strong>These hold back new money this month. How to fix each one:</strong>
          <ul>{review.blockers.map((b) => <li key={b.what}>{b.what}: {b.page ? <a href={b.page}>{b.page === "/plan" ? "enter it on the Plan page" : "fix it on the Data quality page"}</a> : <code>{b.fix}</code>}</li>)}</ul>
        </div>
      )}
      {review.blockers.length === 0 && r.missing.length > 0 && <div className="banner" role="note"><strong>Missing for a personalised plan:</strong><ul>{r.missing.map((x) => <li key={x}>{x}</li>)}</ul></div>}
      <h2>Budget envelope</h2>
      <dl className="kv">
        <dt>Opening budget</dt><dd><Stated value={e.opening_budget_inr} asOf={r.review_date} /></dd>
        <dt>Committed SIPs</dt><dd><Stated value={e.committed_sip_inr} asOf={r.review_date} /></dd>
        <dt>New allocations</dt><dd><Stated value={e.new_allocations_inr} asOf={r.review_date} /></dd>
        <dt>Reserve transfers</dt><dd><Stated value={e.reserve_transfers_inr} asOf={r.review_date} /></dd>
        <dt>Unallocated</dt><dd><Stated value={e.unallocated_inr} asOf={r.review_date} /></dd>
      </dl>
      <h2>Lines</h2>
      {r.lines.length === 0 ? <p>No lines.</p> : r.lines.map((l, i) => {
        const lineId = review.line_ids[i];
        const label = `${l.subject}: ${l.action}`;
        return (
          <article key={i}>
            <h3>{label} <Stated value={l.amount_inr} status={l.data_freshness} asOf={r.review_date} /></h3>
            <dl className="kv">
              <dt>Reasons</dt><dd>{l.reasons.join("; ")}</dd><dt>Risks</dt><dd>{l.risks.join("; ")}</dd>
              <dt>Evidence</dt><dd>{l.evidence_ids.join(", ")}</dd><dt>Invalid if</dt><dd>{l.invalidation_conditions.join("; ")}</dd>
              <dt>Data freshness</dt><dd>{l.data_freshness}</dd><dt>Confidence</dt><dd>{l.confidence}</dd>
            </dl>
            {evidence && <Evidence ids={l.evidence_ids} evidence={evidence} />}
            {review.id !== null && (
              <>
                <History items={of(lineId)} />
                {!isFinal(lineId) && (
                  <DecisionForm recommendationId={review.id} lineId={lineId} label={label} canModify={hasMoney(l.amount_inr)} onDone={onChange} />
                )}
              </>
            )}
          </article>
        );
      })}
      {review.id !== null && open.length > 1 && (
        <>
          <h2>Decide the rest at once</h2>
          <DecisionForm recommendationId={review.id} lineId={null} label="all lines without a final decision" canModify={false} onDone={onChange} />
        </>
      )}
      {r.warnings.length > 0 && (<><h2>Warnings</h2><ul>{r.warnings.map((w) => <li key={w}>{w}</li>)}</ul></>)}
      {r.assumptions.length > 0 && (<><h2>Assumptions</h2><ul>{r.assumptions.map((w) => <li key={w}>{w}</li>)}</ul></>)}
      <h2>Stress scenarios (scenarios, not predictions)</h2>
      <div className="scroll"><table>
        <caption>Stress scenarios</caption>
        <thead><tr><th scope="col">Scenario</th><th scope="col" className="n">Impact (INR)</th><th scope="col" className="n">Impact (%)</th></tr></thead>
        <tbody>{r.scenarios.map((s) => (
          <tr key={s.id}><th scope="row">{s.label}</th><td><Stated value={s.total_inr} status={s.status} asOf={r.review_date} /></td><td><Stated value={s.total_pct} kind="pct" status={s.status} asOf={r.review_date} /></td></tr>))}
        </tbody>
      </table></div>
      {review.explanation && <ModelText x={review.explanation} />}
      <p>Sources: {r.sources.join(", ")}</p>
    </>
  );
}
