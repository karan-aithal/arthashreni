import { Num } from "@/components/M";
import type { Decisions } from "@/lib/types";

export function DecisionsView({ d }: { d: Decisions }) {
  return (
    <>
      <h1>Decisions</h1>
      <p>{d.dataset} dataset. Every decision is kept, newest first. None of them executed anything.</p>
      {d.items.length === 0 ? <p>No decision has been recorded.</p> : (
        <div className="scroll"><table>
          <caption>Decision history</caption>
          <thead><tr>
            <th scope="col">Month</th><th scope="col">Line</th><th scope="col" className="n">Recommended</th><th scope="col">Decision</th>
            <th scope="col" className="n">Your amount</th><th scope="col">Reason</th><th scope="col">Decided at</th>
          </tr></thead>
          <tbody>{d.items.map((x) => (
            <tr key={x.id}>
              <th scope="row">{x.period.slice(0, 7)}</th>
              <td>{x.subject ? `${x.subject}: ${x.action}` : "whole month"}</td>
              <td>{x.recommended_inr ? <Num m={x.recommended_inr} kind="inr" /> : "—"}</td>
              <td>{x.decision}</td>
              <td>{x.modified_inr ? <Num m={x.modified_inr} kind="inr" /> : "—"}</td>
              <td>{x.reason}</td>
              <td>{x.decided_at}</td>
            </tr>))}
          </tbody>
        </table></div>
      )}
    </>
  );
}
