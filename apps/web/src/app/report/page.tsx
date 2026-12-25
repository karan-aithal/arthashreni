"use client";

import { useState } from "react";
import { Load } from "@/components/Load";
import { useApi } from "@/lib/api";
import type { EvidenceSet, Review } from "@/lib/types";
import { ReportView } from "@/views/Report";

/** A stored month has frozen evidence to drill into. */
function Stored({ review, onChange }: { review: Review; onChange: () => void }) {
  const evidence = useApi<EvidenceSet>(`/review/evidence?recommendation_id=${review.id}`);
  return <Load r={evidence}>{(e) => <ReportView review={review} evidence={e} onChange={onChange} />}</Load>;
}

export default function Page() {
  const [version, setVersion] = useState(0);
  const onChange = () => setVersion((v) => v + 1);
  return (
    <Load r={useApi<Review>("/review", version)}>
      {(r) => (r.id === null ? <ReportView review={r} onChange={onChange} /> : <Stored review={r} onChange={onChange} />)}
    </Load>
  );
}
