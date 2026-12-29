// The UI writes in a few named places only: the login form, and lib/write.ts for the NAV history button
// (ADR-0028), for storing a month and recording a decision (ADR-0032) and for statement imports (ADR-0036)
// bank statement totals (ADR-0037) the personal context and IPS (ADR-0038, ADR-0049) and routine changes (ADR-0041). Nothing places or changes a trade.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(p) ? [p] : [];
  });
}

const ALLOWED: Record<string, string[]> = {
  [join("src", "components", "NavBackfill.tsx")]: ["/sources/amfi-history/backfill"],
  [join("src", "components", "Decide.tsx")]: ["/review/store", "/review/decisions"],
  [join("src", "components", "ImportStatement.tsx")]: ["/imports/preview?${query}", "/imports/${id}/commit", "/imports/${id}/reject"],
  [join("src", "components", "UsStocksSetup.tsx")]: ["/assets/load", "/sources/usd-inr/backfill?since=${since}"],
  [join("src", "components", "BankStatement.tsx")]: ["/spending/${action}?${query}", "/spending/accounts", "/spending/labels"],
  [join("src", "components", "PolicySetup.tsx")]: [
    "/policy/context/from-statement?${query}",
    "/policy/context",
    "/policy/ips/draft",
    "/policy/ips/${version}/approve",
  ],
  [join("src", "components", "RealFigures.tsx")]: ["/policy/context"],
  [join("src", "components", "EmergencyFund.tsx")]: ["/emergency-fund/from-statement?${query}", "/policy/context"],
  [join("src", "components", "PlanEdit.tsx")]: ["/budget", "/sips", "/sips/${id}/confirm", "/sips/${id}/end", "/reserves", "/reserves/${id}/entries"],
  [join("src", "components", "DataFixes.tsx")]: ["/sources/ingest", "/reconciliations/${id}/accept", "/quarantine/${id}/resolve"],
};

describe("writes", () => {
  const src = files("src");
  it("sends a write request only from the login form and the one write helper", () => {
    for (const f of src) {
      if (f.endsWith(join("login", "page.tsx"))) continue;
      const writes = readFileSync(f, "utf8").match(/method:\s*["'](POST|PUT|PATCH|DELETE)/gi) ?? [];
      expect(writes.length, f).toBe(f === join("src", "lib", "write.ts") ? 1 : 0);
    }
  });
  it("uses the write helper only for the allowed paths", () => {
    for (const f of src) {
      const text = readFileSync(f, "utf8");
      const paths = [...text.matchAll(/\bpost(?:<[^(]*>)?\(\s*["'`]([^"'`]*)/g)].map((m) => m[1]);
      expect(paths, f).toEqual(ALLOWED[f] ?? []);
      if (text.includes("@/lib/write")) expect(Object.keys(ALLOWED), f).toContain(f);
    }
  });
  it("has no chat interface and no chart library (Phase 6 scope)", () => {
    const pkg = JSON.parse(readFileSync("package.json", "utf8"));
    const deps = Object.keys({ ...pkg.dependencies, ...pkg.devDependencies });
    expect(deps.filter((d) => /chart|plotly|d3|recharts|chat|tailwind/i.test(d))).toEqual([]);
  });
});
