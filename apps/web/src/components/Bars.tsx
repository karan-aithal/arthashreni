import type { M } from "@/lib/types";
import styles from "./Bars.module.scss";

/** A decimal as a percentage of `max`, held between 0 and 100. The only place where a figure becomes a float: it sets a
 * width and is never shown (ADR-0059). Null when there is nothing to draw. */
export function width(value: string | null | undefined, max: string | number = 1): number | null {
  if (value === null || value === undefined) return null;
  const share = (Math.abs(Number(value)) / Math.abs(Number(max))) * 100;
  return Number.isFinite(share) ? Math.min(100, share) : null;
}

const doubtful = (m: M) => m.status !== "ok";

/** A share of the whole, with the policy's range behind it. The figures stand beside it as text, so it is hidden from screen readers. */
export function BandBar({ m, low, high }: { m?: M; low?: M; high?: M }) {
  const w = m ? width(m.value) : 0;
  const [from, to] = [width(low?.value), width(high?.value)];
  if (w === null) return <span className={styles.none}>No data</span>;
  return (
    <span className={styles.bar} aria-hidden="true" data-bar={w}>
      {from !== null && to !== null && <span className={styles.band} data-band style={{ left: `${from}%`, width: `${Math.max(0, to - from)}%` }} />}
      <span className={styles.fill} data-doubtful={m ? doubtful(m) : false} style={{ width: `${w}%` }} />
    </span>
  );
}

/** A gain to the right of the middle, a loss to the left. `max` is the largest size in the list. */
export function SignedBar({ m, max }: { m: M; max: string | null }) {
  const w = max === null ? null : width(m.value, max);
  if (m.value === null || w === null) return <span className={styles.none}>No data</span>;
  return (
    <span className={`${styles.bar} ${styles.signed}`} aria-hidden="true" data-bar={w}>
      <span className={styles.fill} data-loss={m.value.startsWith("-")} data-doubtful={doubtful(m)} style={{ width: `${w / 2}%` }} />
    </span>
  );
}
