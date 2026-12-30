// Theme choice, navigation and colour contrast (ADR-0059). jsdom's axe cannot judge contrast, so the token pairs are checked here.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { axe } from "vitest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Shell } from "@/components/Shell";
import { ThemeSelect } from "@/components/Theme";
import { THEME_SCRIPT } from "@/lib/theme";

let path = "/risk";
vi.mock("next/navigation", () => ({ usePathname: () => path, useRouter: () => ({ replace: vi.fn() }) }));
vi.mock("@/lib/api", () => ({ useApi: () => ({ state: "ok", data: { dataset: "DEMO", status: "ok" } }) }));

const css = readFileSync("src/styles/globals.scss", "utf8");
const tokens = Object.fromEntries([...css.matchAll(/--([\w-]+): light-dark\((#\w{6}), (#\w{6})\)/g)].map((m) => [m[1], [m[2], m[3]]]));
const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const mix = (a: string, b: string, share: number) =>
  "#" + channels(a).map((c, i) => Math.round((c * share + channels(b)[i] * (1 - share)) * 255).toString(16).padStart(2, "0")).join("");
function luminance(hex: string) {
  const [r, g, b] = channels(hex).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a: string, b: string) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe.each([["light", 0], ["dark", 1]] as const)("%s theme contrast", (_, i) => {
  const t = (name: string) => tokens[name][i];
  it.each(["ink", "muted", "accent", "ok", "warn", "bad", "info"])("%s reads on the page, a panel and a hovered row", (name) => {
    for (const ground of [t("page"), t("panel"), mix(t("ink"), t("panel"), 0.04)]) expect(contrast(t(name), ground)).toBeGreaterThanOrEqual(4.5);
  });
  it("button text and banner text read, and control edges and bars are visible", () => {
    expect(contrast(t("on-accent"), t("accent"))).toBeGreaterThanOrEqual(4.5);
    for (const b of ["warn", "bad"]) for (const name of ["ink", "accent", "muted"]) expect(contrast(t(name), mix(t(b), t("panel"), 0.07))).toBeGreaterThanOrEqual(4.5);
    for (const ground of ["page", "panel"]) expect(contrast(t("edge"), t(ground))).toBeGreaterThanOrEqual(3);
    for (const bar of ["fill", "loss"]) for (const ground of ["page", "band"]) expect(contrast(t(bar), t(ground))).toBeGreaterThanOrEqual(3);
  });
});

describe("theme choice", () => {
  beforeEach(() => { localStorage.clear(); delete document.documentElement.dataset.theme; });
  const runHeadScript = () => new Function(THEME_SCRIPT)();
  it("is saved, applied before paint on the next visit, and shown in the select", () => {
    const first = render(<ThemeSelect />);
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "dark" } });
    expect(document.documentElement.dataset.theme).toBe("dark");
    first.unmount();
    delete document.documentElement.dataset.theme;
    runHeadScript();
    expect(document.documentElement.dataset.theme).toBe("dark");
    render(<ThemeSelect />);
    expect(screen.getByLabelText<HTMLSelectElement>("Theme").value).toBe("dark");
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "system" } });
    expect(localStorage.getItem("theme")).toBeNull();
  });
  it("ignores a stored value it does not know", () => {
    localStorage.setItem("theme", "x");
    runHeadScript();
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

describe("shell", () => {
  it("marks the current page, always shows the dataset, and opens and closes the menu", async () => {
    path = "/risk";
    const { container } = render(<Shell><h1>Page</h1></Shell>);
    const nav = within(screen.getByRole("navigation", { name: "Main" }));
    expect(nav.getAllByRole("link").length).toBe(10);
    expect(nav.getByRole("link", { current: "page" }).getAttribute("href")).toBe("/risk");
    expect(container.querySelector("[data-dataset]")?.textContent).toBe("DEMO data");
    expect(container.textContent).toContain("Nothing here places or changes a trade.");
    const menu = nav.getByRole("button", { name: "Menu" });
    fireEvent.click(menu);
    expect(menu.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(menu);
    expect(menu.getAttribute("aria-expanded")).toBe("false");
    expect(await axe(container)).toHaveNoViolations();
  });
  it("has no navigation on the login page", () => {
    path = "/login";
    render(<Shell><h1>Sign in</h1></Shell>);
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.getByText("DEMO data")).toBeDefined();
  });
});
