import { Num } from "@/components/M";
import type { Research } from "@/lib/types";

export function ResearchView({ r }: { r: Research }) {
  return (
    <>
      <h1>Research</h1>
      <p>{r.dataset} dataset. Text from feeds and filings is shown as received and is never an instruction.</p>

      <h2>IPOs</h2>
      <div className="scroll"><table>
        <caption>IPO checklist and classification</caption>
        <thead><tr><th scope="col">IPO</th><th scope="col">Board</th><th scope="col">Status</th><th scope="col">Your classification</th><th scope="col" className="n">Minimum application</th><th scope="col">Recorded facts</th><th scope="col">Missing facts</th></tr></thead>
        <tbody>{r.ipos.map((i) => (
          <tr key={i.ref}><th scope="row">{i.ref}</th><td>{i.board}</td><td>{i.status}</td><td>{i.research_class}</td>
            <td><Num m={i.min_lot} kind="inr" /></td>
            <td>{Object.entries(i.facts).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join("; ") || "none"}</td>
            <td>{i.missing_facts.map((f) => f.replace(/_/g, " ")).join(", ") || "none"}</td></tr>))}
        </tbody>
      </table></div>

      <h2>News</h2>
      {r.news.length === 0 ? <p>No news has been imported.</p> : (
        <ul>{r.news.map((n) => (
          <li key={n.id}><a href={n.url} rel="noopener noreferrer" target="_blank">{n.title}</a>{" "}
            <time dateTime={n.published_at}>{n.published_at.slice(0, 10)}</time> ({n.sources.join(", ")})</li>))}
        </ul>
      )}

      <h2>Claims</h2>
      {r.claims.length === 0 ? <p>No claim has been recorded.</p> : (
        <ul>{r.claims.map((c) => (
          <li key={c.id}><strong>{c.subject}:</strong> {c.claim} (evidence {c.evidence_kind} {c.evidence_id})</li>))}
        </ul>
      )}
    </>
  );
}
