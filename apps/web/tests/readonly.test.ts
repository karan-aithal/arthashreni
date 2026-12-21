// The UI is read-only: no code path may send anything but GET, except the login form.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(p) ? [p] : [];
  });
}

describe("read-only UI", () => {
  const src = files("src");
  it("sends no write request outside the login form and the NAV history button", () => {
    for (const f of src) {
      const text = readFileSync(f, "utf8");
      const writes = text.match(/method:\s*["'](POST|PUT|PATCH|DELETE)/gi) ?? [];
      if (f.endsWith(join("login", "page.tsx"))) continue;
      if (f.endsWith(join("components", "NavBackfill.tsx"))) {
        expect(writes).toHaveLength(1);
        expect(text).toContain('fetch("/api/sources/amfi-history/backfill"');
        continue;
      }
      expect(writes, f).toEqual([]);
    }
  });
  it("has no chat interface and no chart library (Phase 6 scope)", () => {
    const pkg = JSON.parse(readFileSync("package.json", "utf8"));
    const deps = Object.keys({ ...pkg.dependencies, ...pkg.devDependencies });
    expect(deps.filter((d) => /chart|plotly|d3|recharts|chat|tailwind/i.test(d))).toEqual([]);
  });
});
