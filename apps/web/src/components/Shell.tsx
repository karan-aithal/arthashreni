"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Icon, type IconName } from "@/components/Icons";
import { ThemeSelect } from "@/components/Theme";
import { useApi } from "@/lib/api";
import styles from "./Shell.module.scss";

const NAV: [string, [string, string, IconName][]][] = [
  ["Money", [["/", "Overview", "overview"], ["/portfolio", "Portfolio", "portfolio"], ["/transactions", "Transactions", "transactions"], ["/spending", "Spending", "spending"]]],
  ["Decide", [["/report", "Report", "report"], ["/plan", "Plan", "plan"], ["/decisions", "Decisions", "decisions"]]],
  ["Check", [["/risk", "Risk", "risk"], ["/data-quality", "Data quality", "quality"], ["/research", "Research", "research"]]],
];

function Nav({ path }: { path: string }) {
  const [open, setOpen] = useState(false); // only matters on a narrow screen; the rail is always shown on a wide one
  return (
    <nav aria-label="Main" className={styles.nav}>
      <button type="button" className={styles.menu} aria-expanded={open} aria-controls="nav-links" onClick={() => setOpen(!open)}>Menu</button>
      <div id="nav-links" className={styles.links} data-open={open}>
        {NAV.map(([group, items]) => (
          <div key={group} className={styles.group}>
            <span id={`nav-${group}`} className={styles.label}>{group}</span>
            <ul aria-labelledby={`nav-${group}`}>
              {items.map(([href, label, icon]) => (
                <li key={href}>
                  <Link href={href} aria-current={path === href ? "page" : undefined} onClick={() => setOpen(false)}>
                    <Icon name={icon} />{label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </nav>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const health = useApi<{ dataset: string; status: string }>("/health");
  const dataset = health.state === "ok" ? health.data.dataset : "…";
  const signedOut = path === "/login";
  return (
    <div className={styles.shell} data-rail={!signedOut}>
      <a href="#main" className={styles.skip}>Skip to content</a>
      <header className={styles.header}>
        <strong>ArthaShreni</strong>
        <span className={styles.dataset} data-dataset={dataset}>{dataset} data</span>
        <span className={styles.ro}>Nothing here places or changes a trade.</span>
        <ThemeSelect />
      </header>
      {!signedOut && <Nav path={path} />}
      <main id="main" className={styles.main}>{children}</main>
    </div>
  );
}
