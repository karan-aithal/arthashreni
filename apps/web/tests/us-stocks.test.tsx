import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { UsStocksSetup } from "@/components/UsStocksSetup";

afterEach(() => vi.unstubAllGlobals());

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function show(answer: Response) {
  const fetch = vi.fn().mockResolvedValueOnce(reply({ csrf_token: "t" })).mockResolvedValueOnce(answer);
  vi.stubGlobal("fetch", fetch);
  return { fetch, ...render(<UsStocksSetup />) };
}
const send = (name: string) => fireEvent.submit(screen.getByText(name).closest("form")!);

describe("US stocks setup", () => {
  it("adds the stocks of a list", async () => {
    const { fetch, container } = show(reply({ added: 3 }, 201));
    const file = new File(["a"], "stocks.csv");
    fireEvent.change(screen.getByLabelText("Stock list"), { target: { files: [file] } });
    send("Add stocks");
    await screen.findByText(/New stocks added: 3\./);
    expect(fetch.mock.calls[1][0]).toBe("/api/assets/load");
    expect(fetch.mock.calls[1][1].body).toBe(file);
    expect((await axe(container)).violations).toEqual([]);
  });

  it("fetches rates from the chosen day and says why when it cannot", async () => {
    const { fetch } = show(reply([{ status: "SKIPPED", stored: 0, quarantined: 0, detail: "no consent recorded" }]));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2025-01-02" } });
    send("Fetch rates");
    await screen.findByText("Not fetched: no consent recorded");
    expect(fetch.mock.calls[1][0]).toBe("/api/sources/usd-inr/backfill?since=2025-01-02");
  });
});
