// Contract tests: each page renders exactly the values the API returned (fixtures are generated from the live
// API by tests/test_phase6_contract.py), every number carries its status and as-of, and the pages are accessible.
import { render } from "@testing-library/react";
import { axe } from "vitest-axe";
import { describe, expect, it } from "vitest";
import type { ReactElement } from "react";
import type { Decisions, EvidenceSet, Health, ImportDetail, Imports, Jobs, M, Plan, Portfolio, Research, Review, Risk, Spending, Transactions } from "@/lib/types";
import { OverviewView } from "@/views/Overview";
import { PortfolioView } from "@/views/Portfolio";
import { ImportReviewView } from "@/views/ImportReview";
import { TransactionsView } from "@/views/Transactions";
import { DataQualityView } from "@/views/DataQuality";
import { RiskView } from "@/views/Risk";
import { ReportView } from "@/views/Report";
import { DecisionsView } from "@/views/Decisions";
import { PlanView } from "@/views/Plan";
import { ResearchView } from "@/views/Research";
import { SpendingView } from "@/views/Spending";
import stored from "@fixtures/review-stored.json";
import evidence from "@fixtures/evidence.json";
import decisions from "@fixtures/decisions.json";
import plan from "@fixtures/plan.json";
import research from "@fixtures/research.json";
import jobs from "@fixtures/jobs.json";
import spending from "@fixtures/spending.json";
import portfolio from "@fixtures/portfolio.json";
import risk from "@fixtures/risk.json";
import review from "@fixtures/review.json";
import transactions from "@fixtures/transactions.json";
import imports from "@fixtures/imports.json";
import importDetail from "@fixtures/import-detail.json";
import health from "@fixtures/sources-health.json";

const P = portfolio as unknown as Portfolio;
const R = risk as unknown as Risk;
const V = review as unknown as Review;
const T = transactions as unknown as Transactions;
const I = imports as unknown as Imports;
const ID = importDetail as unknown as ImportDetail;
const H = health as unknown as Health;
const S = stored as unknown as Review;
const E = evidence as unknown as EvidenceSet;
const D = decisions as unknown as Decisions;
const PL = plan as unknown as Plan;
const RS = research as unknown as Research;
const J = jobs as unknown as Jobs;
const SP = spending as unknown as Spending;

const PLAN = { state: "ok" as const, data: PL };

const isM = (o: unknown): o is M =>
  typeof o === "object" && o !== null && "value" in o && "status" in o && "as_of" in o && "sources" in o;

/** Every Measured anywhere inside an API response. */
function measuredIn(o: unknown, out: M[] = []): M[] {
  if (isM(o)) out.push(o);
  else if (Array.isArray(o)) o.forEach((x) => measuredIn(x, out));
  else if (typeof o === "object" && o !== null) Object.values(o).forEach((x) => measuredIn(x, out));
  return out;
}

const everything = () => measuredIn([P, R, T, S, E, D, PL, RS, ID, SP]);
const cited = S.recommendation.lines.flatMap((l) => l.evidence_ids);

// The Measured values each page promises to show (everything else in the response is deliberately not on the page).
const xirr = P.returns.find((r) => r.measure === "XIRR")!.result;
const required: Record<string, M[]> = {
  Overview: [P.totals.value_inr, P.totals.cost_inr, P.totals.unrealised_inr, P.totals.unrealised_pct, xirr, ...P.allocation.asset_class.map((s) => s.weight)],
  Portfolio: [
    ...P.holdings.flatMap((h) => [h.units, h.price, h.value_inr, h.cost_inr, h.unrealised_inr, h.unrealised_pct]),
    ...P.returns.map((r) => r.result),
    ...Object.values(P.allocation).flatMap((d) => d.flatMap((s) => [s.value_inr, s.weight])),
    P.concentration.hhi, P.concentration.top_n_weight, P.realised.gain_inr, P.invested_inr, ...Object.values(P.income),
    ...P.fx_attribution.flatMap((f) => [f.attribution.local_return, f.attribution.fx_return, f.attribution.interaction, f.attribution.inr_return]),
    ...P.stats.flatMap((s) => [s.volatility, s.drawdown.depth, s.drawdown.current_depth]),
    ...Object.values(P.look_through.exposure),
  ],
  "Transactions and Imports": T.items.flatMap((x) => [x.quantity, x.price, x.fees, x.net_cash_inr]),
  "Import Review": measuredIn(ID),
  "Risk Monitor": [...R.signals.map((s) => s.value), ...R.scenarios.flatMap((s) => [s.total_inr, s.total_pct])],
  "Data Quality and Sources": [],
  "Monthly Report": [],
  "Stored Monthly Report": [
    ...S.decisions.flatMap((d) => (d.modified_inr ? [d.modified_inr] : [])),
    ...cited.flatMap((id) => E.items[id].facts.map((f) => f.value)),
  ],
  Decisions: D.items.flatMap((d) => [d.recommended_inr, d.modified_inr].filter((m): m is M => m !== null)),
  Plan: measuredIn(PL),
  Research: measuredIn(RS),
  Spending: measuredIn(SP),
};

const pages: [string, () => ReactElement][] = [
  ["Overview", () => <OverviewView portfolio={P} risk={R} review={V} health={H} plan={PLAN} />],
  ["Portfolio", () => <PortfolioView p={P} plan={PLAN} />],
  ["Transactions and Imports", () => <TransactionsView t={T} imports={I} />],
  ["Import Review", () => <ImportReviewView d={ID} />],
  ["Data Quality and Sources", () => <DataQualityView health={H} jobs={J} />],
  ["Risk Monitor", () => <RiskView r={R} />],
  ["Monthly Report", () => <ReportView review={V} />],
  ["Stored Monthly Report", () => <ReportView review={S} evidence={E} />],
  ["Decisions", () => <DecisionsView d={D} />],
  ["Plan", () => <PlanView p={PL} />],
  ["Research", () => <ResearchView r={RS} />],
  ["Spending", () => <SpendingView s={SP} />],
];

describe.each(pages)("%s", (name, view) => {
  it("shows no number that the API did not send", () => {
    const { container } = render(view());
    const known = new Set(everything().map((m) => m.value));
    const bare = new Set<string>(); // recommendation numbers are bare strings
    V.recommendation.lines.forEach((l) => bare.add(l.amount_inr));
    V.recommendation.scenarios.forEach((s) => (bare.add(s.total_inr), bare.add(s.total_pct)));
    Object.values(V.recommendation.envelope).forEach((v) => typeof v === "string" && bare.add(v));
    bare.add(V.recommendation.budget_inr);
    for (const el of container.querySelectorAll<HTMLElement>("[data-measured]")) {
      const v = el.dataset.value ?? "";
      expect(v === "" || known.has(v) || bare.has(v), `unexpected value ${v}`).toBe(true);
    }
  });

  it("puts status and as-of next to every number, and they match the API", () => {
    const { container } = render(view());
    const byValue = new Map<string, M[]>();
    everything().forEach((m) => m.value !== null && byValue.set(m.value, [...(byValue.get(m.value) ?? []), m]));
    for (const el of container.querySelectorAll<HTMLElement>("[data-measured]")) {
      const badge = el.querySelector("[data-status]");
      const time = el.querySelector("time");
      expect(time, "as-of missing").not.toBeNull();
      if (el.dataset.status === "n/a") continue;
      expect(time?.textContent).toMatch(/^as of \d{4}-\d{2}-\d{2}$/);
      if (el.dataset.status !== "n/a" && el.dataset.bare === undefined) {
        expect(badge?.textContent?.length, "status missing").toBeGreaterThan(0);
        const candidates = byValue.get(el.dataset.value ?? "");
        if (candidates) {
          expect(candidates.some((m) => m.status === el.dataset.status && m.as_of === time?.getAttribute("datetime"))).toBe(true);
        }
      }
    }
  });

  it("renders every Measured of its source data exactly", () => {
    const { container } = render(view());
    const shown = [...container.querySelectorAll<HTMLElement>("[data-measured]")].map((e) => `${e.dataset.value}|${e.dataset.status}`);
    const wanted = required[name].filter((m) => m.value !== null);
    if (name === "Data Quality and Sources" || name === "Monthly Report") return; // bare numbers only; covered below
    expect(wanted.length).toBeGreaterThan(0);
    for (const m of wanted) expect(shown, `${m.value} not rendered`).toContain(`${m.value}|${m.status}`);
  });

  it("has no accessibility violations", async () => {
    const { container } = render(<main>{view()}</main>);
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("page content matches the API", () => {
  it("overview", () => {
    const { getByTestId, container } = render(<OverviewView portfolio={P} risk={R} review={V} health={H} />);
    expect(getByTestId("risk-level").dataset.code).toBe(R.level.level);
    expect(getByTestId("risk-level").textContent).toBe("High risk");
    expect(container.querySelector(`[data-value="${P.totals.value_inr.value}"]`)).not.toBeNull();
  });
  it("says so when no FX rate was used, instead of leaving the name blank", () => {
    const inr = { ...P, fx_rate_type: null };
    const overview = render(<OverviewView portfolio={inr} risk={R} review={V} health={H} />).container.textContent;
    expect(overview).toContain("FX rate type: none used.");
    expect(render(<PortfolioView p={inr} />).container.textContent).toContain("No FX rate used.");
  });
  it("portfolio has one row per holding, valued as the API says", () => {
    const { container } = render(<PortfolioView p={P} />);
    const rows = container.querySelector("table")!.querySelectorAll("tbody tr");
    expect(rows.length).toBe(P.holdings.length);
    P.holdings.forEach((h) => { // sorted by value on the page, so each row is found by its name
      const row = [...rows].find((r) => r.querySelector("th")?.textContent === h.position.asset.name)!;
      expect(row.querySelector(`[data-value="${h.value_inr.value}"]`)).not.toBeNull();
    });
  });
  it("compares US purchases with the index fund, says what is left out, and hides when there is nothing", () => {
    const m = (value: string): M => ({ value, status: "ok", as_of: "2026-12-29T00:00:00+00:00", sources: ["t"], notes: [] });
    const picks: Portfolio["picks"] = {
      comparison: { index: "VTI", purchases: 3, left_out: 2, since: "2026-05-04", cost: m("60"), value: m("50"), index_value: m("100"), picks_return: m("-0.1667"), index_return: m("0.6667"), difference: m("-0.8334") },
      chips: { names: ["Demo Chips"], share: m("0.49"), group_return: m("-0.24"), rest_return: m("-0.12") },
      deposits: { deposits: 2, unrated: 1, sent_inr: m("3090"), tax_inr: m("90"), tax_share: m("0.0291"), margin_inr: m("50"), margin_share: m("0.05") },
    };
    const text = render(<PortfolioView p={{ ...P, picks }} />).container.textContent;
    for (const part of ["My picks vs index", "All in VTI", "-16.67%", "66.67%", "Purchases left out (no price for that day)2", "Counted: Demo Chips.", "₹90.00", "Conversions left out (no reference rate)1"])
      expect(text).toContain(part);
    const none = { ...picks, comparison: { ...picks.comparison, purchases: 0, left_out: 0 }, deposits: { ...picks.deposits, deposits: 0 } };
    expect(render(<PortfolioView p={{ ...P, picks: none }} />).container.textContent).not.toContain("My picks vs index");
  });
  it("shows the model's explanation as checked but not trusted, and warns when the review has moved on", () => {
    const x = { text: "The budget is Rs 10,000.00 [E:rec].", note: "", model: "m", written_at: "2027-01-01T04:00:00+00:00", current: true };
    const now = render(<ReportView review={{ ...V, explanation: x }} />).container.textContent;
    expect(now).toContain("Rs 10,000.00 [rec]");
    expect(now).toContain("the meaning was not");
    expect(now).not.toContain("has changed since");
    const old = render(<ReportView review={{ ...V, explanation: { ...x, current: false } }} />).container.textContent;
    expect(old).toContain("The review has changed since this was written");
    const none = render(<ReportView review={{ ...V, explanation: { ...x, text: "", note: "the local model did not answer" } }} />).container.textContent;
    expect(none).toContain("No explanation this month: the local model did not answer");
  });

  it("the report lists what holds back new money, with the page or command that fixes each", () => {
    const blockers = [{ what: "emergency fund not entered", fix: "arthashreni context set emergency_fund_inr AMOUNT", page: "/plan" }, { what: "fees not entered", fix: "edit the file", page: null }];
    const { container } = render(<ReportView review={{ ...V, blockers }} />);
    const [linked, plain] = container.querySelectorAll('[role="note"] li');
    expect(linked.querySelector("a")?.getAttribute("href")).toBe("/plan");
    expect(plain.textContent).toBe("fees not entered: edit the file");
    expect(render(<ReportView review={{ ...V, blockers: [] }} />).container.textContent).not.toContain("hold back new money");
  });
  it("transactions list every returned row and import batch", () => {
    const { container } = render(<TransactionsView t={T} imports={I} />);
    const tables = container.querySelectorAll("table");
    expect(tables[0].querySelectorAll("tbody tr").length).toBe(T.items.length);
    expect(tables[1].querySelectorAll("tbody tr").length).toBe(I.items.length);
  });
  it("data quality shows blocking state and every source", () => {
    const { container } = render(<DataQualityView health={H} jobs={J} />);
    expect(container.querySelectorAll("table tbody tr").length).toBe(H.sources.length);
    expect(container.textContent).toContain(H.blocks_monthly_review ? "blocked" : "Nothing blocks");
  });
  it("stale data is labelled stale, not shown as ok", () => {
    const stale = measuredIn(P).find((m) => m.status === "stale");
    expect(stale).toBeDefined();
    const { container } = render(<PortfolioView p={P} />);
    expect(container.querySelector('[data-measured] > [data-status="stale"]')?.textContent).toBe("Stale");
  });
  it("risk monitor shows the level and labels scenarios as not predictions", () => {
    const { getByTestId, container } = render(<RiskView r={R} />);
    expect(getByTestId("risk-level").textContent).toBe(R.level.level);
    expect(container.textContent).toContain("scenarios, not predictions");
    expect(container.querySelectorAll("table")[1].querySelectorAll("tbody tr").length).toBe(R.scenarios.length);
  });
  it("risk monitor lists falls of small holdings apart from what drives the level", () => {
    const small = ["holding_drawdown:Demo Small"];
    expect(render(<RiskView r={{ ...R, level: { ...R.level, small } }} />).container.textContent).toContain("Falls in small holdingsEach");
    expect(render(<RiskView r={{ ...R, level: { ...R.level, small: [] } }} />).container.textContent).not.toContain("Falls in small holdings");
  });
  it("report shows every recommendation number exactly as sent", () => {
    const { container } = render(<ReportView review={V} />);
    const shown = new Set([...container.querySelectorAll<HTMLElement>("[data-value]")].map((e) => e.dataset.value));
    const rec = V.recommendation;
    [...rec.lines.map((l) => l.amount_inr), ...Object.entries(rec.envelope).filter(([k]) => k.endsWith("_inr")).map(([, v]) => v),
     ...rec.scenarios.flatMap((s) => [s.total_inr, s.total_pct])].forEach((v) => expect(shown.has(v as string), String(v)).toBe(true));
  });
  it("report always says approval is needed and shows every line", () => {
    const { getByTestId, container } = render(<ReportView review={V} />);
    expect(getByTestId("overall-action").textContent).toBe(V.recommendation.overall_action);
    expect(container.textContent).toContain("Human approval required");
    expect(container.querySelectorAll("article").length).toBe(V.recommendation.lines.length);
  });
  it("a month that is not stored offers to store it and takes no decision", () => {
    const { queryByRole, container } = render(<ReportView review={V} />);
    expect(queryByRole("button", { name: "Store this month for decision" })).not.toBeNull();
    expect(container.querySelectorAll("form").length).toBe(0);
  });
  it("a stored month shows each line's decisions and asks only about lines without a final one", () => {
    const { queryByRole, container } = render(<ReportView review={S} evidence={E} />);
    expect(queryByRole("button", { name: "Store this month for decision" })).toBeNull();
    const articles = [...container.querySelectorAll("article")];
    expect(articles.length).toBe(S.line_ids.length);
    const final = new Set(S.decisions.filter((d) => d.decision === "APPROVE" || d.decision === "MODIFY").map((d) => d.line_id));
    S.line_ids.forEach((id, i) => {
      expect(articles[i].querySelector("form") === null).toBe(final.has(id));
      S.decisions.filter((d) => d.line_id === id).forEach((d) => expect(articles[i].textContent).toContain(d.reason));
    });
    expect(articles[0].querySelector("details")?.textContent).toContain(E.items[cited[0]].title);
  });
  it("decision history, plan, research and jobs list what the API sent", () => {
    const rows = (el: HTMLElement) => el.querySelectorAll("tbody tr").length;
    expect(rows(render(<DecisionsView d={D} />).container)).toBe(D.items.length);
    expect(rows(render(<PlanView p={PL} />).container)).toBe(PL.sips.length + PL.reserves.length + PL.ips!.facts.length + PL.context.length);
    const research_ = render(<ResearchView r={RS} />).container;
    expect(rows(research_)).toBe(RS.ipos.length);
    RS.news.forEach((n) => expect(research_.querySelector(`a[href="${n.url}"]`)?.textContent).toBe(n.title));
    expect(render(<DataQualityView health={H} jobs={J} />).container.textContent).toContain(J.items[0].note);
  });
});
