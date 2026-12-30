import type { M, Plan } from "@/lib/types";

export interface Band { low?: M; high?: M }

/** The approved policy's ranges for one dimension ("asset_class", "country", "currency"), by key. The API sends them as labelled facts. */
export function bandsOf(plan: Plan, dimension: string): Record<string, Band> {
  const prefix = `${dimension.replaceAll("_", " ")} `;
  const out: Record<string, Band> = {};
  for (const { label, value } of plan.ips?.facts ?? []) {
    const edge = /^(.+) (low|high)$/.exec(label.startsWith(prefix) ? label.slice(prefix.length) : "");
    if (edge) (out[edge[1]] ??= {})[edge[2] as "low" | "high"] = value;
  }
  return out;
}
