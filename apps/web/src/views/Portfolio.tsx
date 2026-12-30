import { Num } from "@/components/M";
import type { Portfolio } from "@/lib/types";

const DIMS: [string, string][] = [
  ["asset_class", "Asset class"], ["country", "Country"], ["currency", "Currency"], ["sector", "Sector"], ["market_cap", "Market cap"],
];

/** US purchases against one index fund, the share of chip stocks and the cost of deposits (ADR-0057). */
function PicksVsIndex({ picks }: { picks: Portfolio["picks"] }) {
  const { comparison: c, chips, deposits: d } = picks;
  if (c.purchases + c.left_out + d.deposits === 0) return null;
  return (
    <>
      <h2>My picks vs index</h2>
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
    </>
  );
}

export function PortfolioView({ p }: { p: Portfolio }) {
  return (
    <>
      <h1>Portfolio</h1>
      <p>{p.dataset} dataset as of {p.as_of}. {p.fx_rate_type ? `Values in INR at the ${p.fx_rate_type} rate.` : "Values in INR. No FX rate used."}</p>
      <h2>Holdings</h2>
      <div className="scroll"><table>
        <caption>Holdings</caption>
        <thead><tr><th scope="col">Holding</th><th scope="col" className="n">Units</th><th scope="col" className="n">Price</th><th scope="col" className="n">Value</th><th scope="col" className="n">Cost</th><th scope="col" className="n">Unrealised</th><th scope="col" className="n">Return</th></tr></thead>
        <tbody>{p.holdings.map((h) => (
          <tr key={h.position.asset.id}>
            <th scope="row">{h.position.asset.name}</th>
            <td><Num m={h.units} dp={3} /></td><td><Num m={h.price} dp={4} /></td>
            <td><Num m={h.value_inr} kind="inr" /></td><td><Num m={h.cost_inr} kind="inr" /></td>
            <td><Num m={h.unrealised_inr} kind="inr" /></td><td><Num m={h.unrealised_pct} kind="pct" /></td>
          </tr>))}
        </tbody>
      </table></div>
      <p>Total: <Num m={p.totals.value_inr} kind="inr" /> (invested <Num m={p.invested_inr} kind="inr" />)</p>
      {p.totals.unvalued.length > 0 && <p className="banner">Not valued (no usable price): {p.totals.unvalued.join(", ")}</p>}

      <h2>Returns</h2>
      <div className="scroll"><table>
        <caption>Returns, each with the measure used and why</caption>
        <thead><tr><th scope="col">Measure</th><th scope="col" className="n">Result</th><th scope="col">Why this measure</th></tr></thead>
        <tbody>{p.returns.map((r) => (
          <tr key={r.measure}><th scope="row">{r.measure}</th><td><Num m={r.result} kind="pct" /></td><td>{r.why}</td></tr>))}
        </tbody>
      </table></div>

      <PicksVsIndex picks={p.picks} />

      <h2>Allocation</h2>
      {DIMS.map(([key, label]) => (
        <div className="scroll" key={key}><table>
          <caption>By {label.toLowerCase()}</caption>
          <thead><tr><th scope="col">{label}</th><th scope="col" className="n">Value</th><th scope="col" className="n">Weight</th></tr></thead>
          <tbody>{(p.allocation[key] ?? []).map((s) => (
            <tr key={s.key}><th scope="row">{s.key}</th><td><Num m={s.value_inr} kind="inr" /></td><td><Num m={s.weight} kind="pct" /></td></tr>))}
          </tbody>
        </table></div>))}

      <h2>Concentration</h2>
      <dl className="kv">
        <dt>Top {p.concentration.top_n} weight</dt><dd><Num m={p.concentration.top_n_weight} kind="pct" /></dd>
        <dt>HHI</dt><dd><Num m={p.concentration.hhi} dp={4} /></dd>
      </dl>

      <h2>Realised, income and costs</h2>
      <dl className="kv">
        <dt>Realised proceeds</dt><dd><Num m={p.realised.proceeds_inr} kind="inr" /></dd>
        <dt>Realised gain (before tax)</dt><dd><Num m={p.realised.gain_inr} kind="inr" /></dd>
        {Object.entries(p.income).map(([k, m]) => (<><dt key={`${k}-t`}>{k.replace(/_inr$/, "").replace(/_/g, " ")}</dt><dd key={`${k}-d`}><Num m={m} kind="inr" /></dd></>))}
      </dl>

      <h2>FX attribution</h2>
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

      <h2>Volatility and drawdown</h2>
      <div className="scroll"><table>
        <caption>Volatility and drawdown (trailing year)</caption>
        <thead><tr><th scope="col">Holding</th><th scope="col" className="n">Volatility</th><th scope="col" className="n">Max drawdown</th><th scope="col" className="n">Current drawdown</th></tr></thead>
        <tbody>{p.stats.map((s) => (
          <tr key={s.asset.id}><th scope="row">{s.asset.name}</th><td><Num m={s.volatility} kind="pct" /></td>
            <td><Num m={s.drawdown.depth} kind="pct" /></td><td><Num m={s.drawdown.current_depth} kind="pct" /></td></tr>))}
        </tbody>
      </table></div>

      <h2>Look-through exposure</h2>
      {Object.keys(p.look_through.exposure).length === 0 ? <p>No look-through data.</p> : (
        <ul>{Object.entries(p.look_through.exposure).map(([k, m]) => (<li key={k}>{k}: <Num m={m} kind="pct" /></li>))}</ul>)}
      {p.look_through.without_data.length > 0 && <p>No holdings data for: {p.look_through.without_data.join(", ")}</p>}
    </>
  );
}
