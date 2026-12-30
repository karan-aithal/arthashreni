import Link from "next/link";
import type { ReactNode } from "react";

/** A titled block of the desk. Tables and lists inside it lose their own frame, so there is no box in a box. */
export function Panel({ title, id, link, children }: { title: string; id?: string; link?: [string, string]; children: ReactNode }) {
  return (
    <section className="panel" id={id}>
      <div className="panel-head"><h2>{title}</h2>{link && <Link href={link[0]}>{link[1]}</Link>}</div>
      {children}
    </section>
  );
}
