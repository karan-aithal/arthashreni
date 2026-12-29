import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { PolicySetup } from "@/components/PolicySetup";
import { RealFigures } from "@/components/RealFigures";
import type { FromSpending, PolicyState } from "@/lib/types";

const state: PolicyState = { dataset: "DEMO", asset_classes: ["MF", "GOLD_ETF"], funds: [{ key: "ZZ1", name: "Demo Fund" }], context: {}, latest: null, from_spending: [] };
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
let sent: { url: string; body: unknown }[];

beforeEach(() => {
  sent = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/auth/me") return reply({ csrf_token: "t0k" });
    sent.push({ url, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body });
    if (url.includes("from-statement")) return reply({ months: 2, proposed: { essential_expenses_inr: "100.00" }, already_saved: ["take_home_income_inr"] });
    return reply({ saved: 1, version: 1 });
  }));
});
afterEach(() => vi.unstubAllGlobals());

const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("policy setup", () => {
  it("saves only what was entered, and marks a statement's figures as estimates", async () => {
    const { container } = render(<PolicySetup s={state} onSaved={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Fill from a bank statement/), { target: { files: [new File(["x"], "s.csv")] } });
    click("Fill from statement");
    await screen.findByText(/Filled 1 figure.* 1 figure\(s\) are already saved/);
    type(/Emergency fund saved/, "5000");
    click("Save figures");
    await waitFor(() => expect(sent.at(-1)!.url).toBe("/api/policy/context"));
    expect(sent.at(-1)!.body).toEqual({
      essential_expenses_inr: { value: "100.00", certainty: "ASSUMED" },
      emergency_fund_inr: { value: "5000", certainty: "KNOWN" },
    });
    expect((await axe(container)).violations).toEqual([]);
  });

  it("starts with empty bands and drafts only the filled ones, without approving", async () => {
    render(<PolicySetup s={state} onSaved={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Approve this draft" })).toBeNull();
    expect((screen.getByLabelText("MF low") as HTMLInputElement).value).toBe("");
    type("MF low", "0.5");
    type("MF high", "1");
    click("Save as draft");
    await screen.findByText(/Saved draft 1/);
    expect(sent.map((s) => s.url)).toEqual(["/api/policy/ips/draft"]);
    expect(sent[0].body).toMatchObject({ asset_class_bands: { MF: { low: "0.5", high: "1" } }, fund_bands: {}, max_holding: null });
  });

  it("approves the shown draft only after a note and a confirmation", async () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    render(<PolicySetup s={{ ...state, latest: { version: 3, status: "DRAFT", body: {} } }} onSaved={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Approve this draft" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    type("Why you approve it", "read it");
    fireEvent.click(button);
    expect(sent).toEqual([]);
    confirm.mockReturnValue(true);
    fireEvent.click(button);
    await screen.findByText("Version 3 approved.");
    expect(sent[0]).toEqual({ url: "/api/policy/ips/3/approve", body: { note: "read it" } });
  });
});

describe("figures from the statements", () => {
  const m = (value: string, status: "ok" | "estimated" = "ok") => ({ value, status, as_of: "2026-11-28T00:00:00+00:00", sources: ["statement"], notes: [] });
  const items: FromSpending[] = [
    { field: "take_home_income_inr", now: m("50000.00"), found: m("50000.00", "estimated"), months: 3, same: true, unplaced: null, fund_now: null, fund_then: null },
    { field: "essential_expenses_inr", now: null, found: m("29000.50"), months: 3, same: false, unplaced: m("20000.00"), fund_now: null, fund_then: m("174003.00") },
  ];

  it("changes the plan only after a confirmation, and only the chosen figure", async () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    const onSaved = vi.fn();
    const { container } = render(<main><RealFigures items={items} onSaved={onSaved} /></main>);
    expect(screen.getAllByRole("button")).toHaveLength(1); // the income is the same already
    expect(screen.getByText(/upper limit/)).toBeInTheDocument();
    click("Use Essential expenses a month from statements");
    expect(sent).toEqual([]);
    confirm.mockReturnValue(true);
    click("Use Essential expenses a month from statements");
    await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
    expect(sent).toEqual([{ url: "/api/policy/context", body: { essential_expenses_inr: { value: "29000.50", certainty: "ASSUMED" } } }]);
    expect((await axe(container)).violations).toEqual([]);
  });

  it("shows nothing without a complete month", () => {
    expect(render(<RealFigures items={[]} onSaved={vi.fn()} />).container).toBeEmptyDOMElement();
  });
});
