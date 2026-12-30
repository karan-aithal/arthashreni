import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { TransactionsView } from "@/views/Transactions";
import type { ImportDetail, Imports, Transactions } from "@/lib/types";
import importDetail from "@fixtures/import-detail.json";
import imports from "@fixtures/imports.json";
import transactions from "@fixtures/transactions.json";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const base = importDetail as unknown as ImportDetail;
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const file = new File(["a,b"], "trade book.csv");
let detail: ImportDetail;
let sent: { url: string; init: RequestInit }[];

beforeEach(() => {
  detail = { ...base, id: 9, status: "PREVIEW", new: 2, can_commit: true };
  sent = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/auth/me") return reply({ csrf_token: "t0k" });
    if (init.method !== "POST") return reply(detail);
    sent.push({ url, init });
    if (url.includes("/preview")) return reply({ batch_id: 9, message: "" }, 201);
    detail = { ...detail, status: url.endsWith("commit") ? "COMMITTED" : "REJECTED", can_commit: false };
    return reply({ inserted: 2, open_differences: 1, differing: ["Demo Corp"] });
  }));
});
afterEach(() => vi.unstubAllGlobals());

function show(onChange = vi.fn()) {
  const view = render(
    <TransactionsView t={transactions as unknown as Transactions} imports={imports as unknown as Imports} accounts={["COIN", "KITE"]} onChange={onChange} />,
  );
  return { ...view, onChange };
}
function upload() {
  fireEvent.change(screen.getByLabelText("Account"), { target: { value: "KITE" } });
  fireEvent.change(screen.getByLabelText("File"), { target: { files: [file] } });
  // jsdom does not count a file set by a test as filling a required input, so submit the form directly
  fireEvent.submit(screen.getByRole("button", { name: "Preview" }).closest("form")!);
}

describe("statement upload", () => {
  it("sends the raw file for preview and adds rows only after a confirmation", async () => {
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
    vi.stubGlobal("confirm", confirm);
    const { onChange, container } = show();
    upload();
    const add = await screen.findByRole("button", { name: "Add 2 new row(s) to the ledger" });
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe("/api/imports/preview?name=trade+book.csv&account=KITE");
    expect(sent[0].init.body).toBe(file);
    expect(sent[0].init.headers).toEqual({ "X-CSRF-Token": "t0k", "Content-Type": "application/octet-stream" });
    expect((await axe(container)).violations).toEqual([]);
    fireEvent.click(add); // refused in the dialog
    expect(sent).toHaveLength(1);
    fireEvent.click(add);
    await screen.findByText(/Added 2 row\(s\) to the ledger\. This is about your whole ledger.*1 holding\(s\).*\(Demo Corp\)/);
    expect(sent[1].url).toBe("/api/imports/9/commit");
    expect(onChange).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(screen.queryByRole("button", { name: /Add 2/ })).toBeNull());
  });

  it("shows what US stocks cost and says that no tax is calculated", () => {
    show();
    expect(screen.getByText(/GST on currency conversion/)).toBeTruthy();
    expect(screen.getByText(/GST 0\.18%, at least ₹45/)).toBeTruthy();
    expect(screen.getByText(/calculates no tax from these lines/)).toBeTruthy();
  });
  it("asks for nothing but an INDmoney report in the US section", async () => {
    show();
    const button = screen.getByRole("button", { name: "Preview US stocks" });
    fireEvent.change(screen.getByLabelText("INDmoney report"), { target: { files: [file] } });
    fireEvent.submit(button.closest("form")!);
    await screen.findByRole("button", { name: "Discard this preview" });
    expect(sent[0].url).toBe("/api/imports/preview?name=trade+book.csv&only=indmoney");
  });

  it("discards a preview", async () => {
    show();
    upload();
    fireEvent.click(await screen.findByRole("button", { name: "Discard this preview" }));
    await screen.findByText(/Discarded\. The ledger was not changed\./);
    expect(sent[1].url).toBe("/api/imports/9/reject");
  });

  it("offers no way to add a file with problems or nothing new", async () => {
    detail = { ...detail, can_commit: false, blocking: ["row 1: UNITS_MISMATCH"] };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Review import 2" })); // also how inbox previews are opened
    await screen.findByText(/Some rows need attention/);
    expect(screen.getByRole("alert")).toHaveTextContent("UNITS_MISMATCH");
    expect(screen.queryByRole("button", { name: /to the ledger/ })).toBeNull();
    expect(sent).toHaveLength(0);
  });

  it("says why a file was not read", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.endsWith("/me") ? reply({ csrf_token: "t" }) : reply({ detail: "unrecognised file format" }, 422))));
    show();
    upload();
    await screen.findByText(/Not read: 422 .*unrecognised file format/);
  });

  it("has its own section for a recurring deposit, without an account", async () => {
    show();
    const rd = new File(["x"], "rd.xls");
    fireEvent.change(screen.getByLabelText("RD file"), { target: { files: [rd] } });
    fireEvent.submit(screen.getByRole("button", { name: "Preview RD" }).closest("form")!);
    await screen.findByRole("button", { name: "Add 2 new row(s) to the ledger" });
    expect(sent[0].url).toBe("/api/imports/preview?name=rd.xls");
    expect(sent[0].init.body).toBe(rd);
  });

  it("sends a CAS password in a header, never in the address, and then clears it", async () => {
    show();
    const pdf = new File(["%PDF"], "cas.pdf");
    const field = screen.getByLabelText("CAS password");
    const typed = "é 1";
    fireEvent.change(screen.getByLabelText("CAS file"), { target: { files: [pdf] } });
    fireEvent.change(field, { target: { value: typed } });
    fireEvent.submit(screen.getByRole("button", { name: "Preview CAS" }).closest("form")!);
    await screen.findByRole("button", { name: "Add 2 new row(s) to the ledger" });
    expect(sent[0].url).toBe("/api/imports/preview?name=cas.pdf");
    expect(sent[0].init.headers).toHaveProperty("X-Statement-Password", encodeURIComponent(typed));
    expect(field).toHaveValue("");
  });
});
