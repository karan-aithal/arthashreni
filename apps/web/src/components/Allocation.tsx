import { BandBar } from "@/components/Bars";
import { Num } from "@/components/M";
import { Notes } from "@/components/Notes";
import type { Loaded } from "@/lib/api";
import { bandsOf, type Band } from "@/lib/bands";
import { words } from "@/lib/format";
import type { M, Plan, Slice } from "@/lib/types";

const hasAmount = (m: M) => m.value !== null && /[1-9]/.test(m.value.split(/e/i)[0]);

/** Weights of one dimension, each against the range of the approved policy where there is one. How far a weight is outside
 * its range comes from the risk engine (`breach`); nothing is worked out here. */
export function Allocation({
  dimension, label, slices, plan, breach, showValue = false,
}: {
  dimension: string; label: string; slices: Slice[]; plan?: Loaded<Plan>; breach?: Record<string, M>; showValue?: boolean;
}) {
  const bands: Record<string, Band> = plan?.state === "ok" ? bandsOf(plan.data, dimension) : {};
  const ranged = Object.keys(bands).length > 0;
  const notHeld = Object.keys(bands).filter((k) => !slices.some((s) => s.key === k));
  const rows: { key: string; slice?: Slice }[] = [...slices.map((slice) => ({ key: slice.key, slice })), ...notHeld.map((key) => ({ key }))];
  return (
    <>
      <div className="scroll"><table>
        <caption>By {label.toLowerCase()}{ranged ? ", with the range your policy allows" : ""}</caption>
        <thead><tr>
          <th scope="col">{label}</th><th scope="col" className="n">Weight</th>
          <th scope="col">{ranged ? "Share and range" : "Share"}</th>
          {ranged && <><th scope="col" className="n">Lowest</th><th scope="col" className="n">Highest</th></>}
          {ranged && breach && <th scope="col" className="n">Outside by</th>}
          {showValue && <th scope="col" className="n">Value</th>}
        </tr></thead>
        <tbody>{rows.map(({ key, slice }) => (
          <tr key={key} data-key={key}>
            <th scope="row">{words(key)}</th>
            <td className="n">{slice ? <Num m={slice.weight} kind="pct" /> : "None held"}</td>
            <td className="bar-cell"><BandBar m={slice?.weight} low={bands[key]?.low} high={bands[key]?.high} /></td>
            {ranged && <><td className="n">{bands[key]?.low ? <Num m={bands[key].low} kind="pct" dp={0} /> : "No range"}</td><td className="n">{bands[key]?.high ? <Num m={bands[key].high} kind="pct" dp={0} /> : "No range"}</td></>}
            {ranged && breach && <td className="n">{!breach[key] ? "Not checked" : breach[key].value === null || hasAmount(breach[key]) ? <Num m={breach[key]} kind="pct" /> : "Inside"}</td>}
            {showValue && <td className="n">{slice ? <Num m={slice.value_inr} kind="inr" /> : "None held"}</td>}
          </tr>))}
        </tbody>
      </table></div>
      <Notes of={slices.flatMap((s) => [s.value_inr, s.weight])} />
    </>
  );
}

/** Says why ranges are not shown, so that their absence is not read as "no limit". */
export function RangeNote({ plan }: { plan?: Loaded<Plan> }) {
  if (plan?.state === "loading") return <p role="status">Loading your policy&apos;s ranges…</p>;
  if (plan?.state === "error") return <p role="alert">Your policy&apos;s ranges could not be loaded: {plan.message}</p>;
  if (plan?.state === "ok" && plan.data.ips === null) return <p>No approved policy, so there are no ranges to compare with.</p>;
  return null;
}
