import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { DataFixes } from "@/components/DataFixes";
import { EmergencyFund } from "@/components/EmergencyFund";
import { PlanEdit } from "@/components/PlanEdit";
import type { Manage } from "@/lib/types";

const manage: Manage = {
  accounts: [{ id: 2, name: "Coin" }], assets: [{ id: 7, name: "Demo Fund" }], reserves: [{ id: 4, name: "Rainy day" }],
  sips: [{ id: 5, name: "Demo Fund", amount: "1000.00", day: 1 }],
  waiting: [{ id: 5, name: "Demo Fund", amount: "1000.00", due: "2026-12-01" }],
  differences: [{ id: 9, account: "Coin", asset: "Demo Fund", as_of: "2026-12-01", ledger_units: "10.000", statement_units: "11.000" }],
};
const amount = (value: string) => ({ value, status: "ok", as_of: "2026-12-29T00:00:00Z", sources: ["statement"], notes: [] });
const savings = {
  proposed: "29000.00", certainty: "KNOWN", balance: amount("29000.00"), fixed: ["10000.00"], already_saved: false, saved_later: null,
  months: [{ month: "2026-12", money_in: amount("20000.00"), fixed_out: amount("10000.00"), other_out: amount("0"), balance: amount("29000.00") }],
};
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
let sent: { url: string; body: unknown }[];

beforeEach(() => {
  sent = [];
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/auth/me") return reply({ csrf_token: "t0k" });
    sent.push({ url, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body });
    if (url.includes("from-statement")) return reply(savings);
    if (url.includes("ingest")) return reply([{ status: "OK", stored: 5, quarantined: 0, detail: "" }, { status: "FAILED", stored: 0, quarantined: 0, detail: "fbil_ref: down" }]);
    return reply({ id: 1 });
  }));
});
afterEach(() => vi.unstubAllGlobals());

const fill = (form: HTMLElement, values: Record<string, string>) => {
  for (const [label, value] of Object.entries(values)) fireEvent.change(within(form).getByLabelText(label), { target: { value } });
  fireEvent.submit(form);
};

describe("emergency fund", () => {
  it("reads the statement first and saves the balance only on a second click", async () => {
    const saved = vi.fn();
    const { container } = render(<EmergencyFund onSaved={saved} />);
    fireEvent.change(screen.getByLabelText(/^Statement/), { target: { files: [new File(["x"], "po.csv")] } });
    fireEvent.submit(container.querySelector("form")!);
    const button = await screen.findByRole("button", { name: "Save as my emergency fund" });
    expect(sent.map((s) => s.url)).toEqual(["/api/emergency-fund/from-statement?name=po.csv"]);
    expect((await axe(container)).violations).toEqual([]);
    fireEvent.click(button);
    await waitFor(() => expect(saved).toHaveBeenCalled());
    expect(sent[1]).toEqual({ url: "/api/policy/context", body: { emergency_fund_inr: { value: "29000.00", certainty: "KNOWN" } } });
  });
  it.each([
    [{ already_saved: true }, /already saved as your emergency fund/, true],
    [{ saved_later: "2026-12-29" }, /entered on 2026-12-29, after this statement ends/, false],
  ])("says when the figure is a repeat or older: %o", async (part, says, blocked) => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => reply(url === "/api/auth/me" ? { csrf_token: "t0k" } : { ...savings, ...part })));
    const { container } = render(<EmergencyFund onSaved={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/^Statement/), { target: { files: [new File(["x"], "po.csv")] } });
    fireEvent.submit(container.querySelector("form")!);
    await screen.findByText(says);
    expect((screen.getByRole("button", { name: "Save as my emergency fund" }) as HTMLButtonElement).disabled).toBe(blocked);
  });
});

describe("plan changes", () => {
  it("sends a SIP, an instalment and a reserve entry as entered, leaving empty fields out", async () => {
    const { container } = render(<PlanEdit m={manage} onSaved={vi.fn()} />);
    expect((await axe(container)).violations).toEqual([]);
    fill(screen.getByRole("form", { name: "Add a SIP" }), {
      "Fund or asset": "7", Account: "2", "Amount a month (INR)": "1000", "Day of the month": "1", "First instalment": "2026-12-01",
    });
    await screen.findByText("SIP added.");
    expect(sent[0]).toEqual({ url: "/api/sips", body: { asset_id: 7, account_id: 2, amount: "1000", day: 1, start: "2026-12-01" } });
    fill(screen.getByRole("form", { name: "Record an instalment" }), { Instalment: "5", "NAV date": "2026-12-01", Units: "10", NAV: "99.995" });
    await screen.findByText(/Instalment recorded/);
    expect(sent[1]).toEqual({ url: "/api/sips/5/confirm", body: { on: "2026-12-01", units: "10", nav: "99.995" } });
    fill(screen.getByRole("form", { name: "Money into a reserve" }), { Reserve: "4", "Amount (INR)": "7000", Date: "2026-12-02" });
    await screen.findByText("Entry recorded.");
    expect(sent[2]).toEqual({ url: "/api/reserves/4/entries", body: { kind: "TRANSFER_IN", amount: "7000", on: "2026-12-02" } });
  });
  it("writes nothing to the ledger when the question is answered no", () => {
    vi.stubGlobal("confirm", vi.fn(() => false));
    render(<PlanEdit m={manage} onSaved={vi.fn()} />);
    fill(screen.getByRole("form", { name: "Record an instalment" }), { Instalment: "5", "NAV date": "2026-12-01", Units: "10", NAV: "99" });
    expect(sent).toEqual([]);
  });
});

describe("data fixes", () => {
  it("resolves with a reason, and names a source that failed", async () => {
    const q = [{ id: 3, table_name: "prices", row_ref: "1", check_name: "unexplained_jump", source_id: "amfi_nav", detail: { reason: "jump" } }];
    const { container } = render(<DataFixes m={manage} quarantine={q} onSaved={vi.fn()} />);
    expect((await axe(container)).violations).toEqual([]);
    fill(screen.getByRole("form", { name: "Difference 9" }), { "Why it is right": "rounding" });
    await screen.findByText(/Difference accepted/);
    fill(screen.getByRole("form", { name: "Quarantined item 3" }), { "What to do": "CORRECTED", "Right value, if you correct it": "12.5", Why: "typo" });
    await screen.findByText("Item resolved.");
    expect(sent).toEqual([
      { url: "/api/reconciliations/9/accept", body: { reason: "rounding" } },
      { url: "/api/quarantine/3/resolve", body: { resolution: "CORRECTED", reason: "typo", value: "12.5" } },
    ]);
    fireEvent.click(screen.getByRole("button", { name: /Fetch prices/ }));
    await screen.findByText("Stored 5 new value(s), 0 held for review. Failed: fbil_ref: down");
  });
});
