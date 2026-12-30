// Bars, policy ranges, sorting and plain words on the Overview and Portfolio pages (ADR-0059).
import { fireEvent, render, screen, within } from "@testing-library/react";
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { BandBar, SignedBar, width } from "@/components/Bars";
import { Holdings, sorted } from "@/components/Holdings";
import { Notes } from "@/components/Notes";
import { bandsOf } from "@/lib/bands";
import { compareDecimal, fmtMonth, words } from "@/lib/format";
import type { Health, Holding, M, Plan, Portfolio, Review, Risk } from "@/lib/types";
import { OverviewView } from "@/views/Overview";
import { PortfolioView } from "@/views/Portfolio";
import health from "@fixtures/sources-health.json";
import plan from "@fixtures/plan.json";
import portfolio from "@fixtures/portfolio.json";
import review from "@fixtures/review.json";
import risk from "@fixtures/risk.json";

const P = portfolio as unknown as Portfolio;
const PL = plan as unknown as Plan;
const R = risk as unknown as Risk;
const V = review as unknown as Review;
const H = health as unknown as Health;
const m = (value: string | null, status: M["status"] = "ok", notes: string[] = []): M => ({ value, status, as_of: "2026-12-29T00:00:00+00:00", sources: ["t"], notes });
const overview = (over: Partial<Parameters<typeof OverviewView>[0]> = {}) =>
  render(<OverviewView portfolio={P} risk={R} review={V} health={H} plan={{ state: "ok", data: PL }} {...over} />).container;

describe("bars", () => {
  it("keeps widths between 0 and 100 and draws nothing without a value", () => {
    expect([width("0"), width("0.25"), width("1"), width("1.7"), width("-0.5"), width("0E-16")]).toEqual([0, 25, 100, 100, 50, 0]);
    expect([width(null), width(undefined), width("abc"), width("0", "0")]).toEqual([null, null, null, null]);
  });
  it("says No data for a missing value instead of an empty bar", () => {
    expect(render(<BandBar m={m(null, "missing")} />).container.textContent).toBe("No data");
    expect(render(<SignedBar m={m(null, "missing")} max="5" />).container.textContent).toBe("No data");
  });
  it("draws the range, marks a doubtful value, and puts a loss on the other side", () => {
    const { container } = render(<BandBar m={m("0.3", "stale")} low={m("0.2")} high={m("0.5")} />);
    expect(container.querySelector<HTMLElement>("[data-band]")?.style.cssText).toContain("left: 20%; width: 30%");
    expect(container.querySelector("[data-doubtful='true']")).not.toBeNull();
    const loss = render(<SignedBar m={m("-50")} max="100" />).container.querySelector<HTMLElement>("[data-loss='true']");
    expect(loss?.style.width).toBe("25%"); // half of the half to the left of the middle
  });
  it("turns a figure into a number in Bars.tsx only", () => {
    const src = (d: string): string[] => readdirSync(d, { withFileTypes: true }).flatMap((f) => (f.isDirectory() ? src(`${d}/${f.name}`) : /\.tsx?$/.test(f.name) ? [`${d}/${f.name}`] : []));
    const users = src("src").filter((f) => /parseFloat|Number\([^)]*(value|weight|amount)/.test(readFileSync(f, "utf8")));
    expect(users).toEqual(["src/components/Bars.tsx"]);
  });
});

describe("policy ranges", () => {
  it("are found for every asset class, country and currency the policy names", () => {
    for (const dim of ["asset_class", "country", "currency"]) {
      const prefix = `${dim.replace("_", " ")} `;
      const named = new Set(PL.ips!.facts.filter((f) => f.label.startsWith(prefix)).map((f) => f.label.slice(prefix.length).replace(/ (low|high)$/, "")));
      const bands = bandsOf(PL, dim);
      expect(named.size).toBeGreaterThan(0);
      expect(new Set(Object.keys(bands))).toEqual(named);
      for (const b of Object.values(bands)) expect(b.low && b.high).toBeTruthy();
    }
    expect(P.allocation.asset_class.filter((s) => bandsOf(PL, "asset_class")[s.key]).length).toBe(P.allocation.asset_class.length);
  });
  it("show what the risk engine says is outside, and classes that are not held", () => {
    const c = overview();
    const funds = c.querySelector('[data-key="MF"]')!;
    expect(funds.querySelector("th")?.textContent).toBe("Mutual funds");
    expect(funds.textContent).toContain("19.09%");
    expect(c.querySelector('[data-key="EQUITY_US"]')?.textContent).toContain("Inside");
    expect(c.querySelector('[data-key="GOLD_ETF"]')?.textContent).toContain("None held");
  });
  it("say why they are absent, and leave the weights in place", () => {
    const failed = overview({ plan: { state: "error", message: "/plan: 500" } });
    expect(within(failed).getByRole("alert").textContent).toContain("could not be loaded: /plan: 500");
    expect(failed.querySelector("[data-band]")).toBeNull();
    expect(failed.querySelector(`[data-value="${P.allocation.asset_class[0].weight.value}"]`)).not.toBeNull();
    expect(overview({ plan: { state: "ok", data: { ...PL, ips: null } } }).textContent).toContain("No approved policy");
  });
});

describe("this month", () => {
  it("names the month and the action in words, and links each thing that holds back money", () => {
    const c = overview();
    expect(within(c).getByRole("heading", { name: "November 2026: accumulate" })).toBeDefined();
    expect(c.textContent).toContain("Needs your approval.");
    expect(within(c).getByRole("link", { name: "fix it" }).getAttribute("href")).toBe("/data-quality");
  });
  it("says so when the review is blocked", () => {
    expect(within(overview({ health: { ...H, blocks_monthly_review: true } })).getByRole("alert").textContent).toContain("The monthly review is blocked");
  });
});

describe("holdings", () => {
  const h = (id: number, name: string, value: string | null, pct = "0"): Holding => ({
    position: { asset: { id, name, asset_class: "MF", country: "IN", currency: "INR", theme: null, fund_category: null }, units: "1" },
    units: m("1"), price: m("1"), value_inr: m(value, value === null ? "missing" : "ok"), cost_inr: m("1"), unrealised_inr: m("0"), unrealised_pct: m(pct),
  });
  const items = [h(1, "B", "9.5", "-0.1"), h(2, "A", null, "0.2"), h(3, "C", "10", "0.1")];
  const names = (x: Holding[]) => x.map((i) => i.position.asset.name).join("");
  it("sorts by exact value, with a holding without a value last both ways", () => {
    expect(names(sorted(items, "value", false))).toBe("CBA");
    expect(names(sorted(items, "value", true))).toBe("BCA");
    expect(names(sorted(items, "return", true))).toBe("BCA");
    expect(names(sorted(items, "name", true))).toBe("ABC");
    expect(compareDecimal("12345678901234567890.1", "12345678901234567890.2")).toBe(-1);
    expect(compareDecimal("-2", "-1.5")).toBe(-1);
    expect(compareDecimal("0E-16", "0")).toBe(0);
  });
  it("starts with the largest value, turns round on a second press, and tells assistive technology", () => {
    const { container } = render(<Holdings items={items} />);
    const first = () => container.querySelector("tbody th")?.textContent;
    expect(first()).toBe("C");
    const value = screen.getByRole("button", { name: "Value" });
    expect(value.closest("th")?.getAttribute("aria-sort")).toBe("descending");
    fireEvent.click(value);
    expect(first()).toBe("B");
    fireEvent.click(screen.getByRole("button", { name: "Holding" }));
    expect(first()).toBe("A");
    expect(value.closest("th")?.hasAttribute("aria-sort")).toBe(false);
  });
});

it("lists each reason for a marked figure once, and nothing for figures that are OK", () => {
  const { container } = render(<Notes of={[m("1", "stale", ["old price"]), m("2", "stale", ["old price"]), m("3", "ok", ["fine"]), undefined]} />);
  expect([...container.querySelectorAll("li")].map((x) => x.textContent)).toEqual(["Stale old price"]);
  expect(render(<Notes of={[m("3", "ok", ["fine"])]} />).container.innerHTML).toBe("");
});

it("links every section of the Portfolio page that is on it", () => {
  const { container } = render(<PortfolioView p={P} />);
  const links = [...container.querySelectorAll('nav a[href^="#"]')];
  expect(links.length).toBeGreaterThan(5);
  for (const a of links) expect(container.querySelector(a.getAttribute("href")!), a.textContent!).not.toBeNull();
});

it("puts API codes in plain words and leaves other text alone", () => {
  expect(["HIGH_RISK", "hold_cash", "EQUITY_US", "top3_weight:portfolio", "band_breach:asset_class:MF", "INR", "Technology", "low"].map(words)).toEqual([
    "High risk", "Hold cash", "US stocks", "Weight of the three largest holdings", "Outside the policy range: Mutual funds", "INR", "Technology", "Low",
  ]);
  expect(fmtMonth("2026-11-01")).toBe("November 2026");
});
