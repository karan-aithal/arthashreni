import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DecisionForm, StoreMonth } from "@/components/Decide";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function server(answer: Response = reply({ id: 1 }, 201), confirmed = true) {
  const fetch = vi.fn().mockResolvedValueOnce(reply({ csrf_token: "t0k" })).mockResolvedValueOnce(answer);
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("confirm", vi.fn(() => confirmed));
  return fetch;
}

const sent = (fetch: ReturnType<typeof server>) => {
  const [url, init] = fetch.mock.calls[1] as [string, RequestInit];
  return { url, method: init.method, headers: init.headers, body: JSON.parse(init.body as string) };
};

function form(canModify = true, onDone = () => {}) {
  render(<DecisionForm recommendationId={7} lineId={3} label="Fund: accumulate" canModify={canModify} onDone={onDone} />);
}

const choose = (value: string) => fireEvent.change(screen.getByLabelText("Decision"), { target: { value } });
const reason = (value: string) => fireEvent.change(screen.getByLabelText("Reason"), { target: { value } });
const record = () => fireEvent.submit(screen.getByRole("button", { name: "Record decision" }).closest("form")!);

describe("decision form", () => {
  it("records a modified amount as the exact string, with the CSRF token", async () => {
    const fetch = server();
    const done = vi.fn();
    form(true, done);
    choose("MODIFY");
    fireEvent.change(screen.getByLabelText("Amount you will use instead (INR)"), { target: { value: "1200.50" } });
    reason("less this month");
    record();
    await screen.findByText("Recorded. Nothing was executed.");
    expect(sent(fetch)).toEqual({
      url: "/api/review/decisions",
      method: "POST",
      headers: { "X-CSRF-Token": "t0k", "Content-Type": "application/json" },
      body: { recommendation_id: 7, line_id: 3, decision: "MODIFY", reason: "less this month", modified_amount_inr: "1200.50" },
    });
    expect(done).toHaveBeenCalledOnce();
  });

  it("asks before a final decision and sends nothing when declined", () => {
    const fetch = server(undefined, false);
    form();
    reason("yes");
    record();
    expect(window.confirm).toHaveBeenCalledOnce();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("records a rejection without a second question, and without an amount", async () => {
    const fetch = server();
    form();
    choose("REJECT");
    reason("not now");
    record();
    await screen.findByText("Recorded. Nothing was executed.");
    expect(window.confirm).not.toHaveBeenCalled();
    expect(sent(fetch).body).toEqual({ recommendation_id: 7, line_id: 3, decision: "REJECT", reason: "not now" });
  });

  it("offers Modify only for a line with money, and shows why a decision was refused", async () => {
    server(reply({ detail: "line 3 is already approved" }, 409));
    form(false);
    expect(screen.queryByRole("option", { name: "Modify" })).toBeNull();
    reason("again");
    record();
    await screen.findByText(/Not saved: 409 .*already approved/);
  });
});

describe("store button", () => {
  it("stores the month that is on screen after a confirmation", async () => {
    const fetch = server();
    render(<StoreMonth period="2026-11-01" asOf="2026-11-21" onDone={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Store this month for decision" }));
    await screen.findByText("Stored. You can now decide.");
    expect(sent(fetch).url).toBe("/api/review/store");
    expect(sent(fetch).body).toEqual({ period: "2026-11-01", as_of: "2026-11-21" });
  });
});
