# ADR-0059: Dense desk UI

Status: Accepted, 2026-12-31. The investor approved the redesign plan, this change included. Changes no Part A invariant. Amends ADR-0028.

## Context
Every figure carried "OK" and "as of <date>" at the same weight as "Stale" or "Conflicting", so a real warning did not stand out. Ten links sat in one flat row, and every page was one column of plain tables.

## Decision
- **OK is a tick, everything else is a word.** A figure whose status is `ok` shows a small tick (read as "OK" by a screen reader) and its date. Every other status keeps its full word. In a table the mark and date sit under the figure, and the words "as of" are left to screen readers. The status and date stay beside every number (E2).
- **Navigation** is a rail with an icon and a name, in three groups: Money, Decide, Check. Addresses do not change. Below 768 px it is a menu.
- **Light and dark themes** from one list of colour tokens. The choice is kept in the browser's `localStorage`; it is a display setting, not financial data. The contrast of every text colour is tested in both themes (WCAG AA).
- **Local fonts:** IBM Plex Sans and Mono (SIL Open Font License 1.1, unmodified, in `apps/web/src/fonts`). No page asks another server for a font. Icon shapes are copied from Lucide (ISC License).
- **Bars, when they come, are plain HTML and CSS.** There is still no chart library. A decimal may become a float for one purpose only, the width of a bar; the text beside it always comes from the exact string.
- No new npm dependency and no new write request.

## Limits
- The contrast test covers the token pairs, not every rendered pixel. A manual pass with a keyboard and a screen reader remains with the investor, as in ADR-0028.
- `light-dark()` needs a browser from 2024 or later.
