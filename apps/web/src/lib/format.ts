// Decimal formatting on strings only: the API sends exact decimals and a float round-trip would change them.

const DEC = /^(-?)(\d+)(?:\.(\d+))?$/;

/** Python writes some decimals in exponent form ("0E-16"): move the point so they read as plain digits. */
function plain(s: string): string {
  const m = /^(-?)(\d+)(?:\.(\d+))?[eE]([+-]?\d{1,3})$/.exec(s.trim());
  if (!m) return s.trim();
  const [, sign, int, frac = "", exp] = m;
  const point = int.length + Number(exp);
  const digits = "0".repeat(Math.max(1 - point, 0)) + int + frac;
  const at = Math.max(point, 1);
  const padded = digits.padEnd(at, "0");
  const rest = padded.slice(at);
  return sign + padded.slice(0, at) + (rest ? `.${rest}` : "");
}

/** Round a decimal string half-up (away from zero) to `dp` places using BigInt. Returns null if not a decimal. */
export function roundDecimal(s: string, dp: number): string | null {
  const m = DEC.exec(plain(s));
  if (!m) return null;
  const [, sign, int, frac = ""] = m;
  const digits = BigInt(int + frac.padEnd(dp, "0").slice(0, Math.max(frac.length, dp)));
  const scale = frac.length;
  let n = digits;
  if (scale > dp) {
    const cut = 10n ** BigInt(scale - dp);
    n = digits / cut + (digits % cut >= cut / 2n ? 1n : 0n);
  }
  const str = n.toString().padStart(dp + 1, "0");
  const whole = dp ? str.slice(0, -dp) : str;
  const part = dp ? str.slice(-dp) : "";
  const neg = sign === "-" && n !== 0n;
  return `${neg ? "-" : ""}${whole}${dp ? "." + part : ""}`;
}

/** Indian digit grouping (12,34,567) of an integer string. */
function groupIndian(int: string): string {
  if (int.length <= 3) return int;
  const last3 = int.slice(-3);
  const rest = int.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  return `${rest},${last3}`;
}

export function fmtInr(s: string, dp = 2): string {
  const r = roundDecimal(s, dp);
  if (r === null) return s;
  const neg = r.startsWith("-");
  const [int, frac] = r.replace("-", "").split(".");
  return `${neg ? "-" : ""}₹${groupIndian(int)}${frac ? "." + frac : ""}`;
}

export function fmtNum(s: string, dp = 2): string {
  const r = roundDecimal(s, dp);
  return r ?? s;
}

/** A ratio (0.123) as a percentage ("12.30%") by moving the decimal point, not by multiplying a float. */
export function fmtPct(s: string, dp = 2): string {
  const m = DEC.exec(plain(s));
  if (!m) return s;
  const [, sign, int, frac = ""] = m;
  const padded = frac.padEnd(2, "0");
  const shifted = `${sign}${int}${padded.slice(0, 2)}${padded.length > 2 ? "." + padded.slice(2) : ""}`;
  const r = roundDecimal(shifted, dp);
  return r === null ? s : `${r}%`;
}

export function fmtDate(iso: string): string {
  return iso.slice(0, 10);
}

/** "own_transfer" as "Own transfer". */
export function categoryName(id: string): string {
  const words = id.replaceAll("_", " ");
  return words === "emi" ? "EMI" : words.charAt(0).toUpperCase() + words.slice(1);
}

const NAMES: Record<string, string> = {
  MF: "Mutual funds", EQUITY_IN: "Indian stocks", EQUITY_US: "US stocks", ETF_IN: "Indian ETFs", ETF_US: "US ETFs",
  GOLD_ETF: "Gold ETFs", SILVER_ETF: "Silver ETFs", SGB: "Sovereign gold bonds", RD: "Recurring deposits", CASH: "Cash",
  IN: "India", US: "United States", UNKNOWN: "Not known", NORMAL: "Normal", CAUTION: "Caution",
  top3_weight: "Weight of the three largest holdings", foreign_share: "Foreign share", band_breach: "Outside the policy range",
  holding_drawdown: "Fall from its peak", correlation_rise: "Rise in correlation", idx_drawdown: "Index fall from its peak", idx_vol: "Index volatility",
  usdinr_move: "Move in USD/INR", emergency_months: "Months covered by the emergency fund",
};
const SCOPES = new Set(["portfolio", "asset_class", "country", "currency"]); // where a signal looks; its name already says it

/** An API code in plain words: "HIGH_RISK" as "High risk", "band_breach:asset_class:MF" as "Outside the policy range: Mutual funds". */
export function words(code: string): string {
  const parts = code.split(":").filter((p, i) => i === 0 || !SCOPES.has(p)).map((p) => NAMES[p] ?? (p.includes("_") ? p.replaceAll("_", " ").toLowerCase() : p));
  const text = parts.join(": ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "2026-11-01" as "November 2026". */
export function fmtMonth(iso: string): string {
  return `${MONTHS[Number(iso.slice(5, 7)) - 1] ?? iso.slice(5, 7)} ${iso.slice(0, 4)}`;
}

/** Orders two decimal strings exactly, without a float. */
export function compareDecimal(a: string, b: string): number {
  const dp = Math.max(...[a, b].map((s) => (plain(s).split(".")[1] ?? "").length));
  const whole = (s: string) => BigInt((roundDecimal(s, dp) ?? "0").replace(".", ""));
  const [x, y] = [whole(a), whole(b)];
  return x < y ? -1 : x > y ? 1 : 0;
}
