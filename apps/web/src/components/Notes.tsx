import { StatusBadge } from "@/components/M";
import type { M } from "@/lib/types";

/** The reasons behind every figure of a table that is not OK, each reason once. */
export function Notes({ of }: { of: (M | undefined)[] }) {
  const reasons = new Map<string, { status: M["status"]; note: string }>();
  for (const m of of) if (m && m.status !== "ok") for (const note of m.notes) reasons.set(`${m.status}|${note}`, { status: m.status, note });
  if (reasons.size === 0) return null;
  return (
    <details className="notes">
      <summary>Why some figures are marked</summary>
      <ul>{[...reasons].map(([key, r]) => <li key={key}><StatusBadge status={r.status} /> {r.note}</li>)}</ul>
    </details>
  );
}
