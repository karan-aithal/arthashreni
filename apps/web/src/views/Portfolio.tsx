import { Allocation, RangeNote } from "@/components/Allocation";
import { Holdings } from "@/components/Holdings";
import { Num } from "@/components/M";
import { Notes } from "@/components/Notes";
import { Panel } from "@/components/Panel";
import type { Loaded } from "@/lib/api";
import { categoryName } from "@/lib/format";
import type { Plan, Portfolio } from "@/lib/types";

// The first three can have a range in the policy, so their tables are wider.
const DIMS: [string, string][] = [
  ["asset_class", "Asset class"], ["country", "Country"], ["currency", "Currency"], ["sector", "Sector"], ["market_cap", "Market cap"],
];

/** US purchases against one index fund, the share of chip stocks and the cost of deposits (ADR-0057). */
function PicksVsIndex({ picks }: { picks: Portfolio["picks"] }) {
  const { comparison: c, chips, deposits: d } = picks;
  if (c.purchases + c.left_out + d.deposits === 0) return null;
  return (
    <Panel title="My picks vs index" id="picks">
      <p>Your US purchases compared with the same money put in {c.index}, a fund of the whole US market, on the same days.</p>
      <div className="scroll"><table>
        <caption>US purchases you still hold, in US dollars{c.since ? `, since ${c.since}` : ""}</caption>
        <thead><tr><th scope="col">Where the money went</th><th scope="col" className="n">Paid</th><th scope="col" className="n">Worth now</th><th scope="col" className="n">Return</th></tr></thead>
        <tbody>
          <tr><th scope="row">My picks</th><td><Num m={c.cost} /></td><td><Num m={c.value} /></td><td><Num m={c.picks_return} kind="pct" /></td></tr>
          <tr><th scope="row">All in {c.index}</th><td><Num m={c.cost} /></td><td><Num m={c.index_value} /></td><td><Num m={c.index_return} kind="pct" /></td></tr>
        </tbody>
      </table></div>
      <dl className="kv">
        <dt>My picks minus {c.index}, in percentage points</dt><dd><Num m={c.difference} kind="pct" /></dd>
        <dt>Purchases compared</dt><dd>{c.purchases}</dd>
        {c.left_out > 0 && <><dt>Purchases left out (no price for that day)</dt><dd>{c.left_out}</dd></>}
      </dl>
      <p>Only purchases in your ledger that you still hold are counted. Sold shares, dividends and rupee changes are not. The amount paid includes your trading fees. A short period says little about skill, and past results do not predict future ones.</p>

      <h3>Chip stocks</h3>
      <dl className="kv">
        <dt>Share of your US holdings</dt><dd><Num m={chips.share} kind="pct" /></dd>
        <dt>Return of chip stocks, in US dollars</dt><dd><Num m={chips.group_return} kind="pct" /></dd>
        <dt>Return of everything else, in US dollars</dt><dd><Num m={chips.rest_return} kind="pct" /></dd>
      </dl>
      <p>{chips.names.length > 0 ? `Counted: ${chips.names.join(", ")}.` : "You hold none."} Chip stocks inside funds are not counted.</p>

      <h3>Cost of sending money</h3>
      <dl className="kv">
        <dt>Deposits</dt><dd>{d.deposits}</dd>
        <dt>Rupees sent</dt><dd><Num m={d.sent_inr} kind="inr" /></dd>
        <dt>GST</dt><dd><Num m={d.tax_inr} kind="inr" /></dd>
        <dt>GST as a share of the rupees sent</dt><dd><Num m={d.tax_share} kind="pct" /></dd>
        <dt>Paid above the FBIL reference rate</dt><dd><Num m={d.margin_inr} kind="inr" /></dd>
        <dt>That margin as a share of the rupees converted</dt><dd><Num m={d.margin_share} kind="pct" /></dd>
        {d.unrated > 0 && <><dt>Conversions left out (no reference rate)</dt><dd>{d.unrated}</dd></>}
      </dl>
    </Panel>
  );
}

const SECTIONS: [string, string][] = [
  ["holdings", "Holdings"], ["returns", "Returns"], ["picks", "My picks vs index"], ["allocation", "Allocation"], ["costs", "Income and costs"],
  ["fx", "Currency effect"], ["drawdown", "Volatility and drawdown"], ["look-through", "Look-through"],
];

export function PortfolioView({ p, plan }: { p: Portfolio; plan?: Loaded<Plan> }) {
  const picks = p.picks.comparison.purchases + p.picks.comparison.left_out + p.picks.deposits.deposits > 0;
  const panel = ([key, label]: [string, string]) => (
    <Panel title={label} key={key}>
      <Allocation dimension={key} label={label} slices={p.allocation[key] ?? []} plan={plan} showValue />
    </Panel>
  );
  return (
    <>
      <h1>Portfolio</h1>
      <p>{p.dataset} dataset as of {p.as_of}. {p.fx_rate_type ? `Values in INR at the ${p.fx_rate_type} rate.` : "Values in INR. No FX rate used."}</p>
      <dl className="figures">
        <div className="lead"><dt>Market value</dt><dd><Num m={p.totals.value_inr} kind="inr" /></dd></div>
        <div><dt>Cost of what you hold</dt><dd><Num m={p.totals.cost_inr} kind="inr" /></dd></div>
        <div><dt>Unrealised gain</dt><dd><Num m={p.totals.unrealised_inr} kind="inr" /></dd><dd><Num m={p.totals.unrealised_pct} kind="pct" /></dd></div>
        <div><dt>Invested over time</dt><dd><Num m={p.invested_inr} kind="inr" /></dd></div>
      </dl>
      {p.totals.unvalued.length > 0 && <p className="banner">Not valued (no usable price): {p.totals.unvalued.join(", ")}</p>}
      <nav aria-label="On this page" className="on-page">
        <ul>{SECTIONS.filter(([id]) => id !== "picks" || picks).map(([id, label]) => <li key={id}><a href={`#${id}`}>{label}</a></li>)}</ul>
      </nav>

      <Panel title="Holdings" id="holdings"><Holdings items={p.holdings} /></Panel>

      <Panel title="Returns" id="returns">
        <div className="scroll"><table>
          <caption>Returns, each with the measure used and why</caption>
          <thead><tr><th scope="col">Measure</th><th scope="col" className="n">Result</th><th scope="col">Why this measure</th></tr></thead>
          <tbody>{p.returns.map((r) => (
            <tr key={r.measure}><th scope="row">{r.measure}</th><td><Num m={r.result} kind="pct" /></td><td>{r.why}</td></tr>))}
          </tbody>
        </table></div>
        <Notes of={p.returns.map((r) => r.result)} />
      </Panel>

      <PicksVsIndex picks={p.picks} />

      <div id="allocation">
        <RangeNote plan={plan} />
        {DIMS.slice(0, 3).map(panel)}
        <div className="desk">
          {DIMS.slice(3).map(panel)}
          <Panel title="Concentration">
            <dl className="kv">
              <dt>Top {p.concentration.top_n} weight</dt><dd><Num m={p.concentration.top_n_weight} kind="pct" /></dd>
              <dt>HHI (1 means one holding)</dt><dd><Num m={p.concentration.hhi} dp={4} /></dd>
            </dl>
          </Panel>
        </div>
      </div>

      <Panel title="Realised, income and costs" id="costs">
        <dl className="kv">
          <dt>Realised proceeds</dt><dd><Num m={p.realised.proceeds_inr} kind="inr" /></dd>
          <dt>Realised gain (before tax)</dt><dd><Num m={p.realised.gain_inr} kind="inr" /></dd>
          {Object.entries(p.income).map(([k, m]) => (<div key={k} className="row"><dt>{categoryName(k.replace(/_inr$/, ""))}</dt><dd><Num m={m} kind="inr" /></dd></div>))}
        </dl>
      </Panel>

      <Panel title="Currency effect" id="fx">
        <p>INR return = local return + FX effect + interaction.</p>
        <div className="scroll"><table>
          <caption>FX attribution</caption>
          <thead><tr><th scope="col">Holding</th><th scope="col" className="n">Local</th><th scope="col" className="n">FX</th><th scope="col" className="n">Interaction</th><th scope="col" className="n">INR return</th></tr></thead>
          <tbody>{p.fx_attribution.map((f) => (
            <tr key={f.asset}><th scope="row">{f.asset}</th>
              <td><Num m={f.attribution.local_return} kind="pct" /></td><td><Num m={f.attribution.fx_return} kind="pct" /></td>
              <td><Num m={f.attribution.interaction} kind="pct" /></td><td><Num m={f.attribution.inr_return} kind="pct" /></td></tr>))}
          </tbody>
        </table></div>
        <Notes of={p.fx_attribution.flatMap((f) => [f.attribution.local_return, f.attribution.fx_return, f.attribution.interaction, f.attribution.inr_return])} />
      </Panel>

      <Panel title="Volatility and drawdown" id="drawdown">
        <div className="scroll"><table>
          <caption>Volatility and drawdown (trailing year)</caption>
          <thead><tr><th scope="col">Holding</th><th scope="col" className="n">Volatility</th><th scope="col" className="n">Max drawdown</th><th scope="col" className="n">Current drawdown</th></tr></thead>
          <tbody>{p.stats.map((s) => (
            <tr key={s.asset.id}><th scope="row">{s.asset.name}</th><td><Num m={s.volatility} kind="pct" /></td>
              <td><Num m={s.drawdown.depth} kind="pct" /></td><td><Num m={s.drawdown.current_depth} kind="pct" /></td></tr>))}
          </tbody>
        </table></div>
        <Notes of={p.stats.flatMap((s) => [s.volatility, s.drawdown.depth, s.drawdown.current_depth])} />
      </Panel>

      <Panel title="Look-through exposure" id="look-through">
        {Object.keys(p.look_through.exposure).length === 0 ? <p>No look-through data.</p> : (
          <dl className="kv">{Object.entries(p.look_through.exposure).map(([k, m]) => (<div key={k} className="row"><dt>{k}</dt><dd><Num m={m} kind="pct" /></dd></div>))}</dl>)}
        {p.look_through.without_data.length > 0 && <p>No holdings data for: {p.look_through.without_data.join(", ")}</p>}
      </Panel>
    </>
  );
}
