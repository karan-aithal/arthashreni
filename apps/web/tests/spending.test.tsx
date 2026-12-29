import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { BankStatement } from "@/components/BankStatement";
import { categoryName } from "@/lib/format";
import { SpendingView } from "@/views/Spending";
import type { SpendPreview, Spending } from "@/lib/types";
import spending from "@fixtures/spending.json";

const S = spending as unknown as Spending;
const m = (value: string) => ({ value, status: "ok" as const, as_of: "2026-11-28T00:00:00+00:00", sources: ["statement"], notes: [] });
const preview: SpendPreview = {
  account: "Bank", rows: 6, notes: [],
  months: [
    { month: "2026-10-01", first_day: "2026-10-01", last_day: "2026-10-30", rows: 4, skipped: "already saved", replaces: true, money_in: m("5.00"), spent: m("4.00"), not_spent: m("3.00"), uncategorised: m("2.00"), income: m("5.00"), unsorted: m("0.00") },
    { month: "2026-11-01", first_day: "2026-11-02", last_day: "2026-11-29", rows: 2, skipped: null, replaces: true, money_in: m("5.00"), spent: m("4.00"), not_spent: m("3.00"), uncategorised: m("2.00"), income: m("5.00"), unsorted: m("0.00") },
  ],
  payers: [{ payee: "EMPLOYER", category: "uncategorised", payments: 1, total: m("50000.00") }],
  payees: [
    { payee: "LANDLORD", category: "uncategorised", payments: 2, total: m("30000.00") },
    { payee: "SHOP", category: "mixed", payments: 2, total: m("9.00") },
  ],
};
const BANKS = [{ key: "HDFC", name: "HDFC", card: false }, { key: "Old", name: "SBI", card: false }, { key: "SBI Card", name: "BPCL SBI Card", card: true }];
const file = new File(["%PDF"], "acct statement.pdf");
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
let sent: { url: string; init: RequestInit }[];

beforeEach(() => {
  sent = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/auth/me") return reply({ csrf_token: "t0k" });
    sent.push({ url, init });
    if (url.endsWith("/accounts")) return reply({ key: "HDFC Card" }, 201);
    if (url.includes("/labels")) return reply({ saved: 1 });
    return url.includes("/save") ? reply({ saved: 1, skipped: 1 }) : reply(preview);
  }));
});
afterEach(() => vi.unstubAllGlobals());

function read(password = "") {
  fireEvent.change(screen.getByLabelText("Statement file"), { target: { files: [file] } });
  if (password) fireEvent.change(screen.getByLabelText(/PDF password/), { target: { value: password } });
  fireEvent.submit(screen.getByRole("button", { name: "Read bank statement" }).closest("form")!);
}

it("previews, remembers a payee, then saves; the password never goes in the address", async () => {
  const onSaved = vi.fn();
  const { container } = render(<main><SpendingView s={S}><BankStatement accounts={BANKS} choices={S.choices} kinds={S.kinds} onSaved={onSaved} /></SpendingView></main>);
  read("pé s");
  const save = await screen.findByRole("button", { name: "Save 1 month(s)" });
  expect(sent[0].url).toBe("/api/spending/preview?name=acct+statement.pdf&account=HDFC");
  expect(sent[0].init.body).toBe(file);
  expect(sent[0].init.headers).toEqual({ "X-Statement-Password": "p%C3%A9%20s", "X-CSRF-Token": "t0k", "Content-Type": "application/octet-stream" }); // pragma: allowlist secret
  expect(screen.getByText("Skipped: already saved")).toBeInTheDocument();
  expect((await axe(container)).violations).toEqual([]);

  fireEvent.change(screen.getByLabelText("Category of LANDLORD"), { target: { value: "rent" } });
  fireEvent.change(screen.getByLabelText("Kind of EMPLOYER"), { target: { value: "salary" } });
  expect(save).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Remember 2 changed name(s)" }));
  await screen.findByText(/Remembered 1 name/);
  expect(sent[1].init.body).toBe(JSON.stringify({ labels: { LANDLORD: "rent" }, payers: { EMPLOYER: "salary" } }));
  expect(sent[2].url).toContain("/spending/preview");

  fireEvent.click(screen.getByRole("button", { name: "Save 1 month(s)" }));
  await screen.findByText("Saved 1 month(s), skipped 1.");
  expect(sent[3].url).toContain("/api/spending/save?");
  expect(onSaved).toHaveBeenCalledTimes(1);
  expect(screen.getByLabelText(/PDF password/)).toHaveValue("");
});

it("drops the preview when the account changes, and says why a file was refused", async () => {
  render(<BankStatement accounts={BANKS} choices={S.choices} kinds={S.kinds} onSaved={() => {}} />);
  read();
  await screen.findByText("Check before saving");
  fireEvent.change(screen.getByLabelText("Bank account"), { target: { value: "Old" } });
  await waitFor(() => expect(screen.queryByText("Check before saving")).toBeNull());
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.endsWith("/me") ? reply({ csrf_token: "t" }) : reply({ detail: "the PDF needs its password" }, 422))));
  read();
  await screen.findByText(/Not done: 422 .*needs its password/);
});

it("shows an empty state and readable category names", () => {
  render(<SpendingView s={{ ...S, months: [], categories: [] }} />);
  expect(screen.getByText(/No month saved yet/)).toBeInTheDocument();
  expect([categoryName("emi"), categoryName("own_transfer")]).toEqual(["EMI", "Own transfer"]);
});

it("keeps banks and cards apart, and adds or renames one", async () => {
  const onSaved = vi.fn();
  const { container, rerender } = render(<main><BankStatement card accounts={BANKS} choices={S.choices} kinds={S.kinds} onSaved={onSaved} /></main>);
  const names = () => [...screen.getByLabelText<HTMLSelectElement>("Credit card").options].map((o) => o.text);
  expect(names()).toEqual(["BPCL SBI Card", "Add a new card…"]);
  expect((await axe(container)).violations).toEqual([]);

  fireEvent.change(screen.getByLabelText("Credit card"), { target: { value: " new" } });
  expect(screen.getByRole("button", { name: "Read card statement" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Name of the new card"), { target: { value: "HDFC Card" } });
  fireEvent.click(screen.getByRole("button", { name: "Add card" }));
  await screen.findByText(/Added HDFC Card/);
  expect(sent[0].init.body).toBe(JSON.stringify({ name: "HDFC Card", card: true }));
  expect(onSaved).toHaveBeenCalledTimes(1);
  rerender(<main><BankStatement card accounts={[...BANKS, { key: "HDFC Card", name: "HDFC Card", card: true }]} choices={S.choices} kinds={S.kinds} onSaved={onSaved} /></main>);
  expect(screen.getByLabelText("Credit card")).toHaveValue("HDFC Card");

  fireEvent.change(screen.getByLabelText(/^New name for this card/), { target: { value: "HDFC Regalia" } });
  fireEvent.click(screen.getByRole("button", { name: "Rename card" }));
  await screen.findByText("Renamed to HDFC Regalia.");
  expect(sent[1].init.body).toBe(JSON.stringify({ name: "HDFC Regalia", key: "HDFC Card" }));
});

it("shows which investment payments reached the portfolio", async () => {
  const line = (state: string, extra = {}) => ({ state, day: "2026-11-04", account: "SBI", platform: "ZERODHA", amount: m("1000.00"), asset: null, bought_on: null, ...extra });
  const investments = {
    problems: 2, unread: ["2026-09-01"], unchecked: 3,
    lines: [line("NOT_IN_LEDGER", { platform: "INDMONEY" }), line("NO_PAYMENT", { account: null, asset: "Fund B", bought_on: "2026-11-04" }), line("IN_LEDGER", { platform: null, asset: "Fund A", bought_on: "2026-11-05" })],
  } as Spending["investments"];
  const { container, rerender } = render(<main><SpendingView s={{ ...S, investments }} /></main>);
  expect(screen.getByRole("alert")).toHaveTextContent("2 investment(s) are only on one side");
  expect(screen.getByRole("row", { name: /INDmoney.*Nothing.*Paid, but not in your portfolio/ })).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /Not found.*Fund B.*no payment found/ })).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /Not named.*Fund A, 2026-11-05.*In your portfolio/ })).toBeInTheDocument();
  expect(screen.getByText(/Read the statements of 2026-09 again/)).toBeInTheDocument();
  expect(screen.getByText(/3 purchase\(s\) could not be checked/)).toBeInTheDocument();
  expect((await axe(container)).violations).toEqual([]);
  rerender(<main><SpendingView s={{ ...S, investments: { problems: 0, unread: [], unchecked: 0, lines: [] } }} /></main>);
  expect(screen.queryByText("Investments: bank and portfolio")).toBeNull();
});
