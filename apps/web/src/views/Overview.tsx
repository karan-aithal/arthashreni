import Link from "next/link";
import { Allocation, RangeNote } from "@/components/Allocation";
import { Num, Stated } from "@/components/M";
import { Panel } from "@/components/Panel";
import type { Loaded } from "@/lib/api";
import { fmtMonth, words } from "@/lib/format";
import type { Health, M, Plan, Portfolio, Review, Risk } from "@/lib/types";

const BREACH = "band_breach:asset_class:";

function ThisMonth({ review, health }: { review: Review; health: Health }) {
  const rec = review.recommendation;
  const blocked = health.blocks_monthly_review;
  return (
    <section className={`banner wide ${blocked ? "bad" : review.blockers.length > 0 ? "" : "calm"}`} aria-labelledby="month">
      <h2 id="month">{fmtMonth(rec.period)}: <span data-code={rec.overall_action}>{words(rec.overall_action).toLowerCase()}</span></h2>
      {blocked && <p role="alert">The monthly review is blocked: unresolved ledger differences or quarantined data. <Link href="/data-quality">Fix it on the Data quality page</Link></p>}
      {review.blockers.length > 0 && (
        <>
          <p>These hold back new money:</p>
          <ul>{review.blockers.map((b) => <li key={b.what}>{b.what}{b.page ? <>: <Link href={b.page}>fix it</Link></> : <>: <code>{b.fix}</code></>}</li>)}</ul>
        </>
      )}
      <p>{rec.label}. {rec.human_approval_required && "Needs your approval. "}<Link href="/report">Open the monthly report</Link></p>
    </section>
  );
}

export function OverviewView({
  portfolio: p, risk, review, health, plan,
}: {
  portfolio: Portfolio; risk: Risk; review: Review; health: Health; plan?: Loaded<Plan>;
}) {
  const rec = review.recommendation;
  const e = rec.envelope;
  const xirr = p.returns.find((r) => r.measure === "XIRR");
  const breach: Record<string, M> = Object.fromEntries(risk.signals.filter((s) => s.id.startsWith(BREACH)).map((s) => [s.id.slice(BREACH.length), s.value]));
  return (
    <>
      <h1>Overview</h1>
      <p>{p.dataset} dataset, valued as of {p.as_of}. FX rate type: {p.fx_rate_type ?? "none used"}.</p>
      <dl className="figures">
        <div className="lead"><dt>Market value of {p.totals.holdings} holdings</dt><dd><Num m={p.totals.value_inr} kind="inr" /></dd></div>
        <div><dt>Cost</dt><dd><Num m={p.totals.cost_inr} kind="inr" /></dd></div>
        <div><dt>Unrealised gain</dt><dd><Num m={p.totals.unrealised_inr} kind="inr" /></dd><dd><Num m={p.totals.unrealised_pct} kind="pct" /></dd></div>
        {xirr && <div><dt>XIRR (money-weighted, a year)</dt><dd><Num m={xirr.result} kind="pct" /></dd></div>}
      </dl>
      <ThisMonth review={review} health={health} />
      <div className="desk wide-first">
        <Panel title="Allocation against your policy" link={["/portfolio#allocation", "All allocations"]}>
          <RangeNote plan={plan} />
          <Allocation dimension="asset_class" label="Asset class" slices={p.allocation.asset_class ?? []} plan={plan} breach={breach} />
        </Panel>
        <div>
          <Panel title="Risk" link={["/risk", "Risk monitor"]}>
            <p className="level" data-testid="risk-level" data-code={risk.level.level}>{words(risk.level.level)}</p>
            {risk.level.drivers.length > 0 && <><p>What drives it:</p><ul>{risk.level.drivers.map((d) => <li key={d}>{words(d)}</li>)}</ul></>}
            <dl className="kv">
              <dt>Signals with data</dt><dd>{risk.level.available} of {risk.level.total}</dd>
              <dt>Data confidence</dt><dd>{words(risk.confidence.level)}</dd>
              <dt>New alerts</dt><dd>{risk.alerts.length}</dd>
            </dl>
          </Panel>
          <Panel title="Budget this month" link={["/report", "Report"]}>
            <dl className="kv">
              <dt>Budget</dt><dd><Stated value={rec.budget_inr} asOf={rec.review_date} /></dd>
              <dt>Running SIPs</dt><dd><Stated value={e.committed_sip_inr} asOf={rec.review_date} /></dd>
              <dt>New money suggested</dt><dd><Stated value={e.new_allocations_inr} asOf={rec.review_date} /></dd>
              <dt>Not allocated</dt><dd><Stated value={e.unallocated_inr} asOf={rec.review_date} /></dd>
            </dl>
          </Panel>
          <Panel title="Data" link={["/data-quality", "Data quality"]}>
            <dl className="kv">
              <dt>Quarantined items</dt><dd>{health.pending_quarantine}</dd>
              <dt>Ledger differences</dt><dd>{health.ledger_differences}</dd>
            </dl>
          </Panel>
        </div>
      </div>
    </>
  );
}
