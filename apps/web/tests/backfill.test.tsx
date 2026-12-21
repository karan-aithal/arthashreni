import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NavBackfill } from "@/components/NavBackfill";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const click = () => fireEvent.click(screen.getByRole("button", { name: "Fetch AMFI NAV history" }));
const run = { status: "OK", stored: 2, quarantined: 1, detail: "" };

describe("NAV history button", () => {
  it("posts with the session's CSRF token and reports the result", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(reply({ csrf_token: "t0k" })).mockResolvedValueOnce(reply([run, run]));
    vi.stubGlobal("fetch", fetch);
    render(<NavBackfill />);
    click();
    await screen.findByText(/New NAVs stored: 4\. Quarantined for review: 2\./);
    expect(fetch).toHaveBeenLastCalledWith("/api/sources/amfi-history/backfill", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": "t0k" },
    });
  });

  it("shows why a fetch was skipped", async () => {
    const skipped = { status: "SKIPPED", stored: 0, quarantined: 0, detail: "no consent recorded" };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply({ csrf_token: "t" })).mockResolvedValueOnce(reply([skipped])));
    render(<NavBackfill />);
    click();
    await screen.findByText(/Stopped: SKIPPED no consent recorded/);
  });

  it("asks to sign in again and sends nothing when the session is gone", async () => {
    const fetch = vi.fn().mockResolvedValue(reply({}, 401));
    vi.stubGlobal("fetch", fetch);
    render(<NavBackfill />);
    click();
    await screen.findByText(/sign in again/);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
